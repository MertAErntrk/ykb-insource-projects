"""Çakışan uzak sesler. Ağ ve ses izi yalnız sınırlı arka plan kuyruğunda çalışır."""
import os
import queue
import re
import threading
import time
from collections import Counter
from difflib import SequenceMatcher
from urllib.parse import urlsplit

import numpy as np
import requests

from stt import ORNEK, SttIstemci


class Ayirici:
    def __init__(self, ayar):
        self.url = ayar.get("ayristirma_url", "").strip().rstrip("/")
        u = urlsplit(self.url)
        yerel = u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")
        if not u.hostname or not (yerel or u.scheme == "https") or u.username or u.password or u.query or u.fragment:
            raise ValueError("ayristirma_url için HTTPS veya localhost gerekli")
        self.token = os.environ.get("BRIEFMIND_SEP_TOKEN", "").strip()
        if not self.token:
            raise ValueError("BRIEFMIND_SEP_TOKEN tanımsız")
        self.verify = ayar.get("ca_bundle") or True

    def __call__(self, x, bas, bit):
        headers = {"Authorization": "Bearer " + self.token, "Content-Type": "application/octet-stream",
                   "X-Start": str(bas), "X-End": str(bit)}
        data = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
        with requests.Session() as s:
            s.trust_env = False
            with s.post(self.url + "/v1/separate", headers=headers, data=data, timeout=(3, 20),
                        allow_redirects=False, verify=self.verify, stream=True) as r:
                if r.status_code == 204:
                    return None
                if (r.status_code != 200 or r.headers.get("Content-Type") != "application/octet-stream"
                        or int(r.headers.get("Content-Length", -1)) != 4 * len(x)):
                    raise ValueError("ayrıştırma yanıtı reddedildi")
                raw = r.raw.read(4 * len(x) + 1)
                if len(raw) != 4 * len(x):
                    raise ValueError("eksik kanal")
                return np.frombuffer(raw, dtype="<i2").reshape(-1, 2).T.astype(np.float32) / 32768


def imza(s):
    return (s["id"], s["bas"], s["bit"], s.get("speaker"), s.get("raw"),
            tuple(map(tuple, s.get("cakisma_araliklari") or ())))


def uygun(s):
    return (s.get("akis") == "loopback" and s.get("kaynak") == "ses" and s.get("cakisma")
            and not s.get("supheli") and s.get("durum") == "karar" and s.get("cakisma_araliklari")
            and 1 <= s["bit"] - s["bas"] <= 12)


def temiz(x, y):
    if y is None or y.shape != (2, len(x)) or not np.isfinite(y).all():
        return False
    taban = max(.0001, .025 * np.std(x))
    return min(np.std(y, axis=1)) >= taban and abs(np.corrcoef(y)[0, 1]) < .90


def farkli(a, b):
    x, y = [re.findall(r"\w+", s.casefold()) for s in (a, b)]
    return bool(x and y and SequenceMatcher(None, x, y).ratio() < .85)


