"""Saha hatalari (11 Aralik): (1) Teams'te ekran paylasimi vb. toplanti penceresini kucultunce kayit kendiliginden
bitiyordu; (2) kayit bitip yeni toplantiya gecince ad alaninda eski ad kaliyor, Teams'teki toplanti listelenmiyor, ayni
saatteki iki toplanti sorulmuyordu. Gercek UIA/Teams/Outlook yok; adlar uydurma."""
import datetime as dt
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

import ayar as ayar_mod
import isler
import yakalayici as yak

QtCore = pytest.importorskip("PyQt5.QtCore")
QtWidgets = pytest.importorskip("PyQt5.QtWidgets")

SIMDI = dt.datetime(2026, 12, 11, 14, 10)


def _kayit(baslik, bas, bit, kisi=2):
    g = dt.datetime(2026, 12, 11)
    return {"baslik": baslik, "baslangic": g.replace(hour=bas[0], minute=bas[1]),
            "bitis": g.replace(hour=bit[0], minute=bit[1]), "katilimcilar": [f"K{i}" for i in range(kisi)]}


# ------------------------------------------------------------ toplanti_secenekleri (saf)

def test_secenek_yok():
    assert isler.toplanti_secenekleri({}, SIMDI) == ([], -1, False)


def test_teams_toplantisi_takvimde_yoksa_listelenir_ve_varsayilan_olur():
    biten = _kayit("Sabah Kontrol", (13, 0), (14, 0))
    s, v, emin = isler.toplanti_secenekleri(
        {"teams_adi": "Risk Gozden Gecirme", "teams_adlari": ["Risk Gozden Gecirme"], "secilen": None,
         "adaylar": [biten]}, SIMDI)
    assert [a["baslik"] for a in s] == ["Risk Gozden Gecirme", "Sabah Kontrol"]
    assert s[0]["teams"] is True and s[0]["acik"] is True
    assert v == 0 and emin is True
    assert "acik" not in s[1]


def test_eslesen_takvim_kaydi_varsayilan_ve_acik_isaretli():
    a = _kayit("Haftalik Proje Durumu", (14, 0), (15, 0))
    b = _kayit("Butce Planlama", (14, 0), (14, 30))
    s, v, emin = isler.toplanti_secenekleri(
        {"teams_adi": "Haftalik Proje Durumu", "teams_adlari": ["Haftalik Proje Durumu"], "secilen": a,
         "adaylar": [a, b]}, SIMDI)
    assert [x["baslik"] for x in s] == ["Haftalik Proje Durumu", "Butce Planlama"]
    assert v == 0 and emin is True and s[0]["acik"] is True and "acik" not in s[1]
    assert "acik" not in a                   # girdi sozlukleri degismez


def test_teams_te_iki_toplanti_acik_ikisi_de_listelenir_emin_degil():
    a = _kayit("Haftalik Proje Durumu", (14, 0), (15, 0))
    s, v, emin = isler.toplanti_secenekleri(
        {"teams_adi": "Haftalik Proje Durumu", "teams_adlari": ["Haftalik Proje Durumu", "Mimari Kurul"],
         "secilen": a, "adaylar": [a]}, SIMDI)
    assert [x["baslik"] for x in s] == ["Mimari Kurul", "Haftalik Proje Durumu"]
    assert all(x["acik"] for x in s)
    assert s[v]["baslik"] == "Haftalik Proje Durumu" and emin is False


def test_teams_yokken_suren_iki_toplantidan_en_son_baslayan_emin_degil():
    a = _kayit("Sabah Kontrol", (13, 30), (14, 30))
    b = _kayit("Butce Planlama", (14, 0), (15, 0))
    c = _kayit("Aksam Ozeti", (16, 0), (17, 0))
    s, v, emin = isler.toplanti_secenekleri({"teams_adi": "", "secilen": None, "adaylar": [a, b, c]}, SIMDI)
    assert len(s) == 3 and s[v]["baslik"] == "Butce Planlama" and emin is False


def test_teams_yokken_tek_suren_toplanti_emin():
    a = _kayit("Sabah Kontrol", (13, 0), (13, 30))
    b = _kayit("Butce Planlama", (14, 0), (15, 0))
    s, v, emin = isler.toplanti_secenekleri({"teams_adi": "", "secilen": None, "adaylar": [a, b]}, SIMDI)
    assert s[v]["baslik"] == "Butce Planlama" and emin is True


