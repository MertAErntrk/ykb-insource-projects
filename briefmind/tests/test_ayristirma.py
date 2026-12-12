"""Gerçek kayıt, kimlik bilgisi veya model ağırlığı gerektirmeyen entegrasyon testleri."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

import ayristirma as ay
import motor
import ses
import ses_izi
from test_asama2 import A_, B_, _motor
from test_motor_faz1 import T0, akit, saat_kur, karar
from test_ses_izi import SahteCikarici, birim


def dalga(n):
    t = np.arange(n) / 16000
    return np.array([.32 * np.sin(540*t), .25 * np.cos(830*t)], dtype=np.float32)


def servis():
    v = ses.SesServisi("https://ornek.invalid", model="whisper-test", verify=True)
    h = ses.HalkaTampon(45)
    h.ekle(0, dalga(30 * 16000).sum(axis=0))
    v.akislar = [SimpleNamespace(kaynak="loopback", _capalar=[(0, T0)], halka=h,
                                 epoch_ornek=lambda t: (t - T0) * 16000)]
    return v


def kayit(m, saat):
    sozler = [(A_, 1, 4), (B_, 6, 9), (A_, 11, 14), (B_, 16, 19), (A_, 21, 26), (B_, 21.2, 26)]
    klipler = [(i+1, "loopback", a, b, "Kayıt bugün işlenecek.") for i, (_, a, b) in enumerate(sozler[:5])]
    akit(m, saat, sozler, klipler, 30)
    return m.mevcut[-1]


@pytest.mark.parametrize("notta", [True, False])
def test_canli_not_ve_gec_karar(tmp_path, monkeypatch, notta):
    saat = saat_kur(monkeypatch)
    m = _motor(tmp_path)
    stt = Mock()
    stt.coz.side_effect = [[{"text": "Raporu yarın göndereceğim.", "words": [{"start": .2, "end": 1.1}]}],
                           [{"text": "Test tablosunu kontrol ediyorum."}]]
    worker = ay.Canli(servis(), lambda x, *_: dalga(len(x)), stt, None, m.kanal_yaz, m.log)
    worker.nota_ekle = notta
    m.ayristirma = worker
    try:
        s = kayit(m, saat)
        worker.kuyruk.join()
        assert s["cakisma"] and s["cakisma_araliklari"] and s["kanallar"][0]["bas"] == .2
        assert s["text"] == s["raw"] == "Kayıt bugün işlenecek."
        assert stt.coz.call_count == 2
        assert motor.satir_metni(s).startswith("⟨")
        assert ("Raporu" in motor.satir_metni(s)) == notta
        assert not motor.kesin_ad_mi(s)
        once = ay.imza(s)
        with m._iz_kilit:
            m._karar_uygula(karar(5, A_))
        assert not s.get("kanallar") and not m.kanal_yaz(once, [{}, {}])
    finally:
        m.kapat()
    assert not worker.isci.is_alive()


def test_tampon():
    v = servis()
    assert v.tam_loopback(T0-1, T0+1) is None
    assert len(v.tam_loopback(T0+1, T0+3)) == 32000
    v.akislar[0]._capalar.append((32000, T0))
    assert v.tam_loopback(T0+1, T0+3) is None


def test_ana_api_korunur(monkeypatch, tmp_path):
    v = servis()
    m = _motor(tmp_path)
    ay.kur(m, v, {})
    assert m.ayristirma is None
    monkeypatch.setenv("BRIEFMIND_SEP_TOKEN", "unit")
    ay.kur(m, v, {"ayristirma": True, "ayristirma_url": "http://ornek.invalid"})
    assert m.ayristirma is None
    ay.kur(m, v, {"ayristirma": True, "ayristirma_url": "https://ornek.invalid",
                  "ayristirma_kelime_zamani": True})
    assert m.ayristirma.stt.model == v.stt.model and m.ayristirma.stt.adres == v.stt.adres
    assert m.ayristirma.stt.kelime_zamani and not v.stt.kelime_zamani
    m.kapat()


@pytest.mark.parametrize("tip", ["yok", "kopya", "hata", "tek", "metin"])
def test_ozgun_korunur(tmp_path, monkeypatch, tip):
    saat = saat_kur(monkeypatch)
    m = _motor(tmp_path)
    def ayir(x, *_):
        if tip == "yok":
            return None
        if tip == "hata":
            raise TimeoutError
        if tip == "kopya":
            return np.array([x, x])
        return dalga(len(x))
    stt = Mock()
    stt.coz.return_value = [] if tip == "tek" else [{"text": "Tabloyu göndermek istiyorum."}]
    w = m.ayristirma = ay.Canli(servis(), ayir, stt, None, m.kanal_yaz, m.log)
    s = kayit(m, saat)
    w.kuyruk.join()
    assert not s.get("kanallar") and s["text"] == "Kayıt bugün işlenecek."
    assert stt.coz.call_count == {"metin": 2, "tek": 1}.get(tip, 0)
    m.kapat()


def test_isimler_iki_guclu_aday():
    iz = ses_izi.SesIzi(SahteCikarici({1: birim(1), 2: birim(0, 1)}), lambda *_: None)
    x = np.ones(40000)
    for _ in range(5):
        iz.merkezler.ekle(A_, birim(1))
        iz.merkezler.ekle(B_, birim(0, 1))
    assert iz.kanal_adlari([2*x, x], A_+" / "+B_) == [B_, A_]
    assert iz.kanal_adlari([x, x], A_+" / "+B_) is None
    assert iz.kanal_adlari([x, 2*x], A_+" / başkası") is None


def test_stt_desteklemeyen_api():
    stt = servis().stt
    stt.kelime_zamani = True
    stt._oturum.post = Mock(side_effect=[Mock(status_code=422), Mock(status_code=200,
                            json=lambda: {"text": "Merhaba"})])
    assert stt.coz(np.ones(16000))[0]["text"] == "Merhaba"
    a, b = stt._oturum.post.call_args_list
    assert "timestamp_granularities[]" in a.kwargs["data"]
    assert "timestamp_granularities[]" not in b.kwargs["data"]


def test_sunucu(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from deploy.ayristirma.servis import uygulama, dogrula
    monkeypatch.setenv("BRIEFMIND_SEP_TOKEN", "test")
    assert dogrula([(0, 1, "a"), (.6, 2, "b")], .5, 1)
    assert not dogrula([(0, 1, "a"), (1, 2, "b")], .5, 1)
    model = Mock(side_effect=[None, dalga(16000).T])
    with TestClient(uygulama(lambda: model)) as client:
        data = bytes(32000)
        assert client.post("/v1/separate", content=data).status_code == 401
        h = {"Authorization": "Bearer test", "Content-Type": "application/octet-stream",
             "X-Start": "0.2", "X-End": "0.9"}
        def gonder(d):
            return client.post("/v1/separate", content=d, headers=h)
        assert gonder(bytes(10)).status_code == 413
        assert gonder(data).status_code == 204
        r = gonder(data)
        assert r.status_code == 200 and len(r.content) == 64000
        assert np.allclose(np.frombuffer(r.content, "<i2").reshape(-1, 2)/32767, dalga(16000).T, atol=.00004)


def test_gercek_http_ve_kapanis(tmp_path, monkeypatch):
    """Yerel HTTP taşıması, gerçek istemciler. Modeller ve ses cihazı sentetik."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    istekler = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            veri = self.rfile.read(int(self.headers["Content-Length"]))
            istekler.append((self.path, self.headers.get("Authorization")))
            if self.path == "/v1/separate":
                cevap = (dalga(len(veri)//2).T * 32767).astype("<i2").tobytes()
                tip = "application/octet-stream"
            else:
                t = ("Bugün durum raporunu hazırladım." if len(istekler) == 2
                     else "Dosyaları bu akşam gönderirim.")
                cevap = json.dumps({"text": t, "words": [{"start": .4, "end": 3.5}]}).encode()
                tip = "application/json"
            self.send_response(200)
            self.send_header("Content-Length", str(len(cevap)))
            self.send_header("Content-Type", tip)
            self.end_headers()
            self.wfile.write(cevap)

    monkeypatch.setenv("BRIEFMIND_SEP_TOKEN", "ayir-test")
    m = _motor(tmp_path)
    v = servis()
    saat = saat_kur(monkeypatch)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            v.stt.adres = "http://127.0.0.1:" + str(server.server_port)
            v.stt.api_key = "stt-test"
            v.stt.proxy = False
            ay.kur(m, v, dict(ayristirma=True, ayristirma_url=v.stt.adres, ayristirma_kelime_zamani=True))
            s = kayit(m, saat)
            m.bitir()
            assert istekler == [("/v1/separate", "Bearer ayir-test")] + [
                ("/v1/audio/transcriptions", "Bearer stt-test")] * 2
            assert s["kanallar"][0]["bas"] == .4
            assert m.tum_satirlar()[-1]["kanallar"] == s["kanallar"]
            assert not s["kanal_notu"]
        finally:
            m.kapat()
            server.shutdown()
            th.join()
