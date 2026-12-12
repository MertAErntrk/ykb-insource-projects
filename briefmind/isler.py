"""
isler.py — arayuzu dondurmamasi gereken isler (QThread): yakalama, not uretimi, yeniden ozetleme, soru, takvim/Outlook/
STT testi (ArkaIs), onceki oturumun STT kesinti kuyrugu (KesintiDevamIsi).
"""
import contextlib
import datetime as dt
import os
import threading
import time
import traceback

from PyQt5 import QtCore

import ayar as ayar_mod
import llm
import motor as motor_mod
import outlook
import saat
import yakalayici as yakalayici_mod
from motor import Motor
from yakalayici import Yakalayici, ekran_okuyucu

try:
    import uiautomation as auto
    _UIA_THREAD = getattr(auto, "UIAutomationInitializerInThread", None)
except Exception:                       # Windows disi ortamda import edilemez
    _UIA_THREAD = None


def hata_logla(tb):
    """Is parcacigi hatasini hata.log'a ekler (%LOCALAPPDATA%\\BriefMind\\hata.log; yazilamazsa uygulama klasoru);
    asla yeni hata uretmez."""
    ayar_mod.hata_yaz(f"\n===== {dt.datetime.now():%Y-%m-%d %H:%M:%S} =====\n{tb}")



def _ses_esikleri(esikler):
    """SesServisi esikleri: ses_defteri / kurtarma / mutabakat config'te yoksa konusmaci.VARSAYILAN_ESIKLER'den
    (ses.py anahtar yoksa 0 sayar; eski config.json'da ses ile konusmaci ayni bayragi gormeli)."""
    import konusmaci
    e = dict(esikler or {})
    for a in ("ses_defteri", "kurtarma", "mutabakat"):
        e.setdefault(a, konusmaci.VARSAYILAN_ESIKLER[a])
    return e

class _UIAIsi:
    """Okuma dongusunu bloke etmeden TEK bir UIA isini ayri thread'de calistirir (thread'in kendi UIA/COM baslatmasi).
    Dongu yalniz calisiyor / sonuc_al() ile bakar. Ayni anda en fazla bir is."""

    def __init__(self, ad):
        self.ad = ad
        self._t = None
        self._bitti = True                  # calisan is yok
        self._alindi = True
        self._sonuc = None
        self._hata = None

    @property
    def calisiyor(self):
        return not self._bitti

    def baslat(self, fn, *args):
        if self.calisiyor:
            return False
        self._bitti, self._alindi, self._sonuc, self._hata = False, False, None, None
        self._t = threading.Thread(target=self._calis, args=(fn,) + args, daemon=True, name="uia-" + self.ad)
        self._t.start()
        return True

    def _calis(self, fn, *args):
        sonuc, hata = None, None
        try:
            with (_UIA_THREAD() if _UIA_THREAD else contextlib.nullcontext()):
                sonuc = fn(*args)
        except Exception as e:
            hata = e
        self._sonuc, self._hata = sonuc, hata
        self._bitti = True                  # en son: sonuc/hata yayinlandi

    def sonuc_al(self):
        """Biten isin sonucu BIR KEZ: (True, sonuc, hata) | (False, None, None)."""
        if self._bitti and not self._alindi:
            self._alindi = True
            return True, self._sonuc, self._hata
        return False, None, None


class _PencereIzleyici:
    """Toplanti penceresi (Ayril dugmesi) hala var mi? toplanti_penceresi_var() UIA yuruyusudur (Teams buyukken > 1,8 sn):
    okuma dongusunde calisirsa her seferinde okuma boslugu acar (gercek toplanti: 347 satirin 298'i kapsama_yok).
    Bu yuzden ayri thread'de, yalniz panel okunamiyorken (hizli_sn) ya da en az yavas_sn'de bir calisir; dongu yalniz
    onbellekteki sonuca bakar. adim() -> True: pencere yok_sn'dir yok (toplanti bitti).
    koruma (config pencere_korumasi): yakalayici.toplanti_suruyor kullanilir (simge durumundaki toplanti penceresi suruyor
    sayilir, UIA hatasi 'bilinmiyor'), altyazi okunurken (hazir) toplanti bitmis sayilmaz. Arka arkaya HATA_YOK_SAYISI
    hata 'yok' sayilir (kalici hata otomatik bitisi sonsuza dek engellemesin). koruma=False: eski davranis birebir."""

    HATA_YOK_SAYISI = 6

    def __init__(self, hizli_sn, yavas_sn, yok_sn, koruma=False):
        self.hizli_sn, self.yavas_sn, self.yok_sn = hizli_sn, yavas_sn, yok_sn
        self.koruma = bool(koruma)
        self._is = _UIAIsi("pencere")
        self._son_istek = saat.simdi()
        self.deger = None                   # son kesin sonuc: True/False | None (henuz yok)
        self._yok_bas = None                # ardisik 'yok' sonuclarinin ilk bitis ani
        self._hata_sayisi = 0
        self.kontrol_sayisi = 0
        if self.koruma:
            try:
                yakalayici_mod.toplanti_hwnd_sifirla()
            except Exception:
                pass

    def adim(self, hazir):
        bitti, sonuc, hata = self._is.sonuc_al()
        simdi = saat.simdi()
        if bitti:
            self._son_istek = simdi             # aralik denetimin BITISINDEN sayilir (yavas yuruyus ard arda donmesin)
        if bitti and self.koruma:
            if hata is None:
                self._hata_sayisi = 0
            else:
                self._hata_sayisi += 1
                if self._hata_sayisi >= self.HATA_YOK_SAYISI:
                    hata, sonuc = None, False
        if bitti and hata is None:
            self.deger = bool(sonuc)
            self._yok_bas = None if self.deger else (self._yok_bas or simdi)
        if self.koruma and hazir:
            self._yok_bas = None                # altyazi okunuyor: toplanti suruyor (dugme bu an bulunamasa da)
        if self.deger is False and self._yok_bas is not None and simdi - self._yok_bas >= self.yok_sn:
            return True
        aralik = self.hizli_sn if (not hazir or self.deger is False) else self.yavas_sn
        if not self._is.calisiyor and simdi - self._son_istek >= aralik:
            self._son_istek = simdi
            self.kontrol_sayisi += 1
            if self.koruma:
                self._is.baslat(lambda: yakalayici_mod.toplanti_suruyor())
            else:
                self._is.baslat(lambda: yakalayici_mod.toplanti_penceresi_var())
        return False