def test_takvim_belirsizken_benzer_kayit_secilir_ama_sorulur():
    a = _kayit("Proje Durum Toplantisi", (14, 0), (15, 0))
    b = _kayit("Proje Durum Toplantisi Ek", (14, 0), (15, 0))
    s, v, emin = isler.toplanti_secenekleri(
        {"teams_adi": "Proje Durum Toplantisi", "teams_adlari": ["Proje Durum Toplantisi"], "secilen": None,
         "adaylar": [a, b]}, SIMDI)
    assert len(s) == 2 and s[v]["acik"] is True and emin is False


def test_takvim_sorgula_teams_adlarini_toplanti_pencerelerinden_alir(monkeypatch):
    monkeypatch.setattr(yak, "toplanti_pencere_adlari", lambda: ["Mimari Kurul", "Risk"])
    gorulen = []
    monkeypatch.setattr(isler.outlook, "toplanti_esle", lambda ad: (gorulen.append(ad), (None, [], 0.0))[1])
    s = isler.takvim_sorgula()
    assert s["teams_adlari"] == ["Mimari Kurul", "Risk"] and s["teams_adi"] == "Mimari Kurul"
    assert gorulen == ["Mimari Kurul"]


def test_takvim_sorgula_hata_firlatmaz(monkeypatch):
    def patla():
        raise RuntimeError("uia")
    monkeypatch.setattr(yak, "toplanti_pencere_adlari", patla)
    monkeypatch.setattr(isler.outlook, "toplanti_esle", lambda ad: (None, [], 0.0))
    assert isler.takvim_sorgula()["teams_adlari"] == []


# ------------------------------------------------------------ yakalayici: pencere adlari ve suruyor

class _P:
    def __init__(self, ad, dugme=True, sinif="TeamsWebView", hwnd=0, patla=False):
        self.Name, self.ClassName, self.dugme, self.NativeWindowHandle, self.patla = ad, sinif, dugme, hwnd, patla


def _pencereler(monkeypatch, pencereler):
    class Kok:
        def GetChildren(self):
            return pencereler

    def bul(w, kimlik, derinlik=30):
        if w.patla:
            raise RuntimeError("oge kayboldu")
        return object() if w.dugme else None
    monkeypatch.setattr(yak.auto, "GetRootControl", lambda: Kok(), raising=False)
    monkeypatch.setattr(yak, "_bul_id", bul)


def test_toplanti_pencere_adlari_ana_pencere_ve_sohbet_ad_sayilmaz(monkeypatch):
    _pencereler(monkeypatch, [
        _P("Sohbet | Ayse Yilmaz | Microsoft Teams", dugme=False),
        _P("Takvim | Microsoft Teams", dugme=True),
        _P("Mimari Kurul | Microsoft Teams", dugme=True),
        _P("Alt yazılar | Risk Gozden Gecirme | Microsoft Teams", dugme=True),
        _P("Mimari Kurul | Microsoft Teams", dugme=True),
        _P("Kod | teams", sinif="Chrome", dugme=True),
    ])
    assert yak.toplanti_pencere_adlari() == ["Mimari Kurul", "Risk Gozden Gecirme"]


def test_toplanti_penceresi_var_altyazi_baslikli_pencereyi_de_sayar_ve_hwnd_hatirlar(monkeypatch):
    _pencereler(monkeypatch, [_P("Alt yazılar | Risk | Microsoft Teams", hwnd=4242)])
    yak.toplanti_hwnd_sifirla()
    assert yak.toplanti_penceresi_var() is True
    assert yak._SON_TOPLANTI_HWND[0] == 4242


def test_toplanti_suruyor_kucultulmus_pencere_suruyor_sayilir(monkeypatch):
    _pencereler(monkeypatch, [_P("Mimari Kurul | Microsoft Teams", hwnd=77)])
    yak.toplanti_hwnd_sifirla()
    assert yak.toplanti_suruyor() is True
    _pencereler(monkeypatch, [])                           # ekran paylasimi: pencere kucuk, agac okunamiyor
    monkeypatch.setattr(yak, "_simge_durumunda_acik", lambda h: h == 77)
    assert yak.toplanti_suruyor() is True
    monkeypatch.setattr(yak, "_simge_durumunda_acik", lambda h: False)   # pencere kapandi
    assert yak.toplanti_suruyor() is False


