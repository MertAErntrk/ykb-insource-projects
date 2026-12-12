"""BriefMind replay çıktısı üzerinde isteğe bağlı iki kaynaklı ayrıştırma deneyi."""
import argparse
import json
import wave
from pathlib import Path

import numpy as np

HZ = 16000


def oku(yol):
    with yol.open(encoding="utf-8-sig") as dosya:
        for satir in dosya:
            if satir.strip():
                yield json.loads(satir)


def kes(yol, kayit, bas, bit):
    if "sesli_ofset" not in kayit or "sesli_son" not in kayit:
        raise ValueError("ofset_yok")
    ilk, son = kayit["sesli_ofset"], kayit["sesli_son"]
    if abs((son - ilk) / HZ - (kayit["bit"] - kayit["bas"])) > 0.003:
        raise ValueError("saat_kaymasi")
    if not kayit["bas"] - .001 <= bas < bit <= kayit["bit"] + .001:
        raise ValueError("aralik_hatasi")
    i = max(ilk, ilk + round((bas - kayit["bas"]) * HZ))
    j = min(son, ilk + round((bit - kayit["bas"]) * HZ))
    with wave.open(str(yol), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, HZ):
            raise ValueError("wav_bicimi")
        if not 0 <= ilk <= i < j <= son <= wav.getnframes():
            raise ValueError("eksik_ses")
        wav.setpos(i)
        x = np.frombuffer(wav.readframes(j-i), dtype="<i2")
        if len(x) != j-i:
            raise ValueError("eksik_ses")
        return x.astype(np.float32) / 32768


def onnx_ayirici(yol):
    import onnxruntime as ort
    model = ort.InferenceSession(str(yol), providers=["CPUExecutionProvider"])
    girdi, = model.get_inputs()
    return lambda x: model.run(None, {girdi.name: x[None, :]})[0]


def dene(x, ayir, stt=None):
    if not np.any(x):
        return {"durum": "sessiz"}
    if ayir is None:
        return {"durum": "hazir", "ornek": len(x)}
    y = np.asarray(ayir(x), dtype=np.float32)
    if y.shape != (1, 2, len(x)) or not np.isfinite(y).all():
        return {"durum": "model_ciktisi_gecersiz"}
    a, b = y[0]
    if min(np.std(a), np.std(b)) < 1e-5 or abs(np.corrcoef(a, b)[0, 1]) > .95:
        return {"durum": "ayrim_zayif"}
    if stt is None:
        return {"durum": "iki_kanal"}
    metinler = []
    for ses in (a, b):
        ses = ses / max(1., float(np.max(np.abs(ses))))
        metinler.append(" ".join(s["text"].strip() for s in stt.coz(ses)).strip())
    if not all(metinler) or metinler[0].casefold() == metinler[1].casefold():
        return {"durum": "metin_belirsiz"}
    return {"durum": "incele", "kanallar": metinler}


def pilot(klasor, satirlar, ayir=None, stt=None):
    kok = klasor / "olcum"
    klipler = {k["no"]: k for k in oku(kok / "klipler.jsonl")}
    for s in oku(satirlar):
        if s.get("akis") != "loopback" or not s.get("cakisma"):
            continue
        no = s.get("klip_no")
        k = klipler.get(no)
        if type(no) is not int or not k or k["akis"] != "loopback" or s.get("supheli"):
            yield {"no": no, "durum": "uygunsuz_klip"}
            continue
        if not s.get("cakisma_araliklari"):
            yield {"no": no, "durum": "aralik_yok"}
            continue
        for bas, bit in s["cakisma_araliklari"]:
            bilgi = {"no": no, "bas": bas, "bit": bit}
            try:
                x = kes(kok / "klipler" / f"{no:04d}.wav", k, bas, bit)
            except (ValueError, OSError, EOFError, wave.Error) as hata:
                yield dict(bilgi, durum=str(hata) if isinstance(hata, ValueError) else "wav_okunamadi")
                continue
            try:
                yield dict(bilgi, **dene(x, ayir, stt))
            except Exception as hata:
                yield dict(bilgi, durum="servis_hatasi", tur=type(hata).__name__)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("toplanti", type=Path)
    p.add_argument("satirlar", type=Path)
    p.add_argument("rapor", type=Path)
    p.add_argument("--onnx", type=Path)
    p.add_argument("--stt", action="store_true", help="İki kanalı yapılandırılmış Whisper servisine gönderir")
    args = p.parse_args()
    if args.stt and not args.onnx:
        p.error("--stt için --onnx gerekli")
    ayir = onnx_ayirici(args.onnx) if args.onnx else None
    stt = None
    if args.stt:
        from replay import stt_istemci
        stt = stt_istemci()
    say = {}
    with args.rapor.open("x", encoding="utf-8") as rapor:
        for sonuc in pilot(args.toplanti, args.satirlar, ayir, stt):
            rapor.write(json.dumps(sonuc, ensure_ascii=False) + "\n")
            durum = sonuc["durum"]
            say[durum] = say.get(durum, 0) + 1
    print(say or "Çakışma adayı bulunamadı.")


if __name__ == "__main__":
    main()