class ToplantiOnerici:
    """F8 (yalniz oneri): bostayken Teams toplanti penceresi gorulunce toplanti basina BIR KEZ True. Pencere kapa_sn boyunca
    yokken yeniden kurulur (kisa kaybolup gelmek yeni toplanti sayilmaz). Qt'siz; adim(pencere_var, simdi) -> bool."""

    def __init__(self, kapa_sn=30.0):
        self.kapa_sn = kapa_sn
        self._onerildi = False
        self._yok_bas = None

    def sifirla(self):
        """Kayit baslarken: durum temiz (sonraki bostaki pencere yeni toplanti sayilir)."""
        self._onerildi = False
        self._yok_bas = None

    def bitti(self, simdi):
        """Kayit bitince: pencere goruldu ve onerildi sayilir; yalniz kapa_sn yok olduktan sonra yeniden kurulur."""
        self._onerildi = True
        self._yok_bas = simdi

    def adim(self, pencere_var, simdi):
        if pencere_var:
            self._yok_bas = None
            if not self._onerildi:
                self._onerildi = True
                return True
            return False
        if self._yok_bas is None:
            self._yok_bas = simdi
        elif simdi - self._yok_bas >= self.kapa_sn:
            self._onerildi = False
        return False


class _YavasDongu:
    """Okuma dongusunun gercek periyodu esigi sure_sn boyunca asarsa BIR KEZ log (toparlanip yine yavaslarsa yeniden)."""

    def __init__(self, esik_sn, sure_sn, log_fn):
        self.esik_sn, self.sure_sn, self.log_fn = esik_sn, sure_sn, log_fn
        self._bas = None
        self._n = 0
        self._top = self._oku_top = self._uyku_top = 0.0
        self._loglandi = False

    def adim(self, simdi, periyot, oku_sn, uyku_sn):
        """simdi: monotonik an; periyot: bir onceki okuma baslangicindan beri; oku_sn/uyku_sn: o turun okuma/uyku suresi."""
        if periyot is None or periyot <= self.esik_sn:
            self._bas, self._n, self._top, self._oku_top, self._uyku_top = None, 0, 0.0, 0.0, 0.0
            self._loglandi = False
            return
        if self._bas is None:
            self._bas = simdi - periyot
        self._n += 1
        self._top += periyot
        self._oku_top += oku_sn
        self._uyku_top += uyku_sn
        if not self._loglandi and simdi - self._bas > self.sure_sn:
            self._loglandi = True
            n = self._n
            self.log_fn(f"okuma döngüsü yavaş: periyot ort. {self._top / n:.1f} sn (okuma {self._oku_top / n:.2f} sn, "
                        f"bekleme {self._uyku_top / n:.2f} sn, diğer {max(0.0, (self._top - self._oku_top - self._uyku_top) / n):.2f} sn), "
                        f"{int(simdi - self._bas)} sn'dir; konuşmacı eşleşmesi zayıflayabilir")


