"""Klip ici kesim noktasi secimi (saf mantik; yalniz stdlib, Python 3.9).

Konusmaci bir klibin kapsadigi konusma turlarinin sinirlarini altyazi zamanindan TAHMIN eder (hata: okuma periyodu +
gecikme sapmasi, ~ +-0.6 sn). Gercek kesim tahmine yakin SESSIZ bir blok kosusunun ortasina oturtulur: girdi klip
olayindaki enerji zarfi (100 ms blok RMS'leri; zarf[i] <-> klip basi + i * blok_sn). Ses katmani verilen anlari yalniz
dogrular ve keser (ses.AkisYakalayici.kes_cok); e2e duzenegi de ayni fonksiyonu kullanir.

Secim tek tek degil BIRLIKTE yapilir (dinamik programlama): hedefler ayni yone kaymissa (gecikme hatasi) en yakin
kosuyu ilk hedef kapip ikincisini bos birakmaz; kesimler sirali ve parcalar en_kisa'dan uzun kalir.

Aday puani uc seyi tartar: hedefe uzaklik, kosunun UZUNLUGU ve DERINLIGI. Tur arasi bosluk hem uzun (0.2-0.6 sn) hem
derindir (blok RMS'i esigin cok altinda); soz ici "dalma" tek blokluktur ve esigin hemen altinda kalir. Yalniz uzaklik
ve uzunluga bakilirsa hedefin dibindeki sig dalma, 0.3-0.5 sn otedeki gercek bosluga tercih edilir ve sinir kelimesi
yanlis parcaya duser (olcum: klip ici devirde kesin satira karisan soz 6.6 -> 1.9 sn, DERIN_ODUL 0 -> 1). Tek kesimli
eski yol (ses.AkisYakalayici.kes) zaten "pencere icindeki EN SESSIZ blok" kuralini kullanir; derinlik odulu ayni
sezgiyi cok kesimli secime tasir.

tur_plani: klibin kapsadigi tur dizisinden (ham altyazi araliklari) hedefleri cikarir, kesim_noktalari ile zarfa
oturtur ve parcalarin sahiplerini verir (Konusmaci._tur_plani yalniz araliklari toplayip bunu cagirir).
"""

KONTRAST = 0.4          # sessiz blok: rms <= KONTRAST x klibin medyan blok RMS'i (ses.KES_KONTRAST ile ayni olcu)
UZUN_ODUL = 2.0         # uzun sessiz kosu odulu: puan = uzaklik (sn) - UZUN_ODUL x min(kosu suresi, ODUL_TAVAN_SN)
ODUL_TAVAN_SN = 0.5     # bundan uzun kosu daha fazla odul almaz (tur arasi bosluk 0.2-0.6 sn, soz ici dalma tek blok)
DERIN_ODUL = 1.0        # derin sessizlik odulu: - DERIN_ODUL x (1 - kosunun en dusuk blok RMS'i / sessizlik esigi);
                        # 0 = kapali. 0.5-1.5 arasi olcumde ayni sonucu verdi (duz bolge), 1.0 ortasi
BLOK_SN = 0.1
_EPS = 1e-9


def _medyan(xs):
    xs = sorted(float(x) for x in xs)
    n = len(xs)
    if not n:
        return 0.0
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def sessiz_kosular(rms, kontrast=KONTRAST, blok_sn=BLOK_SN):
    """[(t0, t1)] (sn, klip basina gore): RMS'i kontrast x medyan(rms)'i asmayan ardisik blok kosulari."""
    n = len(rms)
    if not n:
        return []
    esik = float(kontrast) * _medyan(rms)
    out, i = [], 0
    while i < n:
        if float(rms[i]) <= esik:
            j = i
            while j + 1 < n and float(rms[j + 1]) <= esik:
                j += 1
            out.append((i * blok_sn, (j + 1) * blok_sn))
            i = j + 1
        else:
            i += 1
    return out


def _uzaklik(h, t0, t1):
    return 0.0 if t0 <= h <= t1 else min(abs(h - t0), abs(h - t1))