def test_toplanti_suruyor_uia_hatasinda_firlatir_penceresi_var_firlatmaz(monkeypatch):
    _pencereler(monkeypatch, [_P("Mimari Kurul | Microsoft Teams", patla=True)])
    yak.toplanti_hwnd_sifirla()
    assert yak.toplanti_penceresi_var() is False
    with pytest.raises(RuntimeError):
        yak.toplanti_suruyor()
    _pencereler(monkeypatch, [])                           # hata gecti: eski hata tasinmaz
    assert yak.toplanti_suruyor() is False


def test_simge_durumunda_acik_bos_hwnd():
    assert yak._simge_durumunda_acik(0) is False


# ------------------------------------------------------------ _PencereIzleyici (thread'siz)

class _SahteIs:
    """_UIAIsi yerine: baslat() isi hemen calistirir, sonuc bir sonraki adimda alinir."""

    def __init__(self):
        self.calisiyor = False
        self._bekleyen = None
        self.cagri = 0

    def baslat(self, fn, *args):
        self.cagri += 1
        try:
            self._bekleyen = (True, fn(*args), None)
        except Exception as e:
            self._bekleyen = (True, None, e)
        return True

    def sonuc_al(self):
        s, self._bekleyen = self._bekleyen, None
        return s or (False, None, None)