class YakalamaIsi(QtCore.QThread):
    """Toplanti boyunca calisir: ses olaylari (SesServisi olay_fn) ve altyazi okumalari (Yakalayici okuma_fn) -> motor.
    Bitince salt-okunur belirsizler listesini yayar.
    Her yolda (hata dahil) motor.bitir() bir kez cagrilir ve toplanti_bitti yayilir; hata ayrica hata sinyaliyle.
    terimler: paylasilan terim.TerimHavuzu (None: toplantiya ozel havuz). Whisper prompt'u terim.prompt(seri, adlar).
    durdur(hizli=True) (uygulama kapanisi): ses servisinin durmasi ve motor.bitir() KAPANIS_SN icinde sonuclanmazsa
    beklenmez (arka plan thread'inde surer); acik parca motor.bitir()'in basinda diske yazildigi icin veri kaybolmaz.
    Arayuz toplanti_bitti'yi thread'in finished sinyalinden SONRA isler (Baslat ancak thread gercekten bittiginde acilir)."""
    olay = QtCore.pyqtSignal(str, object)
    durum = QtCore.pyqtSignal(str)
    toplanti_bitti = QtCore.pyqtSignal(list)
    toplanti_kapandi = QtCore.pyqtSignal()      # F8: pencere-yok donemi basina bir kez (otomatik bitirmeden once)
    hata = QtCore.pyqtSignal(str)
    KAPANIS_SN = 30                         # hizli kapanista ses servisi + acik parcanin diske yazilmasi icin toplam sure
    PENCERE_HIZLI_SN = 5.0                  # toplanti penceresi denetimi: panel okunamiyorken (ayri thread)
    PENCERE_YAVAS_SN = 30.0                 # ... panel okunuyorken en az bu aralikla
    PENCERE_YOK_SN = 45.0                   # pencere bu kadar sn yoksa toplanti bitti kabul edilir
    DONGU_YAVAS_SN = 10.0                   # okuma periyodu 2*OKUMA_ARALIK'i bu kadar sn asarsa bir kez log
    ALTYAZI_DENEME_SN = 8                   # altyazi acma denemeleri: 8, 16 sn

    def __init__(self, baslik, ctx, terimler, duzelt, otobitir, ayar=None, sablon=None, sablon_neden=None):
        super().__init__()
        self.baslik, self.ctx, self.terimler, self.duzelt, self.otobitir = baslik, ctx, terimler, duzelt, otobitir
        self.ayar = ayar or {}
        self.sablon, self.sablon_neden = sablon, sablon_neden     # Baslat'ta secilen tur (None: ayar / otomatik, bugunku yol)
        self.motor = None
        self.ses_servisi = None
        self._dur = False
        self._bitirildi = False
        self._son_tarih = None              # hizli kapanis son tarihi (saat.simdi epoch'u) | None

    def durdur(self, hizli=False):
        if hizli and self._son_tarih is None:
            self._son_tarih = saat.simdi() + self.KAPANIS_SN
        self._dur = True

    def _sinirli(self, fn, pay=1.0):
        """Normal kapanista fn() dogrudan; hizli kapanista arka plan thread'inde, kalan surenin `pay` kadari beklenerek.
        -> (bitti, sonuc, istisna). bitti False: sure doldu, fn arka planda surer (daemon)."""
        if self._son_tarih is None:
            try:
                return True, fn(), None
            except Exception as e:
                return True, None, e
        kutu = {}

        def is_():
            try:
                kutu["sonuc"] = fn()
            except Exception as e:
                kutu["hata"] = e
            finally:
                kutu["bitti"] = True
        t = threading.Thread(target=is_, daemon=True, name="kapanis-" + str(getattr(fn, "__name__", "is")))
        t.start()
        t.join(max(0.2, (self._son_tarih - saat.simdi()) * pay))
        return bool(kutu.get("bitti")), kutu.get("sonuc"), kutu.get("hata")

    def run(self):
        belirsizler = []
        try:
            self._yakala()
        except Exception as e:
            hata_logla(traceback.format_exc())
            self._bildir(f"Yakalama hatası: {type(e).__name__}: {e}")
        finally:
            belirsizler = self._kapat()
            self.toplanti_bitti.emit(belirsizler)    # arayuz motoru baglar, Baslat'i acar, notu baslatir

    def _bildir(self, mesaj):
        """Hata: gunluge + hata sinyali (arayuz ana thread'de gosterir)."""
        try:
            self.olay.emit("log", f"✖ {mesaj}")
            self.hata.emit(mesaj)
        except Exception:
            pass

    def _kapat(self):
        """Ses servisini durdurur, motor.bitir()'i EN FAZLA BIR KEZ cagirir -> belirsizler (hata olursa [])."""
        if self.ses_servisi:
            self.durum.emit("Ses kuyruğu boşaltılıyor…")
            bitti, _, hata = self._sinirli(self.ses_servisi.durdur, pay=0.6)
            if hata is not None:
                hata_logla("".join(traceback.format_exception(type(hata), hata, hata.__traceback__)))
                self._bildir(f"Ses servisi durdurulamadı: {type(hata).__name__}: {hata}")
            elif not bitti:
                self.olay.emit("log", f"! ses servisi {self.KAPANIS_SN} sn sınırında durmadı; açık parça yine de "
                                      "diske yazılıyor")
        if self.motor is None or self._bitirildi:
            return []
        self._bitirildi = True
        try:
            self.motor.defter_bosalt()                # ses durdu: kalan metinsiz olaylar bir kez cekilir
        except Exception as e:
            hata_logla(f"defter bosaltilamadi: {type(e).__name__}: {e}")
        self.motor.ses_defteri_fn = None
        self.motor.kurtar_fn = None
        self.motor.yeniden_kes_fn = None              # ses durdu: bitiste devir bolunmez ('A → B')
        self.motor.yeniden_bul_fn = None              # yakalayici durdu: panel yeniden aranamaz
        self.durum.emit("Parçalar tamamlanıyor…")
        bitti, belirsizler, hata = self._sinirli(self.motor.bitir)
        if hata is not None:
            hata_logla("".join(traceback.format_exception(type(hata), hata, hata.__traceback__)))
            self._bildir(f"Parçalar tamamlanamadı: {type(hata).__name__}: {hata}")
            return []
        if not bitti:
            self.olay.emit("log", "! kapanış sınırı doldu: açık parça diske yazıldı, özetler arka planda sürüyor "
                                  "(eksikse Geçmiş → Yeniden özetle)")
            return []
        return belirsizler or []

    def _olay_log(self, mesaj, **ek):
        """Gunluk: motor.olay_kaydet (Olaylar + olaylar.jsonl) varsa o, yoksa (sahte motor) yalniz Olaylar."""
        kaydet = getattr(self.motor, "olay_kaydet", None)
        if kaydet is not None:
            kaydet(mesaj, **ek)
        else:
            self.olay.emit("log", mesaj)

    def _ipucu(self, akis=None):
        """Whisper prompt'u: katilimci adlari + serinin <=20 ilgili terimi (<=~380 karakter). Bos olabilir."""
        return self.motor.terimler.prompt(self.motor.seri, list(self.motor.katilimcilar))

    def _stt_yok(self, neden):
        """Ses servisi kurulamadi/baslatilamadi: altyazi moduna DUSULMEZ; arayuz 'STT yok' durumunu gosterir."""
        self.olay.emit("log", f"✖ ses yakalama başlatılamadı: {neden} — transkript yazılamayacak "
                              "(Teams altyazı metni transkripte girmez)")
        durum = {"durum": "kesinti", "bas": saat.simdi(), "bekleyen": 0, "kayit": False, "eksik": [],
                 "hata": str(neden)[:200]}
        self.motor.stt_durumu_ayarla(durum)
        self.olay.emit("stt_durum", durum)

    def _yakala(self):
        tarih = dt.date.today()
        klasor = motor_mod.yeni_klasor(self.baslik, tarih)
        if self.ayar.get("kaynak", "ses") != "ses":
            # 'altyazi' / 'ikisi' kaldirildi (MIMARI_v3 §3): metin hep sesten, konusmaci altyazi zamanindan
            self.olay.emit("log", f"! kaynak '{self.ayar.get('kaynak')}' artık yok, ses kullanılıyor "
                                  "(altyazı metni yalnız 'altyazi_yedek' açıkken ve STT yokken girer)")
        katilimcilar = list(self.ctx.get("katilimcilar") or [])
        secilen = {"sablon_neden": self.sablon_neden} if self.sablon and self.sablon_neden else {}   # Baslat'ta secilen tur
        self.motor = Motor(klasor, self.baslik, tarih, self.terimler, katilimcilar,
                           self.ctx.get("gundem", ""), duzelt=self.duzelt, davet=self.ctx.get("davet"),
                           olay=lambda t, v: self.olay.emit(t, v),
                           kaynak="ses", ben=outlook.ben_adi(self.ayar),   # ayar bossa Outlook/Windows tam adi
                           sablon=self.sablon or self.ayar.get("not_sablonu", "otomatik"),    # otomatik: davet konusu/metninden
                           esikler=self.ayar.get("esikler"),
                           altyazi_yedek=bool(self.ayar.get("altyazi_yedek", False)), **secilen)
        self.olay.emit("log", f"Klasör: {klasor}")
        try:                                              # davet + onceki not terimleri bu serinin havuzuna (prompt icin)
            self.motor.terimleri_hazirla()
        except Exception as e:
            self.olay.emit("log", f"! davet terimleri alınamadı: {e!r}")
        olcum = bool(self.ayar.get("olcum_kaydi", False))
        try:
            import ses as ses_mod
            self.ses_servisi = ses_mod.SesServisi(
                self.ayar.get("stt_url", ""),
                ipucu_fn=self._ipucu,                           # terim.prompt(seri, adlar): ad + <=20 ilgili terim
                mod="otomatik",
                mik_cihaz=self.ayar.get("mikrofon_cihaz"),      # config.json: elle ayar (numara ya da ad); yoksa otomatik seçim
                cihaz_otomatik=self.ayar.get("cihaz_otomatik", True),   # false: eski yol (Windows varsayılanları)
                altyazi_fn=ses_mod.altyazi_son_fn(self.motor),  # altyazıda konuşma var ama loopback sessiz: uyarı
                olay=lambda t, v: self.olay.emit(t, v),
                olay_fn=self.motor.ses_olayi,                   # C1: klip / bosluk / kulaklik -> motor
                model=self.ayar.get("stt_model", "whisper"), api_key=self.ayar.get("stt_key", ""),
                proxy=self.ayar.get("stt_proxy", True),   # false: Windows proxy'sini atla (kopmalar icin)
                verify=ayar_mod.tls_dogrulama(self.ayar),
                esikler=_ses_esikleri(self.ayar.get("esikler")),   # hal_*, ipucu_rms; Asama 1 bayraklari konusmaci ile ayni
                stt_ipucu=bool(self.ayar.get("stt_ipucu", True)),
                stt_repetition_penalty=self.ayar.get("stt_repetition_penalty"))
            # cizelge_fn verilmez: STT aninda altyazi henuz gelmemistir (gecikme L); cizelge kurali konusmaci karari
            # gelince Motor tarafindan uygulanir (motor.cizelge_etkin)
            if olcum:
                self.ses_servisi.olcum_kaydi_ac(klasor)       # olcum/klipler/*.wav + klipler.jsonl (kesinti diski dahil)
            elif self.ayar.get("kesinti_kaydi", False):
                self.ses_servisi.kesinti_kaydi_ac(klasor)     # STT yokken klipler diske, donunce cozulur
            self.motor.yeniden_kes_fn = self.ses_servisi.yeniden_kes
            # K1: ses_dusen olaylari motor uzerinden konusmaciya; sayaclar meta 'ses' (yalniz ses_defteri bayragi 1)
            self.motor.ses_defteri_fn = getattr(self.ses_servisi, "etkinlik_al", None)
            self.motor.kurtar_fn = getattr(self.ses_servisi, "kurtar", None)       # K3: kacan soz kurtarma
            self.motor.ses_sayac_fn = getattr(self.ses_servisi, "sayaclar", None)
            if self.ayar.get("ses_izi", False):               # Faz 6: altyazisiz '?' satirlara ses izi yardimi
                self.motor.ses_izi_kur(self.ayar, self.ses_servisi.ses_al)
            if not self.ses_servisi.baslat():                 # STT yokken de True (kesinti durumu); False: yakalama yok
                self.ses_servisi = None
                self._stt_yok("ses yakalama açılamadı")
            elif self.ayar.get("ayristirma") is True:
                import ayristirma
                ayristirma.kur(self.motor, self.ses_servisi, self.ayar)
        except Exception as e:
            self.ses_servisi = None
            self.motor.yeniden_kes_fn = None
            self.motor.ses_defteri_fn = None
            self.motor.kurtar_fn = None
            self.motor.ses_sayac_fn = None
            self._stt_yok(repr(e))
        # motor kancalari (K1): son loopback konusma bitisi (panel canliligi), olay gunlugu; yoksa (sahte motor) yedek
        y = Yakalayici(katilimcilar=katilimcilar, okuma_fn=self.motor.okuma_ekle,
                       ses_var_fn=getattr(self.motor, "son_loopback_ses", None),
                       ses_sure_fn=getattr(self.motor, "loopback_konusma_sn", None),      # K1b
                       log_fn=getattr(self.motor, "olay_kaydet", None) or self._olay_log)
        if hasattr(y, "yeniden_bul"):
            self.motor.yeniden_bul_fn = y.yeniden_bul     # atama basarisizsa motor paneli yeniden aratir
        if olcum:
            try:
                y.okuma_kaydi_ac(klasor)                          # olcum/okumalar.jsonl
                self.olay.emit("log", "Ölçüm kaydı açık: olcum/ klasörüne klip ve altyazı okumaları yazılıyor")
            except Exception as e:
                self.olay.emit("log", f"✖ ölçüm kaydı açılamadı: {e!r}")
        basladi = False
        cm = _UIA_THREAD() if _UIA_THREAD else contextlib.nullcontext()
        with cm:
            ekran_okuyucu(True)
            try:
                self.durum.emit("Teams'te altyazı bekleniyor…")
                bekleme_bas, deneme, ipucu_verildi = saat.simdi(), 0, False
                # UIA yuruyusleri (pencere denetimi, altyazi acma/dil) ayri thread'de: okuma dongusu hic bloke olmaz
                koruma = bool(self.ayar.get("pencere_korumasi", True))
                pencere = _PencereIzleyici(self.PENCERE_HIZLI_SN, self.PENCERE_YAVAS_SN, self.PENCERE_YOK_SN,
                                           koruma=koruma)
                ac_isi, dil_isi = _UIAIsi("altyazi-ac"), _UIAIsi("altyazi-dil")
                yavas = _YavasDongu(2 * yakalayici_mod.OKUMA_ARALIK, self.DONGU_YAVAS_SN, self._olay_log)
                onceki_bas, uyku_sn = None, 0.0
                kapandi_bildirildi = tutma_loglandi = False
                while not self._dur:
                    dongu_bas = time.monotonic()
                    periyot = None if onceki_bas is None else dongu_bas - onceki_bas
                    onceki_bas = dongu_bas
                    stt_kesik = False
                    if self.ses_servisi is not None:
                        try:
                            durum = self.ses_servisi.stt_durumu
                            self.motor.stt_durumu_ayarla(durum)
                            stt_kesik = durum.get("durum") == "kesinti"
                        except Exception:
                            pass
                    else:
                        stt_kesik = True
                    # --- altyazisiz mod: ses olayi geliyorsa (STT yokken bosluk olayi da) toplanti basladi sayilir
                    if not basladi and self.motor.ses_olay_sayisi > 0:
                        basladi = True
                        self.olay.emit("log", "ses akıyor, yakalama başladı (altyazı yok: konuşmacı adları "
                                              "'Bilinmeyen' olur)")
                        self.durum.emit("Yakalanıyor (ses) — altyazı yok")
                    if (not basladi and not ipucu_verildi and saat.simdi() - bekleme_bas > 20
                            and not self.ayar.get("altyazi_otomatik", True)):
                        ipucu_verildi = True
                        self.olay.emit("log", "altyazı görünmüyor. Konuşmacı adları için Teams'te bir kez: "
                                              "… → Ayarlar → Erişilebilirlik → 'Toplantılarımda her zaman alt yazıları göster'")
                    # --- toplanti penceresi kapandi mi? (altyazi olmadan bitisi anlamak icin): ayri thread, onbellekli sonuc
                    pencere_bitti = bool(basladi and self.ses_servisi and pencere.adim(y.hazir))
                    if basladi and self.ses_servisi and not pencere_bitti:
                        if pencere.deger is False and not (koruma and y.hazir) and not kapandi_bildirildi:
                            kapandi_bildirildi = True
                            self.toplanti_kapandi.emit()
                        elif pencere.deger:
                            kapandi_bildirildi = False
                    if pencere_bitti:
                        self.olay.emit("log", "Teams toplantı penceresi kapandı, toplantı bitti kabul edildi.")
                        self.olay.emit("sure_dondur", None)
                        break
                    # --- altyazi acma denemesi (ayri thread; sonuc geldiginde islenir)
                    bitti, basarili, hata = ac_isi.sonuc_al()
                    if bitti:
                        if hata is not None:
                            self.olay.emit("log", f"altyazı otomatik açma hatası: {hata!r}")
                        if not basarili and deneme >= 2:
                            self.olay.emit("altyazi_iste", None)
                    if (not basladi and self.ayar.get("altyazi_otomatik", True) and deneme < 2 and not ac_isi.calisiyor
                            and saat.simdi() - bekleme_bas > self.ALTYAZI_DENEME_SN * (deneme + 1)):
                        deneme += 1
                        self.olay.emit("log", f"altyazı görünmüyor, Teams'te açmayı deniyorum ({deneme}/2)…")
                        ac_isi.baslat(lambda: yakalayici_mod.altyazi_ac(lambda m: self.olay.emit("log", m)))
                    oku_bas = time.monotonic()
                    for s in y.oku():                    # okuma olayi okuma_fn ile motora; satirlar yalniz gorunum/yedek
                        self.motor.altyazi_satiri(s)
                    oku_sn = time.monotonic() - oku_bas
                    bitti, _, hata = dil_isi.sonuc_al()
                    if bitti and hata is not None:
                        self.olay.emit("log", f"altyazı dili ayarlanamadı: {hata!r}")
                    if y.hazir and not basladi:
                        basladi = True
                        if self.ayar.get("altyazi_turkce", True):
                            dil_isi.baslat(lambda: yakalayici_mod.altyazi_dili_turkce(lambda m: self.olay.emit("log", m)))
                        self.durum.emit("Yakalanıyor")
                        self.olay.emit("log", "altyazı bulundu, yakalama başladı.")
                    self.motor.kontrol()
                    ek = " — STT yok, transkript eksik" if stt_kesik else ""
                    if basladi and y.kayip_saniye() > 0 and koruma and pencere.deger is True:
                        # altyazi okunamiyor ama toplanti penceresi var (kucultuldu / ekran paylasiliyor): kayit surer;
                        # pencere gercekten kapaninca (deger False) asagidaki sayac kaldigi yerden isler
                        if not tutma_loglandi:
                            tutma_loglandi = True
                            self.olay.emit("log", "altyazı okunamıyor ama Teams toplantısı sürüyor (pencere küçültülmüş "
                                                  "ya da ekran paylaşılıyor olabilir); kayıt devam ediyor.")
                        self.durum.emit(f"Altyazı görünmüyor — toplantı sürüyor, kayıt devam ediyor{ek}")
                    elif basladi and y.kayip_saniye() > 0:
                        kalan = int(self.otobitir - y.kayip_saniye())
                        if kalan <= 0:
                            self.olay.emit("log", "altyazı kayboldu, toplantı bitti kabul edildi.")
                            self.olay.emit("sure_dondur", None)
                            break
                        self.durum.emit(f"Altyazı görünmüyor — {kalan} sn sonra otomatik bitiş{ek}")
                    elif basladi:
                        self.durum.emit(f"Yakalanıyor — {self.motor.parca_no} parça, "
                                        f"açık parça ~{self.motor.mevcut_tok} token{ek}")
                    uyku_sn = y.onerilen_aralik()         # A7: UIA okumasi yavassa 1,2 sn
                    yavas.adim(time.monotonic(), periyot, oku_sn, uyku_sn)
                    time.sleep(uyku_sn)
            finally:
                ekran_okuyucu(False)
            for s in y.bitir():
                self.motor.altyazi_satiri(s)