def kesim_noktalari(rms, hedefler, en_kisa=0.6, pencere=1.0, kontrast=KONTRAST, blok_sn=BLOK_SN, uzun_odul=UZUN_ODUL):
    """Her hedef (tahmini tur siniri; sn, klip basina gore, artan sirada) icin kesim ani ya da None.

    Donus: len(hedefler) uzunlukta liste; oge float (sn, klip basina gore, 3 hane) ya da None (o sinir kesilemez).
    Kurallar:
      - aday = sessiz kosu (sessiz_kosular); kesim = kosunun ortasi; hedefe uzaklik (hedef kosunun icindeyse 0) <= pencere
      - puan = uzaklik - uzun_odul x min(kosu suresi, ODUL_TAVAN_SN)
               - DERIN_ODUL x (1 - kosunun en dusuk blok RMS'i / sessizlik esigi); atlanan hedefin bedeli = pencere
        (esik = kontrast x medyan(rms); esit uzunlukta iki kosudan derin olan, en cok DERIN_ODUL x derinlik farki
        kadar sn daha uzakta olsa da secilir)
      - hedef j'nin kesimi komsu hedeflerin (j-1, j+1) arasinda kalir
      - kesimler artan sirada; ilk kesim >= en_kisa, son kesim <= T - en_kisa, ardisik kesimler arasi >= en_kisa
        (T = len(rms) x blok_sn): her parca en_kisa'dan uzun
      - toplam puani en dusuk atama (esitlikte daha cok kesim, sonra atama sirasi: sonuc belirlenimci)
    rms bossa ya da hedef yoksa hepsi None."""
    hedefler = [float(h) for h in hedefler]
    m = len(hedefler)
    out = [None] * m
    n = len(rms)
    if not n or not m:
        return out
    T = n * blok_sn
    kosu = sessiz_kosular(rms, kontrast, blok_sn)
    if not kosu:
        return out
    kes = [(t0 + t1) / 2.0 for t0, t1 in kosu]
    odul = [float(uzun_odul) * min(t1 - t0, ODUL_TAVAN_SN) for t0, t1 in kosu]
    esik = float(kontrast) * _medyan(rms)
    if DERIN_ODUL and esik > 0.0:
        for i, (t0, t1) in enumerate(kosu):
            dip = min(float(x) for x in rms[int(round(t0 / blok_sn)):int(round(t1 / blok_sn))])
            odul[i] += float(DERIN_ODUL) * (1.0 - dip / esik)
    q = len(kosu)
    # durum: son kullanilan kosu (-1: henuz yok) -> (toplam puan, atlanan sayisi, atama)
    en_iyi = {-1: (0.0, 0, ())}
    for j, h in enumerate(hedefler):
        alt = hedefler[j - 1] if j > 0 else None          # kesim komsu hedefleri asmaz: asarsa ortadaki
        ust = hedefler[j + 1] if j + 1 < m else None      # parca baska turun sesini alir, yanlis adlanir
        yeni = {}
        for son, (puan, atla, atama) in en_iyi.items():
            adaylar = [(son, (round(puan + float(pencere), 9), atla + 1, atama + (-1,)))]
            onceki = kes[son] if son >= 0 else 0.0
            for i in range(son + 1, q):
                if kes[i] < onceki + en_kisa - _EPS:
                    continue
                if kes[i] > T - en_kisa + _EPS:
                    break
                if (alt is not None and kes[i] <= alt + _EPS) or (ust is not None and kes[i] >= ust - _EPS):
                    continue
                d = _uzaklik(h, kosu[i][0], kosu[i][1])
                if d > pencere + _EPS:
                    continue
                adaylar.append((i, (round(puan + d - odul[i], 9), atla, atama + (i,))))
            for anahtar, aday in adaylar:
                if anahtar not in yeni or aday < yeni[anahtar]:
                    yeni[anahtar] = aday
        en_iyi = yeni
    _, _, atama = min(en_iyi.values())
    return [round(kes[i], 3) if i >= 0 else None for i in atama]


