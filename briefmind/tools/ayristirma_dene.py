"""Servis erişimi ve isteğe bağlı tek bir onaylı WAV üzerinde uçtan uca test."""
import argparse
import os
import sys
import wave
from pathlib import Path

import numpy as np
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ayar
import ayristirma
from ses import SesServisi, wav_oku


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--wav", type=Path, help="1-12 sn, 16 kHz, mono PCM16, iki uzak kişi")
    ap.add_argument("--stt", action="store_true", help="İki kanalı yapılandırılmış Whisper'a gönder")
    ap.add_argument("--metin", action="store_true", help="Metni terminale yaz")
    args = ap.parse_args()
    if args.stt and not args.wav or args.metin and not args.stt:
        ap.error("--stt için --wav, --metin için --stt gerekli")
    c = ayar.ayar_oku()
    api = ayristirma.Ayirici(c)
    with requests.Session() as s:
        s.trust_env = False
        r = s.get(api.url + "/health", timeout=(3, 10), verify=api.verify, allow_redirects=False)
        if r.status_code != 200 or r.json() != {"hz": 16000, "channels": 2}:
            raise SystemExit("Sağlık kontrolü başarısız")
    print("Servis hazır. Canlı istemci ayarı:", c.get("ayristirma", False))
    if not args.wav:
        return
    with wave.open(os.fspath(args.wav), "rb") as w:
        if ((w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000)
                or not 16000 <= w.getnframes() <= 192000):
            ap.error("WAV biçimi veya süresi uygun değil")
    x = wav_oku(os.fspath(args.wav))
    y = api(x, 0., len(x)/16000)
    if y is None:
        raise SystemExit("İki kişinin çakışması doğrulanmadı")
    if not ayristirma.temiz(x, y):
        raise SystemExit("Kanal kontrolü başarısız")
    print("İki kanal ayrıldı.")
    if args.stt:
        v = SesServisi(c["stt_url"], model=c["stt_model"], api_key=c["stt_key"],
                       proxy=c.get("stt_proxy", True), verify=ayar.tls_dogrulama(c),
                       esikler=c.get("esikler"), stt_repetition_penalty=c.get("stt_repetition_penalty"))
        v.stt.kelime_zamani = c.get("ayristirma_kelime_zamani", False)
        metinler = []
        for kanal in y:
            z = kanal * (.85 / np.max(np.abs(kanal)))
            seg = v.stt.coz(z)
            puan, t = v._puan(dict(kaynak="loopback", bas_epoch=0., bit_epoch=len(z)/16000,
                                    rms=float(np.std(z))), seg)
            if not t or puan >= v._esik("hal_supheli"):
                raise SystemExit("Metin kalite kontrolünden geçemedi")
            metinler.append(t)
        if not ayristirma.farkli(*metinler):
            raise SystemExit("İki kanalda benzer metin")
        for i, t in enumerate(metinler, 1):
            print("Ses", i, t if args.metin else str(len(t)) + " karakter")


if __name__ == "__main__":
    main()