class TamamlamaIsi(QtCore.QThread):
    """Notu uretir (toplanti bitince kullanici onayi beklenmez). Var olan not.md degisecekse once yedeklenir."""
    olay = QtCore.pyqtSignal(str, object)
    bitti = QtCore.pyqtSignal(str)
    hata = QtCore.pyqtSignal(str)

    def __init__(self, m):
        super().__init__()
        self.m = m

    def run(self):
        self.m._olay = lambda t, v: self.olay.emit(t, v)
        try:
            md = self.m.notu_uret(yedekle=True)       # 'Notu yeniden üret' / sablon degisimi: onceki not.md yedeklenir
            self.m.kapat()
        except Exception as e:
            hata_logla(traceback.format_exc())
            self.olay.emit("log", f"Not üretilemedi: {llm.hata_metni(e)}")
            self.hata.emit(llm.hata_metni(e))
            return
        self.bitti.emit(md)


class ParcaIsi(QtCore.QThread):
    """Tek bir parcayi yeniden ozetler."""
    olay = QtCore.pyqtSignal(str, object)
    bitti = QtCore.pyqtSignal(int)
    hata = QtCore.pyqtSignal(str)

    def __init__(self, m, no):
        super().__init__()
        self.m, self.no = m, no

    def run(self):
        self.m._olay = lambda t, v: self.olay.emit(t, v)
        try:
            self.m.parca_yeniden(self.no)
        except Exception as e:
            hata_logla(traceback.format_exc())
            self.olay.emit("log", f"✖ Parça {self.no} özetlenemedi: {llm.hata_metni(e)}")
            self.hata.emit(llm.hata_metni(e))
            return
        self.bitti.emit(self.no)