@pytest.fixture
def zaman(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(isler.saat, "simdi", lambda: t[0])
    return t


def _izleyici(koruma, hizli=1.0, yavas=1.0, yok=10.0):
    iz = isler._PencereIzleyici(hizli, yavas, yok, koruma=koruma)
    iz._is = _SahteIs()
    return iz


def _kos(iz, zaman, hazir, saniye, adim_sn=1.0):
    bitti = False
    for _ in range(int(saniye / adim_sn)):
        zaman[0] += adim_sn
        bitti = iz.adim(hazir) or bitti
    return bitti


def test_izleyici_koruma_kucultulmus_toplanti_bitmez(monkeypatch, zaman):
    monkeypatch.setattr(yak, "toplanti_suruyor", lambda: True)
    monkeypatch.setattr(yak, "toplanti_penceresi_var", lambda: False)
    iz = _izleyici(True)
    assert _kos(iz, zaman, False, 60) is False and iz.deger is True


def test_izleyici_koruma_kapali_eski_davranis_biter(monkeypatch, zaman):
    monkeypatch.setattr(yak, "toplanti_suruyor", lambda: True)
    monkeypatch.setattr(yak, "toplanti_penceresi_var", lambda: False)
    iz = _izleyici(False)
    assert _kos(iz, zaman, False, 60) is True


def test_izleyici_koruma_altyazi_okunurken_bitmez_okunamayinca_biter(monkeypatch, zaman):
    monkeypatch.setattr(yak, "toplanti_suruyor", lambda: False)
    iz = _izleyici(True)
    assert _kos(iz, zaman, True, 60) is False
    assert _kos(iz, zaman, False, 30) is True


def test_izleyici_koruma_gecici_uia_hatasi_bitirmez_kalici_hata_bitirir(monkeypatch, zaman):
    def patla():
        raise RuntimeError("uia")
    monkeypatch.setattr(yak, "toplanti_suruyor", patla)
    iz = _izleyici(True, yok=3.0)
    assert _kos(iz, zaman, False, 8) is False            # < HATA_YOK_SAYISI hata: bilinmiyor
    assert iz.deger is None
    assert _kos(iz, zaman, False, 30) is True            # arka arkaya hata: 'yok' sayilir, sonunda biter


def test_izleyici_koruma_hata_sayaci_basarida_sifirlanir(monkeypatch, zaman):
    sira = iter([RuntimeError("uia")] * 5 + [True] + [RuntimeError("uia")] * 5 + [True] * 100)

    def sonraki():
        x = next(sira)
        if isinstance(x, Exception):
            raise x
        return x
    monkeypatch.setattr(yak, "toplanti_suruyor", sonraki)
    iz = _izleyici(True, yok=3.0)
    assert _kos(iz, zaman, False, 40) is False and iz.deger is True


# ------------------------------------------------------------ app: ad tazeleme ve Yenile

@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


_GERCEK_YENILE = [None]


@pytest.fixture
def pencere(tmp_path, monkeypatch, qapp):
    import app
    _GERCEK_YENILE[0] = _GERCEK_YENILE[0] or app.Pencere.toplantilari_yenile
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    ayar_mod.uyarilari_sifirla()
    (tmp_path / "config.json").write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setattr(app.terim_mod, "uygulama_klasoru", lambda: str(tmp_path))
    monkeypatch.setattr(app.Pencere, "toplantilari_yenile", lambda self, elle=False: None)
    monkeypatch.setattr(app.Pencere, "saklama_uygula", lambda self: None)
    monkeypatch.setattr(app.Pencere, "llm_tani", lambda self, test=False: None)
    monkeypatch.setattr(app.Pencere, "kesinti_devam", lambda self: None)
    monkeypatch.setattr(app.outlook, "kullanici_adi", lambda: "Deneme Kisi")
    p = app.Pencere()
    baslatilan = []
    monkeypatch.setattr(p, "_baslat_devam", lambda sonuc: baslatilan.append(
        (p.toplanti_secici.currentText().strip(), sonuc)))
    p._baslatilan = baslatilan
    yield p
    p._kapaniyor = True
    p.hide()
    p.deleteLater()
    for _ in range(50):
        qapp.processEvents()


def _bugun(bas, bit):
    g = dt.datetime.now().replace(second=0, microsecond=0)
    return g + dt.timedelta(minutes=bas), g + dt.timedelta(minutes=bit)


def _aday(baslik, bas=-10, bit=50):
    b, e = _bugun(bas, bit)
    return {"baslik": baslik, "baslangic": b, "bitis": e, "katilimcilar": ["A", "B"]}


def _takvim(p, monkeypatch, sonuc):
    monkeypatch.setattr(p, "_takvim_getir", lambda geri, bekle=False: geri(sonuc))
    monkeypatch.setattr(p, "_tek_atim", lambda ms, fn: None)


def test_kayit_sonrasi_eski_ad_bayat_baslat_teams_toplantisini_secer(pencere, monkeypatch):
    p = pencere
    p.toplanti_secici.setEditText("Sabah Kontrol")
    p._son_kayit_basligi = p._oto_baslik = "Sabah Kontrol"        # toplanti_bitti boyle birakir
    _takvim(p, monkeypatch, {"teams_adi": "Risk Gozden Gecirme", "teams_adlari": ["Risk Gozden Gecirme"],
                             "secilen": None, "adaylar": [_aday("Sabah Kontrol", -70, -10)]})
    monkeypatch.setattr(p, "_toplanti_sor", lambda *a: pytest.fail("tek acik toplanti: sorulmamali"))
    p.baslat()
    assert p._baslatilan and p._baslatilan[-1][0] == "Risk Gozden Gecirme"


def test_kullanicinin_yazdigi_ad_takvim_sorgusuz_kullanilir(pencere, monkeypatch):
    p = pencere
    p.toplanti_secici.setEditText("Elle Yazilan")
    monkeypatch.setattr(p, "_takvim_getir", lambda *a, **k: pytest.fail("sorgu yapilmamali"))
    p.baslat()
    assert p._baslatilan == [("Elle Yazilan", {})]


def test_ayni_anda_iki_toplanti_baslatta_sorulur(pencere, monkeypatch):
    p = pencere
    _takvim(p, monkeypatch, {"teams_adi": "", "teams_adlari": [], "secilen": None,
                             "adaylar": [_aday("Butce Planlama", -20, 40), _aday("Mimari Kurul", -5, 55)]})
    sorulan = []

    def sor(adaylar, teams_adi):
        sorulan.append([a["baslik"] for a in adaylar])
        return adaylar[0]
    monkeypatch.setattr(p, "_toplanti_sor", sor)
    p.baslat()
    assert sorulan == [["Butce Planlama", "Mimari Kurul"]]
    assert p._baslatilan[-1][0] == "Butce Planlama"


def test_soru_hicbiri_ad_bos_birakilir(pencere, monkeypatch):
    p = pencere
    _takvim(p, monkeypatch, {"teams_adi": "", "teams_adlari": ["A Toplantisi", "B Toplantisi"], "secilen": None,
                             "adaylar": []})
    monkeypatch.setattr(p, "_toplanti_sor", lambda *a: None)
    p.baslat()
    yazili, sonuc = p._baslatilan[-1]
    assert yazili == "" and sonuc["adaylar"] == []


def test_zaman_asiminda_az_once_kaydedilen_ad_dusurulur(pencere, monkeypatch):
    p = pencere
    p.toplanti_secici.setEditText("Sabah Kontrol")
    p._son_kayit_basligi = p._oto_baslik = "Sabah Kontrol"
    _takvim(p, monkeypatch, {})
    p.baslat()
    assert p._baslatilan[-1][0] == ""


def test_yenile_teams_toplantilarini_listeler_ve_secer(pencere, monkeypatch):
    p = pencere
    p.toplanti_secici.setEditText("Sabah Kontrol")
    p._oto_baslik = "Sabah Kontrol"
    loglar = []
    monkeypatch.setattr(p, "log", lambda m: loglar.append(m))
    p._takvim_uygula({"teams_adi": "Risk", "teams_adlari": ["Risk", "Mimari Kurul"], "secilen": None,
                      "adaylar": [_aday("Sabah Kontrol", -70, -10)]}, elle=True)
    etiketler = [p.toplanti_secici.itemText(i) for i in range(p.toplanti_secici.count())]
    assert len(etiketler) == 3 and etiketler[0].startswith("Teams  Risk") and "Teams'te açık" in etiketler[0]
    assert p.toplanti_secici.currentText() == "Risk"
    assert any("Teams'te açık 2" in m for m in loglar)
    assert not any("Risk" in m for m in loglar)          # log'a toplanti adi yazilmaz


def test_zamanlayici_yenilemesi_kullanici_secimini_ezmez(pencere, monkeypatch):
    p = pencere
    sonuc = {"teams_adi": "Risk", "teams_adlari": ["Risk"], "secilen": None,
             "adaylar": [_aday("Butce Planlama")]}
    p._takvim_uygula(sonuc)
    assert p.toplanti_secici.currentText() == "Risk"
    p.toplanti_secici.setCurrentIndex(1)
    p._toplanti_elle_secildi(1)                          # kullanici listeden secti
    p._takvim_uygula(sonuc)
    assert p.toplanti_secici.currentText() == "Butce Planlama"
    p._takvim_uygula(sonuc, elle=True)                   # Yenile: varsayilana doner
    assert p.toplanti_secici.currentText() == "Risk"


def test_zamanlayici_yenilemesi_toplanti_kalmayinca_otomatik_adi_temizler(pencere, monkeypatch):
    p = pencere
    p._takvim_uygula({"teams_adi": "Risk", "teams_adlari": ["Risk"], "secilen": None, "adaylar": []})
    assert p.toplanti_secici.currentText() == "Risk"
    p._takvim_uygula({"teams_adi": "", "teams_adlari": [], "secilen": None, "adaylar": []})
    assert p.toplanti_secici.currentText() == ""


def test_kayit_surerken_yenile_listeye_dokunmaz(pencere, monkeypatch):
    p = pencere
    monkeypatch.setattr(p, "_yakalama_suruyor", lambda: True)
    loglar = []
    monkeypatch.setattr(p, "log", lambda m: loglar.append(m))
    monkeypatch.setattr(p, "_takvim_getir", lambda *a, **k: pytest.fail("sorgu yapilmamali"))
    _GERCEK_YENILE[0](p, elle=True)
    assert any("Kayıt sürerken" in m for m in loglar)
    loglar.clear()
    _GERCEK_YENILE[0](p, elle=False)                   # zamanlayici: sessiz
    assert loglar == []


def test_ayar_varsayilani_ve_semasi():
    assert ayar_mod.varsayilanlar()["pencere_korumasi"] is True
    assert "pencere_korumasi" in ayar_mod.SEMA