class Canli:
    def __init__(self, servis, ayir, stt, iz, uygula, log):
        self.servis, self.ayir, self.stt = servis, ayir, stt
        self.iz, self.uygula, self.log = iz, uygula, log
        self.kuyruk = queue.Queue(maxsize=4)
        self.dur = threading.Event()
        self.nota_ekle = False
        self.say = Counter()
        self.son = {}
        self.isci = threading.Thread(target=self._calis, daemon=True, name="BriefMind-Ayristirma")
        self.isci.start()

    def ekle(self, s):
        if self.dur.is_set():
            return
        # Motor bu çağrıyı kendi kilidi altında yapar. Ağ, model ve ses okuma burada yok.
        if not uygun(s):
            if self.iz is None or not self.iz.kesin_mi(s) or self.kuyruk.qsize() >= 2:
                return
        anahtar = imza(s)
        if self.son.get(s["id"]) == anahtar:
            return
        try:
            self.kuyruk.put_nowait((time.monotonic(), dict(s)))
            self.son[s["id"]] = anahtar
        except queue.Full:
            self.say["dolu"] += 1

    def _coz(self, s):
        bas, bit = s["bas"], s["bit"]
        x = self.servis.tam_loopback(bas, bit)
        if x is None or len(x) < ORNEK or len(x) > 12 * ORNEK or not np.any(x):
            return "tampon"
        a, b = max(s["cakisma_araliklari"], key=lambda p: p[1] - p[0])
        # Tek seferde tüm klip. Çakışma dışındaki sözcükleri de koru.
        y = self.ayir(x, max(0., a - bas), min(len(x) / ORNEK, b - bas))
        if y is None:
            return "dogrulanmadi"
        if not temiz(x, y):
            return "kanal_reddi"
        kanallar = []
        for ses in y:
            if self.dur.is_set():
                return "iptal"
            ses = ses * (.85 / float(np.max(np.abs(ses))))
            seg = self.stt.coz(ses)
            p = dict(kaynak="loopback", bas_epoch=bas, bit_epoch=bit, rms=float(np.std(ses)))
            puan, metin = self.servis._puan(p, seg)
            if not metin or puan >= self.servis._esik("hal_supheli"):
                return "metin_reddi"
            kanal = {"text": " ".join(metin.split())}
            # Zamanlar klip başlangıcına göre saniye. Servis desteklemiyorsa boş kalır.
            zaman = [(w.get("start"), w.get("end")) for z in seg for w in z.get("words") or []
                     if isinstance(w, dict)]
            zaman = [(u, v) for u, v in zaman if isinstance(u, (float, int)) and isinstance(v, (float, int))
                     and 0 <= u < v <= bit - bas + .1]
            if zaman:
                kanal.update(bas=zaman[0][0], bit=zaman[-1][1])
            kanallar.append(kanal)
        if not farkli(*(k["text"] for k in kanallar)):
            return "kopya"
        if self.iz is not None:
            try:
                adaylar = self.iz.kanal_adlari(y, s.get("speaker", ""))
            except Exception:
                self.say["iz_hatasi"] += 1
                adaylar = None
            if adaylar:
                for kanal, ad in zip(kanallar, adaylar):
                    kanal["aday"] = ad
        if not self.dur.is_set() and self.uygula(imza(s), kanallar):
            return "eklendi"
        return "gec"

    def _calis(self):
        while not self.dur.is_set():
            try:
                t, s = self.kuyruk.get(timeout=.1)
            except queue.Empty:
                continue
            try:
                if self.dur.is_set() or time.monotonic() - t > 30:
                    self.say["gec"] += 1
                elif uygun(s):
                    durum = self._coz(s)
                    self.say[durum] += 1
                elif self.iz is not None:
                    self.iz.canli_ogren(s)
            except Exception as hata:
                self.say["hata"] += 1
                if self.say["hata"] == 1 and not self.dur.is_set():
                    self.log("Ayrıştırma atlandı, özgün metin korunuyor (" + type(hata).__name__ + ").")
            finally:
                self.kuyruk.task_done()

    def kapat(self, bekle=0):
        if self.dur.is_set():
            return
        son = time.monotonic() + bekle
        while self.kuyruk.unfinished_tasks and time.monotonic() < son:
            time.sleep(.025)
        self.dur.set()
        self.isci.join(.15)
        self.log("Ayrıştırma sonuçları " + str(dict(self.say)) + ", bekleyen " +
                 str(self.kuyruk.unfinished_tasks))


def kur(motor, servis, ayar):
    if ayar.get("ayristirma") is not True:
        return
    try:
        ayir = Ayirici(ayar)
        eski = servis.stt
        # Ayrı istemci, aynı kurumsal endpoint. Ek istekler ana STT'nin durumunu değiştirmez.
        stt = SttIstemci(eski.adres, model=eski.model, api_key=eski.api_key, proxy=eski.proxy,
                         verify=eski.verify, repetition_penalty=eski.repetition_penalty, zaman_asimi=12)
        stt.DENEME = 1
        stt.kelime_zamani = ayar.get("ayristirma_kelime_zamani") is True
        motor.ayristirma = Canli(servis, ayir, stt, motor.ses_izi, motor.kanal_yaz, motor.log)
        motor.ayristirma.nota_ekle = ayar.get("ayristirma_nota_ekle") is True
        motor.log("Çakışma ayrıştırması açık. Yalnız uzak katılımcı klipleri işlenir.")
    except Exception as hata:
        motor.log("Ayrıştırma başlatılamadı. Adres ve erişim anahtarını kontrol edin (" +
                  type(hata).__name__ + ").")