class SoruIsi(QtCore.QThread):
    """Toplantiya soru: LLM cagrisi arayuzu dondurmesin."""
    bitti = QtCore.pyqtSignal(str)

    def __init__(self, m, soru):
        super().__init__()
        self.m, self.soru = m, soru

    def run(self):
        try:
            self.bitti.emit(self.m.soru_sor(self.soru))
        except Exception as e:
            self.bitti.emit(f"Cevap alınamadı: {llm.hata_metni(e)}")


class YenidenOzetlemeIsi(QtCore.QThread):
    """Gecmis -> 'Yeniden ozetle': kayitta altyazi tasmasi varsa once transkript temizlenir (motor.
    transkript_temizle); var olan not.md yedeklenir, TUM parcalar yeniden duzeltilip ozetlenir (duzeltme yalniz
    'raw'i olan satirlarda; terim kapisindan gecer) ve yeni not dogrudan uretilir."""
    olay = QtCore.pyqtSignal(str, object)
    durum = QtCore.pyqtSignal(str)
    bitti = QtCore.pyqtSignal(str)
    hata = QtCore.pyqtSignal(str)

    def __init__(self, klasor, terimler, duzelt=True, ben=None, sablon="otomatik"):
        """sablon: ayardaki deger; toplantinin kayitli sablonu (meta.json) varsa o kullanilir (Motor.yukle)."""
        super().__init__()
        self.klasor, self.terimler = klasor, terimler
        self.duzelt, self.ben, self.sablon = duzelt, ben, sablon
        self.motor = None

    def run(self):
        try:
            if motor_mod.tasma_var_mi(self.klasor):
                # altyazi tasmasiyla bozulmus kayit (ayni satirlar yuzlerce kez): once transkript temizlenir,
                # parcalar temiz satirlardan yeniden kurulur (eski hali .yedek-* olarak klasorde kalir)
                self.durum.emit("Taşmış transkript temizleniyor…")
                t = motor_mod.transkript_temizle(self.klasor)
                if t:
                    self.olay.emit("log", f"taşma temizlendi: {t['once']} → {t['sonra']} satır, "
                                          f"{t['parca_once']} → {t['parca_sonra']} parça (yedekler kayıt klasöründe)")
            self.motor = Motor.yukle(self.klasor, self.terimler, olay=lambda t, v: self.olay.emit(t, v),
                                     duzelt=self.duzelt, ben=self.ben, sablon=self.sablon)
            yedek = self.motor.not_yedekle()
            if yedek:
                self.olay.emit("log", f"önceki not yedeklendi: {os.path.basename(yedek)}")
            self.durum.emit("Parçalar yeniden özetleniyor…")
            n = self.motor.yeniden_ozetle()
            self.olay.emit("log", f"{n} parça yeniden özetlendi.")
            self.motor.bitir()                       # terim ogrenmesi + meta; belirsizler arayuzde motor.belirsizler()
            self.durum.emit("Not üretiliyor…")
            md = self.motor.notu_uret()
            self.motor.kapat()
        except Exception as e:
            self.olay.emit("log", f"Yeniden özetleme başarısız: {llm.hata_metni(e)}")
            self.hata.emit(llm.hata_metni(e))
            return
        self.bitti.emit(md)