def tur_plani(ham, bas, bit, rms, R, mad, devir_pay, kenar_sn=0.6, dilim_maks=6, en_kisa=0.6, pencere=1.0,
              hepsi=False, baskin=0.6, ikinci=0.25, kontrast=KONTRAST, blok_sn=BLOK_SN, uzun_odul=UZUN_ODUL):
    """Klibin kapsadigi TUR DIZISInden cok kesimli plan; kurulamazsa None (cagiran eski yoluna doner).

    ham: [(a, b, ad)] ham altyazi araliklari (epoch; satirin [ilk - L, son - L] araligi), klibin
         [bas - R/2, bit + R/2] penceresine dusenler; sirasiz olabilir. bas, bit: klip (epoch). rms: klip zarfi
         (rms[i] <-> bas + i * blok_sn). R: altyazi okuma periyodu (sn), mad: gecikme sapmasi (sn), devir_pay: sn.
    Adimlar:
      1. baslangica gore sirala; ayni kisinin ardisik araliklari tek dilim
      2. kenar kirintisi: birden cok dilim varken ilk / son dilimin KLIP ICI suresi < kenar_sn ise atilir (komsu
         klibin turundan tasan bant); sonra ayni kisinin komsu dilimleri yine birlesir. Kirinti komsu turla
         R/2 + devir_pay + mad'den fazla ust uste biniyorsa (komsu turun icinde beliren kisa satir: ayni anda
         konusma) None
      3. dilim sayisi < 2 ya da > dilim_maks: None
      4. her ardisik (d1, d2) cifti: e1 = d1 sonu, s2 = max(d2 basi, klip basi); e1 - s2 > R/2 + devir_pay + mad ise
         None (ust uste binme ya da KAPSANAN tur: zamanla ayrilamaz). hedef = (min(e1, s2 + tol) + 3 s2) / 4,
         tol = R + devir_pay + mad (Konusmaci._iki_aday ile ayni agirlik); klibe kirpilir, oncekinden >= 0.05 sn sonra
      5. kesim_noktalari(rms, hedefler, en_kisa, pencere); hepsi=True iken gerceklesmeyen sinir varsa None
      6. dilimler gerceklesen kesimlerle parcalara gruplanir; dilimin tahmini suresi = hedef sinirlari arasi
    Donus: {"kesimler": [epoch] (yalniz gerceklesenler, artan; bos olabilir), "hedefler": [epoch],
            "artik": [kesim - hedef (sn)], "adlar": [dilim sirasinda farkli kisiler],
            "parcalar": [{"bas", "bit" (epoch), "turlar": [(ad, tahmini_sn)], "sahip": ad | None}]}
      parca sayisi = len(kesimler) + 1 (parcalar klibi bosluksuz kaplar); turlar kisi basina toplanmis, ilk gorulme
      sirasinda; sahip: parcadaki tek kisi ya da tahmini payi >= baskin olup digerlerinin her biri < ikinci olan
      kisi, yoksa None (cok adli parca)."""
    bas, bit = float(bas), float(bit)
    T = bit - bas
    if T <= 0.0 or not rms:
        return None
    birles = []
    for a, b, ad in sorted((float(a) - bas, float(b) - bas, ad) for a, b, ad in ham):
        if birles and birles[-1][2] == ad:
            birles[-1][1] = max(birles[-1][1], b)
        else:
            birles.append([a, b, ad])

    def ic(d):
        return min(d[1], T) - max(d[0], 0.0)

    ortus = R / 2.0 + devir_pay + mad              # adim 4'teki ust uste binme esigi
    while len(birles) > 1 and ic(birles[0]) < kenar_sn:
        if birles[0][1] - max(birles[1][0], 0.0) > ortus:
            return None                             # kirinti komsu turun icine uzaniyor: ayni anda konusma
        birles.pop(0)
    while len(birles) > 1 and ic(birles[-1]) < kenar_sn:
        if birles[-2][1] - max(birles[-1][0], 0.0) > ortus:
            return None                             # klip ortasinda, onceki turun icinde beliren satir (ayni anda)
        birles.pop()
    dilim = []
    for d in birles:
        if dilim and dilim[-1][2] == d[2]:
            dilim[-1][1] = max(dilim[-1][1], d[1])
        else:
            dilim.append(d)
    if len(dilim) < 2 or len(dilim) > dilim_maks:
        return None
    tol = R + devir_pay + mad
    hedef = []
    for d1, d2 in zip(dilim, dilim[1:]):
        e1, s2 = d1[1], max(d2[0], 0.0)
        if e1 - s2 > R / 2.0 + devir_pay + mad:
            return None
        an = min(max((min(e1, s2 + tol) + 3.0 * s2) / 4.0, 0.0), T)
        if hedef and an < hedef[-1] + 0.05:
            an = hedef[-1] + 0.05
        hedef.append(an)
    kes = kesim_noktalari(rms, hedef, en_kisa=en_kisa, pencere=pencere, kontrast=kontrast, blok_sn=blok_sn,
                          uzun_odul=uzun_odul)
    if hepsi and any(x is None for x in kes):
        return None
    sinir = [0.0] + hedef + [T]
    parcalar, grup, t0 = [], [], 0.0
    for i, d in enumerate(dilim):
        sn = max(0.05, sinir[i + 1] - sinir[i])
        for g in grup:
            if g[0] == d[2]:
                g[1] += sn
                break
        else:
            grup.append([d[2], sn])
        son = i == len(dilim) - 1
        if son or kes[i] is not None:
            t1 = T if son else kes[i]
            top = sum(s for _, s in grup)
            ad1, s1 = grup[0]
            for ad, s in grup[1:]:
                if s > s1:
                    ad1, s1 = ad, s
            tek = len(grup) == 1 or (s1 / top >= baskin and all(s / top < ikinci for ad, s in grup if ad != ad1))
            parcalar.append({"bas": round(bas + t0, 3), "bit": round(bas + t1, 3),
                             "turlar": [(ad, round(s, 3)) for ad, s in grup], "sahip": ad1 if tek else None})
            grup, t0 = [], t1
    adlar = []
    for d in dilim:
        if d[2] not in adlar:
            adlar.append(d[2])
    return {"kesimler": [round(bas + x, 3) for x in kes if x is not None],
            "hedefler": [round(bas + h, 3) for h in hedef],
            "artik": [round(x - h, 3) for x, h in zip(kes, hedef) if x is not None],
            "adlar": adlar, "parcalar": parcalar}
