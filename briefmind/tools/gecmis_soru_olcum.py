"""
gecmis_soru_olcum.py — "tum toplantilara sor" erisim olcumu: soru -> dogru toplanti (ve varsa an) isabet@k.

Gercek veri:  python tools/gecmis_soru_olcum.py --kok toplantilar --set sorular.json
              set: [{"soru": "...", "klasor": "<toplanti klasoru adi ya da yolu>", "ts": "00:12:30" (istege bagli)}]
Sentetik:     python tools/gecmis_soru_olcum.py --sentetik     (testle ayni uretici: sentetik_kulliyat)
Cikti YALNIZ sayilardir (soru/transkript metni yazdirilmaz). Embedding config.json'daki embed_url varsa kullanilir
(yalniz adaylar bellekte gomulur); yoksa BM25. Diske (gecici sentetik klasor disinda) yazmaz.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if KOK not in sys.path:
    sys.path.insert(0, KOK)

KLAMP = (1, 3, 5, 10)

# (klasor, tarih, baslik, "transkript" | "not", [(olgu cumlesi, soru), x3]) — soru olgunun es anlamli yeniden ifadesi.
# Her toplantinin 3. sorusu "ayrilmis" (held-out) kumededir; ayarlama yalniz ilk ikisinde yapilir.
_TOPLANTILAR = [
    ("2026-01-12_butce", "2026-01-12", "Bütçe toplantısı", "transkript", [
        ("Pazarlama bütçesini yüzde on beş azaltmaya karar verdik.", "Pazarlama bütçesi ne kadar kısıldı?"),
        ("Muhasebe yazılımı olarak Mikro seçildi, Logo bırakılıyor.", "Muhasebe için hangi yazılım seçildi?"),
        ("Seyahat harcamalarında onay limiti beş bin liraya indi.", "Seyahat onay limiti nedir?")]),
    ("2026-02-03_guvenlik", "2026-02-03", "Bilgi güvenliği", "transkript", [
        ("VPN sertifikaları kasım ayında yenilenecek.", "VPN sertifikaları ne zaman yenilenecek?"),
        ("Penetrasyon testini Siberor firması yapacak.", "Penetrasyon testini hangi firma yapacak?"),
        ("Parola politikası on iki karakter zorunlu olacak.", "Parola uzunluğu zorunluluğu kaç karakter?")]),
    ("2026-02-20_ik", "2026-02-20", "İşe alım", "not", [
        ("Yazılım mühendisi ilanı için üç aday mülakata çağrıldı.", "Mühendis ilanı için kaç aday mülakata çağrıldı?"),
        ("Uzaktan çalışma haftada iki gün olacak.", "Uzaktan çalışma kaç gün olacak?"),
        ("Yıllık izin devri en fazla beş gün.", "İzin devri en fazla kaç gün?")]),
    ("2026-03-09_lojistik", "2026-03-09", "Lojistik planı", "transkript", [
        ("Ankara deposu için yeni forklift kiralanacak.", "Ankara deposunda ne kiralanacak?"),
        ("Kargo firması Aras ile sözleşme yenilendi.", "Kargo sözleşmesi hangi firmayla yenilendi?"),
        ("Teslimat süresi kırk sekiz saatten yirmi dört saate düşürülecek.", "Teslimat süresi kaç saate düşürülecek?")]),
    ("2026-04-14_mobil", "2026-04-14", "Mobil ürün", "transkript", [
        ("Mobil uygulamada karanlık mod sürüm iki noktası beşte gelecek.", "Karanlık mod hangi sürümde geliyor?"),
        ("Bildirim servisi Firebase'den OneSignal'a taşınacak.", "Bildirim servisi nereye taşınacak?"),
        ("Giriş ekranında parmak izi desteği eklenecek.", "Giriş ekranına hangi destek eklenecek?")]),
    ("2026-05-05_musteri", "2026-05-05", "Müşteri deneyimi", "transkript", [
        ("İade talepleri için çağrı merkezi vardiyası artırılacak.", "İade talepleri için ne artırılacak?"),
        ("Memnuniyet anketi puanı dörtte üç virgül sekiz çıktı.", "Memnuniyet anketi puanı kaç çıktı?"),
        ("Kampanya kodları sadece yeni üyelere geçerli olacak.", "Kampanya kodları kimlere geçerli?")]),
    ("2026-06-16_hukuk", "2026-06-16", "KVKK ve hukuk", "not", [
        ("Aydınlatma metninin yeni sürümü hukuk onayından geçti.", "Aydınlatma metni kimin onayından geçti?"),
        ("Veri saklama süresi altı ay olarak belirlendi.", "Veri saklama süresi ne kadar belirlendi?"),
        ("Tedarikçi sözleşmelerine gizlilik eki konulacak.", "Tedarikçi sözleşmelerine ne eklenecek?")]),
    ("2026-07-07_altyapi", "2026-07-07", "Altyapı", "transkript", [
        ("Veritabanı yedekleri her gece üçte alınacak.", "Veritabanı yedekleri saat kaçta alınacak?"),
        ("Test ortamı Kubernetes kümesine taşınacak.", "Test ortamı nereye taşınacak?"),
        ("Disk doluluk uyarısı yüzde seksen eşiğinde tetiklenecek.", "Disk doluluk uyarısı hangi eşikte tetikleniyor?")]),
    ("2026-08-25_etkinlik", "2026-08-25", "Yıl sonu etkinliği", "not", [
        ("Yıl sonu yemeği İzmir'de yirmi aralıkta yapılacak.", "Yıl sonu yemeği nerede yapılacak?"),
        ("Katılımcı sayısı yüz elli kişi olarak planlandı.", "Etkinliğe kaç katılımcı gelecek?"),
        ("Konuşmacı olarak Zeynep Hanım davet edildi.", "Etkinlikte konuşmacı kim?")]),
    ("2026-09-30_egitim", "2026-09-30", "Eğitim planı", "transkript", [
        ("Python eğitimi kasım ayında on iki kişiye verilecek.", "Python eğitimi kaç kişiye verilecek?"),
        ("Eğitim sertifikası Coursera üzerinden alınacak.", "Eğitim sertifikası hangi platformdan alınacak?"),
        ("Eğitim bütçesi kişi başına otuz bin lira.", "Kişi başı eğitim bütçesi ne kadar?")]),
]
_DOLGU = ["Günaydın herkese, başlayalım.", "Geçen toplantının notlarına bakalım.", "Bu konuda fikri olan var mı?",
          "Peki, sıradaki maddeye geçelim.", "Not alıyorum, devam edelim.", "Teşekkürler, bir sonraki görüşmede konuşuruz."]
_OLGU_YERI = (4, 7, 10)         # transkriptte olgu satirlarinin sirasi (12 satir)


def _ts(i):
    return "00:%02d:00" % (i * 2)


def sentetik_kulliyat(kok):
    """kok altinda 10 sentetik toplanti kurar (7 transkriptli, 3 yalniz not.md) -> 30 soru:
    [{'soru','klasor' (tam yol),'ts','grup': 'ayar' | 'ayrilmis'}] (20 ayar, 10 ayrilmis)."""
    sorular = []
    for ad, tarih, baslik, tur, olgular in _TOPLANTILAR:
        k = os.path.join(kok, ad)
        os.makedirs(k, exist_ok=True)
        with open(os.path.join(k, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"tarih": tarih, "baslik": baslik}, f, ensure_ascii=False)
        if tur == "transkript":
            satirlar = []
            for i in range(12):
                if i in _OLGU_YERI:
                    metin = olgular[_OLGU_YERI.index(i)][0]
                else:
                    metin = _DOLGU[i % len(_DOLGU)]
                satirlar.append({"ts": _ts(i), "speaker": "Ayşe" if i % 2 else "Can", "text": metin, "spk_guven": 0.9})
            with open(os.path.join(k, "altyazi.jsonl"), "w", encoding="utf-8") as f:
                for s in satirlar:
                    f.write(json.dumps(s, ensure_ascii=False) + "\n")
            zamanlar = [_ts(i) for i in _OLGU_YERI]
        else:
            zamanlar = [_ts(i) for i in _OLGU_YERI]
            govde = [f"# {baslik}", "", "## Özet", "Toplantıda kısa bir değerlendirme yapıldı.", "", "## Kararlar"]
            govde += [f"- {o[0]} ⏱{z}" for o, z in zip(olgular, zamanlar)]
            with open(os.path.join(k, "not.md"), "w", encoding="utf-8") as f:
                f.write("\n".join(govde) + "\n")
        for j, ((_, soru), z) in enumerate(zip(olgular, zamanlar)):
            sorular.append({"soru": soru, "klasor": k, "ts": z, "grup": "ayrilmis" if j == 2 else "ayar"})
    return sorular


def _sn(ts):
    try:
        h, m, s = (int(x) for x in str(ts).split(":"))
        return h * 3600 + m * 60 + s
    except (TypeError, ValueError):
        return None


def _dogru_mu(belge, soru):
    hedef = os.path.basename(str(soru["klasor"]).rstrip("/\\"))
    if os.path.basename(belge["klasor"]) != hedef:
        return False
    ts = _sn(soru.get("ts"))
    if ts is None:
        return True
    bas, son = _sn(belge.get("bas")), _sn(belge.get("son"))
    return bas is not None and son is not None and bas <= ts <= son


def olc(kok, sorular, aday=60):
    """-> {'soru','belge','isabet@1/3/5/10','yontem': {ad: sayi}} (yalniz sayilar). Her soruda 'grup' varsa grup basina da."""
    import not_araclari
    import rag
    belgeler = not_araclari.gecmis_belgeleri(kok)
    sayac = {}

    def say(anahtar, sira):
        s = sayac.setdefault(anahtar, {"soru": 0, **{f"isabet@{k}": 0 for k in KLAMP}})
        s["soru"] += 1
        for k in KLAMP:
            s[f"isabet@{k}"] += int(sira is not None and sira < k)

    yontemler = {}
    for q in sorular:
        sira, yontem = rag.cok_sirala(q["soru"], belgeler, aday=aday)
        yontemler[yontem] = yontemler.get(yontem, 0) + 1
        ilk = next((r for r, i in enumerate(sira) if _dogru_mu(belgeler[i], q)), None)
        say("tum", ilk)
        if q.get("grup"):
            say(q["grup"], ilk)
    return {"belge": len(belgeler), "yontem": yontemler, **sayac}


def _yaz(sonuc):
    print(f"belge: {sonuc['belge']}  yontem: {sonuc['yontem']}")
    for ad, s in sonuc.items():
        if isinstance(s, dict) and "soru" in s:
            oran = "  ".join(f"@{k}={s[f'isabet@{k}']}/{s['soru']} ({s[f'isabet@{k}'] / s['soru']:.2f})" for k in KLAMP)
            print(f"{ad}: {oran}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--kok", help="toplantilar klasoru (gercek veri)")
    ap.add_argument("--set", dest="set_yol", help="soru seti JSON: [{soru, klasor, ts?}]")
    ap.add_argument("--sentetik", action="store_true", help="sentetik kulliyat (gecici klasorde)")
    ap.add_argument("--aday", type=int, default=60)
    a = ap.parse_args(argv)
    if a.sentetik:
        gecici = tempfile.mkdtemp(prefix="gecmis_sentetik_")
        try:
            _yaz(olc(gecici, sentetik_kulliyat(gecici), a.aday))
        finally:
            shutil.rmtree(gecici, ignore_errors=True)
        return 0
    if not (a.kok and a.set_yol):
        ap.error("--kok ve --set birlikte gerekli (ya da --sentetik)")
    with open(a.set_yol, encoding="utf-8-sig") as f:
        sorular = json.load(f)
    _yaz(olc(a.kok, sorular, a.aday))
    return 0


if __name__ == "__main__":
    sys.exit(main())