class LlmTaniIsi(QtCore.QThread):
    """Acilista ve Ayarlar -> Kaydet sonrasi: LLM sunucusu (model listesi, baglam penceresi) arka planda
    sorulur; test=True ise kisa bir sohbet denemesi de yapilir. bitti(satirlar, basarili)."""
    bitti = QtCore.pyqtSignal(list, bool)

    def __init__(self, test=False):
        super().__init__()
        self.test = test

    def run(self):
        try:
            satirlar = llm.sunucuyu_tani(zorla=True)
            satirlar.append(llm.ayar_ozeti())
            basarili = not (llm.SUNUCU or {}).get("hata")
            if self.test:
                sonuc, tamam = llm.kisa_test()
                satirlar.append(sonuc)
                basarili = basarili and tamam
        except Exception as e:                # tani uygulamayi hicbir zaman dusurmez
            satirlar, basarili = [f"LLM sunucusu denetlenemedi: {llm.hata_metni(e)}"], False
        self.bitti.emit(satirlar, basarili)


# ---------------------------------------------------------------- arka plan yardimcilari (COM / UIA / ag)

class ArkaIs(QtCore.QThread):
    """Arayuzu dondurmamasi gereken tek seferlik blokaj: fn(*args) arka planda calisir. Sonuc bitti(object), istisna
    hata(str) (+ hata.log). Outlook COM islevleri (outlook.com_icinde) kendi thread'lerinde CoInitialize yapar;
    uia=True ise bu thread'de uiautomation baslaticisi kurulur (Teams pencere basliklari icin)."""
    bitti = QtCore.pyqtSignal(object)
    hata = QtCore.pyqtSignal(str)

    def __init__(self, fn, *args, uia=False, ad="arka-is"):
        super().__init__()
        self.fn, self.args, self.uia = fn, args, uia
        self.setObjectName(ad)
        self.calisan_thread = None          # test: islevin calistigi thread (ana thread olmamali)

    def run(self):
        self.calisan_thread = threading.current_thread()
        cm = _UIA_THREAD() if (self.uia and _UIA_THREAD) else contextlib.nullcontext()
        try:
            with cm:
                sonuc = self.fn(*self.args)
        except Exception as e:
            hata_logla(traceback.format_exc())
            self.hata.emit(f"{type(e).__name__}: {e}")
            return
        self.bitti.emit(sonuc)


def takvim_sorgula():
    """Teams'te o an katilinan toplantilarin adlari (UIA, Ayril dugmeli pencereler) + Outlook takvimi (COM) ->
    {"teams_adi" (on plandaki), "teams_adlari", "secilen", "adaylar", "skor"}. ArkaIs(takvim_sorgula, uia=True) ile
    calistirilir; UIA/COM hatasi bos sonuc verir (asla firlatmaz). Ana pencere/sohbet basligi ad sayilmaz (eskiden
    'Sohbet | Kisi' basligindaki kisi adi toplanti adi sanilabiliyordu)."""
    teams_adlari = []
    try:
        teams_adlari = list(yakalayici_mod.toplanti_pencere_adlari())
    except Exception:
        pass
    teams_adi = teams_adlari[0] if teams_adlari else ""
    try:
        secilen, adaylar, skor = outlook.toplanti_esle(teams_adi)
    except Exception:
        secilen, adaylar, skor = None, [], 0.0
    return {"teams_adi": teams_adi, "teams_adlari": teams_adlari, "secilen": secilen, "adaylar": adaylar,
            "skor": skor}


ESLESME_ESIGI = 0.55                       # outlook.toplanti_esle ile ayni


def toplanti_secenekleri(sonuc, simdi=None):
    """takvim_sorgula sonucu -> (secenekler, varsayilan, emin). Qt'siz, saf.
    secenekler: takvimde eslesmeyen Teams toplantilari ({"baslik", "katilimcilar": [], "teams": True}) + takvim
    adaylari (sirali). Teams'te acik olanlar "acik": True tasir (liste etiketi). varsayilan: on plandaki Teams
    toplantisinin karsiligi; Teams'te toplanti yoksa su an suren (en son baslayan) takvim kaydi, o da yoksa en yakin
    kayit; secenek yoksa -1. emin: tek makul secenek (Baslat'ta sorulmaz): Teams'te tek toplanti acik ve takvimdeki
    karsiligi belirsiz degil, ya da Teams adi yokken su an suren tek takvim kaydi."""
    simdi = simdi or dt.datetime.now()
    adaylar = [dict(a) for a in (sonuc.get("adaylar") or [])]
    secilen = sonuc.get("secilen")
    sec_i = next((k for k, a in enumerate(sonuc.get("adaylar") or []) if a is secilen), -1)
    adlar = list(sonuc.get("teams_adlari") or ([sonuc["teams_adi"]] if sonuc.get("teams_adi") else []))
    teams_disi, hedefler, belirsiz = [], [], False
    for j, ad in enumerate(adlar):
        if j == 0 and sec_i >= 0:
            hedefler.append(adaylar[sec_i])
            continue
        skorlu = sorted(((outlook._benzerlik(ad, a["baslik"]), k) for k, a in enumerate(adaylar)), reverse=True)
        if skorlu and skorlu[0][0] >= ESLESME_ESIGI:
            hedefler.append(adaylar[skorlu[0][1]])
            if j == 0:
                belirsiz = True              # toplanti_esle emin olamadi (iki benzer takvim kaydi): sor
        else:
            e = {"baslik": ad, "katilimcilar": [], "teams": True}
            teams_disi.append(e)
            hedefler.append(e)
    for h in hedefler:
        h["acik"] = True
    secenekler = teams_disi + adaylar
    if not secenekler:
        return [], -1, False
    if hedefler:
        varsayilan = next(k for k, a in enumerate(secenekler) if a is hedefler[0])
        return secenekler, varsayilan, len(adlar) == 1 and not belirsiz
    suren = [k for k, a in enumerate(adaylar) if a["baslangic"] <= simdi <= a["bitis"]]
    if suren:
        varsayilan = max(suren, key=lambda k: adaylar[k]["baslangic"])
        return secenekler, varsayilan, len(suren) == 1
    varsayilan = min(range(len(adaylar)), key=lambda k: min(abs((adaylar[k]["baslangic"] - simdi).total_seconds()),
                                                           abs((adaylar[k]["bitis"] - simdi).total_seconds())))
    return secenekler, varsayilan, len(adaylar) == 1


def stt_saglik_testi(adres, model, anahtar, verify):
    """Ayarlar -> 'STT servisini test et' (ag istegi; arayuz thread'inde calistirilmaz). -> (ulasilabilir, neden)."""
    import ses as ses_mod
    ist = ses_mod.SttIstemci(adres, model=model, api_key=anahtar, verify=verify)
    tamam = bool(ist.saglik())
    return tamam, getattr(ist, "saglik_hatasi", None)


# ---------------------------------------------------------------- onceki oturumun STT kesinti kuyrugu

def kesinti_bekleyenleri(kok=None):
    """Onceki oturumdan diskte kalan STT kesinti kuyrugu (<toplanti>/olcum/kesinti/*.json) -> [(klasor, klip_sayisi)]."""
    kok = kok or motor_mod.KOK
    try:
        adlar = sorted(os.listdir(kok))
    except OSError:
        return []
    sonuc = []
    for ad in adlar:
        klasor = os.path.join(kok, ad)
        try:
            n = sum(1 for f in os.listdir(os.path.join(klasor, "olcum", "kesinti")) if f.endswith(".json"))
        except OSError:
            continue
        if n and os.path.exists(os.path.join(klasor, "meta.json")):
            sonuc.append((klasor, n))
    return sonuc


class Duraklatildi(RuntimeError):
    """KesintiDevamIsi duraklatilirken STT cagrisi yerine firlatilir: klip diskte kalir (stt.kesinti_hatasi_mi True)."""


class KesintiDevamIsi(QtCore.QThread):
    """Acilista: onceki oturumdan kalan STT kesinti kuyruklarini (klasorler: [(klasor, klip_sayisi)]) STT ayaktaysa
    cozer. Her klasor Motor.yukle ile acilir, SesServisi yalniz diskteki kuyrugu bosaltir (yakalama baslatilmaz),
    cozulen satirlar motora gider; sonunda motor.bitir (acik parca diske + ozet). Not yeniden uretilmez: Gecmis -> Yeniden
    ozetle. durdur(): kalan klipler diskte kalir (sonraki acilista devam). Hata uygulamayi dusurmez."""
    olay = QtCore.pyqtSignal(str, object)
    bitti = QtCore.pyqtSignal(int, int)               # (cozulen klip, kuyrukta kalan klip)

    KESINTI_BEKLE_SN = 60                             # STT bu kadar suredir yine kesikse vazgec (klipler diskte kalir)

    def __init__(self, klasorler, terimler, ayar=None, duzelt=True, servis_fabrikasi=None):
        super().__init__()
        self.klasorler, self.terimler = list(klasorler), terimler
        self.ayar, self.duzelt = ayar or {}, duzelt
        self.servis_fabrikasi = servis_fabrikasi          # test: fn(motor, klasor) -> SesServisi benzeri
        self._dur = False
        self._servis = None

    def durdur(self):
        self._dur = True
        sv = self._servis
        if sv is not None:
            try:
                sv.duraklat()                             # bekci dongusu bir sonraki turda cikar
            except Exception:
                pass

    def _log(self, m):
        self.olay.emit("log", m)

    def run(self):
        cozulen = kalan = 0
        try:
            for klasor, n in self.klasorler:
                if self._dur:
                    kalan += n
                    continue
                try:
                    c, k = self._bir(klasor, n)
                except Exception as e:
                    hata_logla(traceback.format_exc())
                    self._log(f"✖ kesinti kuyruğu çözülemedi ({os.path.basename(klasor)}): {type(e).__name__}: {e}")
                    c, k = 0, n
                cozulen += c
                kalan += k
        finally:
            self.bitti.emit(cozulen, kalan)

    def _servis_kur(self, m, klasor):
        if self.servis_fabrikasi:
            return self.servis_fabrikasi(m, klasor)
        import ses as ses_mod
        a = self.ayar
        return ses_mod.SesServisi(
            a.get("stt_url", ""), ipucu_fn=lambda akis=None: m.terimler.prompt(m.seri, list(m.katilimcilar)),
            mod="otomatik", olay=lambda t, v: self.olay.emit(t, v) if t == "log" else None, olay_fn=m.ses_olayi,
            model=a.get("stt_model", "whisper"), api_key=a.get("stt_key", ""), proxy=a.get("stt_proxy", True),
            verify=ayar_mod.tls_dogrulama(a), esikler=a.get("esikler"), stt_ipucu=bool(a.get("stt_ipucu", True)),
            stt_repetition_penalty=a.get("stt_repetition_penalty"), kesinti_klasor=klasor)

    def _bir(self, klasor, n):
        ad = os.path.basename(klasor)
        m = Motor.yukle(klasor, self.terimler, olay=lambda t, v: self.olay.emit(t, v), duzelt=self.duzelt,
                        ben=outlook.ben_adi(self.ayar), sablon=self.ayar.get("not_sablonu", "otomatik"))
        try:
            servis = self._servis_kur(m, klasor)
            self._servis = servis
            if not servis.stt.saglik():
                self._log(f"! önceki oturumdan {n} ses klibi çözülmeyi bekliyor ({ad}); STT şu an ulaşılamıyor, "
                          "sonraki açılışta yeniden denenecek")
                return 0, n
            self._log(f"önceki oturumdan {n} ses klibi çözülüyor ({ad})…")
            kalan = servis.kesinti_bosalt(
                duraklatildi=lambda: self._dur, kesinti_bekle_sn=self.KESINTI_BEKLE_SN, duraklat_hatasi=Duraklatildi,
                kesinti_asildi=lambda: (self._log("! STT kuyruk çözülürken yine kesildi; kalan klipler sonraki açılışa "
                                                  "bırakıldı"), self.durdur()))
            m.bitir()                                     # acik parca diske + ozet; durum 'bitti' (not yeniden uretilebilir)
            cozulen = max(0, n - kalan)
            if cozulen:
                self._log(f"✔ {ad}: {cozulen} klip çözüldü" + (f", {kalan} klip hâlâ bekliyor" if kalan else "")
                          + "; notu yenilemek için Geçmiş → Yeniden özetle")
            elif kalan:
                self._log(f"! {ad}: {kalan} klip çözülemedi, diskte duruyor")
            return cozulen, kalan
        finally:
            self._servis = None
            try:
                m.kapat()
            except Exception:
                pass
