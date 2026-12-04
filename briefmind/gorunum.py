"""
gorunum.py — arayuzun gorunumu: QSS temasi, not HTML'i (md_to_html), ikonlar, kart.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

NOT_CSS = ("body{font-family:'Segoe UI','Noto Sans',sans-serif;font-size:13px;color:#0F2340} "
           "h1{font-size:20px;color:#002850;margin-bottom:4px} "
           "h2{font-size:14px;color:#103A72;margin-top:20px;margin-bottom:4px} "
           "a{color:#0067B1;text-decoration:none} "
           "p,li{line-height:150%} th{background:#EEF3F9;color:#103A72;text-align:left;border-bottom:1px solid #C9D6E6} "
           "td{border-bottom:1px solid #E3EAF3}")


def md_to_html(md):
    """Notun sinirli Markdown'ini (basliklar, maddeler, tablolar, paragraflar) stilli HTML'e cevirir.
    '⏱10:12:03' kaynak isaretleri tiklanabilir baglanti olur (transkriptte o ani acar)."""
    import html as _h
    import re as _re

    def kac(x):
        return _re.sub(r"⏱(\d{1,2}:\d{2}:\d{2})", r'<a href="ts:\1">⏱\1</a>', _h.escape(x))
    cikti, tablo, liste = [], [], False
    def liste_kapat():
        nonlocal liste
        if liste:
            cikti.append("</ul>")
            liste = False
    def tablo_kapat():
        nonlocal tablo
        if tablo:
            cikti.append("<table cellspacing='0' cellpadding='6' width='100%'>" + "".join(tablo) + "</table>")
            tablo = []
    for ham in md.splitlines():
        s_ = ham.strip()
        if s_.startswith("|"):
            liste_kapat()
            hucreler = [c.strip() for c in s_.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in hucreler):
                continue
            etiket = "th" if not tablo else "td"
            tablo.append("<tr>" + "".join(f"<{etiket}>{kac(c)}</{etiket}>" for c in hucreler) + "</tr>")
            continue
        tablo_kapat()
        if s_.startswith("# "):
            liste_kapat(); cikti.append(f"<h1>{kac(s_[2:])}</h1>")
        elif s_.startswith("## "):
            liste_kapat(); cikti.append(f"<h2>{kac(s_[3:])}</h2>")
        elif s_.startswith(("- ", "* ")):
            if not liste:
                cikti.append("<ul>"); liste = True
            cikti.append(f"<li>{kac(s_[2:])}</li>")
        elif s_:
            liste_kapat(); cikti.append(f"<p>{kac(s_)}</p>")
    liste_kapat(); tablo_kapat()
    return "<html><head><style>" + NOT_CSS + "</style></head><body>" + "".join(cikti) + "</body></html>"


RENKLER = ["#0067B1", "#C2410C", "#7C3AED", "#0F766E", "#BE185D", "#4D7C0F", "#0E7490", "#A16207"]

# Yapi Kredi kurumsal paleti (logodan olculdu): lacivert #002850 / #103A72, Teknoloji mavisi #0067B1, gri #B0B0B0.
# Metin #0F2340 beyazda 15:1; ikincil #4A5B73 beyazda 6.9:1; #0067B1 uzerinde beyaz 5.6:1 (AA).
QSS = """
* { font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 13px; color: #0F2340; }
QMainWindow, QWidget#icerik { background: #F3F6FA; }
QFrame#kenar { background: #002850; }
QFrame#logo_alani { background: white; border-bottom: 1px solid #C9D6E6; }
QLabel#marka { color: white; font-size: 18px; font-weight: 700; padding: 18px 18px 2px 18px; }
QLabel#marka_alt { color: #A9C4E4; font-size: 11px; padding: 0 18px 16px 18px; }
QListWidget#nav { background: transparent; border: none; outline: 0; padding: 0 10px; }
QListWidget#nav::item { color: #C9D8EA; padding: 10px 10px; margin: 2px 0; border-radius: 6px; min-height: 20px; }
QListWidget#nav::item:selected { color: white; background: #0067B1; font-weight: 600; }
QListWidget#nav::item:hover:!selected { background: #0B3A6B; color: white; }
QLabel#durum_nokta { font-size: 18px; }
QLabel#durum_yazi { color: #C9D8EA; font-size: 12px; }
QFrame#baslik_bar { background: white; border-bottom: 1px solid #DCE4EE; }
QLineEdit#toplanti_adi { font-size: 16px; font-weight: 700; border: none; border-bottom: 2px solid transparent; background: transparent; padding: 2px 0; }
QLineEdit#toplanti_adi:focus { border-bottom: 2px solid #0067B1; }
QLabel#alt_bilgi { color: #4A5B73; font-size: 12px; }
QLabel#sayac { color: #002850; font-size: 15px; font-weight: 700; }
QPushButton { background: white; border: 1px solid #C9D6E6; border-radius: 6px; padding: 7px 14px; min-height: 18px; color: #103A72; }
QPushButton:hover { background: #EEF3F9; border-color: #9DB6D3; }
QPushButton:pressed { background: #DCE7F4; }
QPushButton:focus { border: 2px solid #0067B1; }
QPushButton:disabled { color: #8A97A8; background: #EDF1F6; border-color: #EDF1F6; }
QToolButton { background: white; border: 1px solid #C9D6E6; border-radius: 6px; padding: 7px 14px; min-height: 18px; color: #103A72; }
QToolButton:hover { background: #EEF3F9; border-color: #9DB6D3; }
QToolButton:pressed { background: #DCE7F4; }
QToolButton:focus { border: 2px solid #0067B1; }
QToolButton:disabled { color: #8A97A8; background: #EDF1F6; border-color: #EDF1F6; }
QToolButton::menu-indicator { image: none; width: 0px; }
QPushButton#birincil { background: #0067B1; color: white; border: none; font-weight: 700; padding: 9px 22px; font-size: 14px; }
QPushButton#birincil:hover { background: #00548F; }
QPushButton#birincil:pressed { background: #00447C; }
QPushButton#birincil:focus { border: 2px solid #002850; }
QPushButton#birincil:disabled { background: #B9CDE3; color: white; }
QPushButton#vurgu { background: #C2410C; color: white; border: none; font-weight: 700; padding: 9px 22px; font-size: 14px; }
QPushButton#vurgu:hover { background: #9A3412; }
QPushButton#vurgu:disabled { background: #F2C4AE; color: white; }
QPushButton#tehlike { background: #C62828; color: white; border: none; font-weight: 700; padding: 9px 22px; font-size: 14px; }
QPushButton#tehlike:hover { background: #A11F1F; }
QPushButton#tehlike:focus { border: 2px solid #002850; }
QFrame#kart { background: white; border: 1px solid #DCE4EE; border-radius: 8px; }
QLabel#kart_baslik { color: #4A5B73; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
QLabel#kart_deger { font-size: 22px; font-weight: 700; color: #002850; }
QTextBrowser, QPlainTextEdit, QTableWidget, QListWidget#liste, QTextEdit { background: white; border: 1px solid #DCE4EE; border-radius: 8px; selection-background-color: #CFE0F3; selection-color: #0F2340; }
QTextBrowser:focus, QPlainTextEdit:focus, QTableWidget:focus, QListWidget#liste:focus { border: 1px solid #0067B1; }
QListWidget#liste::item:selected { background: #E3EEF9; color: #002850; }
QHeaderView::section { background: #EEF3F9; border: none; border-bottom: 1px solid #C9D6E6; padding: 7px; font-weight: 700; color: #103A72; }
QTableWidget { gridline-color: #E3EAF3; selection-background-color: #CFE0F3; selection-color: #0F2340; alternate-background-color: #F7F9FC; }
QLabel#bilgi { background: #EAF2FB; color: #103A72; border: 1px solid #C5D9EF; border-radius: 6px; padding: 8px 10px; }
QLineEdit, QSpinBox, QComboBox { background: white; border: 1px solid #C9D6E6; border-radius: 6px; padding: 6px 8px; min-height: 18px; selection-background-color: #CFE0F3; selection-color: #0F2340; }
QLineEdit:hover, QSpinBox:hover, QComboBox:hover { border-color: #9DB6D3; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 2px solid #0067B1; }
QComboBox::drop-down { border: none; width: 26px; }
QSpinBox::up-button, QSpinBox::down-button { border: none; width: 20px; background: transparent; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: #EEF3F9; }
QComboBox::down-arrow, QSpinBox::down-arrow { image: url(@VERI@/ok_asagi.png); width: 11px; height: 8px; }
QSpinBox::up-arrow { image: url(@VERI@/ok_yukari.png); width: 11px; height: 8px; }
QComboBox::down-arrow:disabled, QSpinBox::down-arrow:disabled { image: url(@VERI@/ok_asagi_pasif.png); }
QSpinBox::up-arrow:disabled { image: url(@VERI@/ok_yukari_pasif.png); }
QStatusBar QLabel { padding-left: 10px; color: #4A5B73; }
QComboBox QAbstractItemView { background: white; border: 1px solid #C9D6E6; selection-background-color: #E3EEF9; selection-color: #002850; outline: 0; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QProgressBar { border: none; background: #DCE7F4; border-radius: 3px; height: 6px; }
QProgressBar::chunk { background: #0067B1; border-radius: 3px; }
QFrame#serit { background: white; border: 1px solid #DCE4EE; border-radius: 6px; }
QLabel#canli_sayac { color: #0067B1; font-weight: 700; }
QLabel#uyari { background: #FFF4EC; color: #9A3412; border: 1px solid #F5C3A3; border-radius: 6px; padding: 6px 10px; }
QStatusBar { background: white; border-top: 1px solid #DCE4EE; color: #4A5B73; }
QToolTip { background: #002850; color: white; border: none; padding: 5px 8px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #C9D6E6; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #9DB6D3; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #C9D6E6; border-radius: 4px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: #9DB6D3; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

KURUM_LOGO = "ykt_logo.png"


def veri_dosyasi(ad):
    """veri/<ad> yolunu bulur: kaynak klasor, donmus exe'de PyInstaller _MEIPASS/veri ve exe yanindaki veri/; yoksa None."""
    import os
    import sys
    for kok in (os.path.dirname(os.path.abspath(__file__)), getattr(sys, "_MEIPASS", None),
                os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else None):
        if kok and os.path.isfile(os.path.join(kok, "veri", ad)):
            return os.path.join(kok, "veri", ad)
    return None


_ok = veri_dosyasi("ok_asagi.png")
if _ok:                                         # QSS url() ileri egik cizgi ister
    import os as _os
    QSS = QSS.replace("@VERI@", _os.path.dirname(_ok).replace("\\", "/"))
else:                                           # oklar yoksa Qt'nin varsayilan oku kalsin
    QSS = "\n".join(s for s in QSS.splitlines() if "@VERI@" not in s)


def kurum_logosu(genislik, oran=1.0):
    """Yapi Kredi Teknoloji logosu (veri/ykt_logo.png) genislik pikselde, keskin (HiDPI) QPixmap; yoksa None."""
    yol = veri_dosyasi(KURUM_LOGO)
    if yol:
        pm = QtGui.QPixmap(yol)
        if not pm.isNull():
            pm = pm.scaledToWidth(int(genislik * oran), QtCore.Qt.SmoothTransformation)
            pm.setDevicePixelRatio(oran)
            return pm
    return None


IKONLAR = {
    "canli":    '<circle cx="12" cy="12" r="4" fill="{c}"/><circle cx="12" cy="12" r="9" fill="none" stroke="{c}" stroke-width="2"/>',
    "not":      '<rect x="5" y="3" width="14" height="18" rx="2" fill="none" stroke="{c}" stroke-width="2"/><path d="M8 8h8M8 12h8M8 16h5" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "gecmis":   '<circle cx="12" cy="12" r="9" fill="none" stroke="{c}" stroke-width="2"/><path d="M12 7v5l3 2" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "ayarlar":  '<circle cx="12" cy="12" r="3" fill="none" stroke="{c}" stroke-width="2"/>' + "".join(
                f'<rect x="11" y="2" width="2" height="4" rx="1" fill="{{c}}" transform="rotate({a} 12 12)"/>' for a in range(0, 360, 45)),
}


def svg_ikon(ad, renk_normal="#C9D8EA", renk_secili="#FFFFFF"):
    """Kucuk duz SVG ikon; secili durumda beyaz. QtSvg yoksa bos ikon doner (metin yeter)."""
    try:
        from PyQt5 import QtSvg
    except Exception:
        return QtGui.QIcon()
    ikon = QtGui.QIcon()
    for renk, mod in ((renk_normal, QtGui.QIcon.Normal), (renk_secili, QtGui.QIcon.Selected)):
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{IKONLAR[ad].format(c=renk)}</svg>'
        r = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode()))
        pm = QtGui.QPixmap(32, 32)
        pm.fill(QtCore.Qt.transparent)
        pt = QtGui.QPainter(pm)
        r.render(pt)
        pt.end()
        ikon.addPixmap(pm, mod)
    return ikon


def kart(baslik, deger="—"):
    k = QtWidgets.QFrame(objectName="kart")
    v = QtWidgets.QVBoxLayout(k)
    v.setContentsMargins(14, 10, 14, 10)
    b = QtWidgets.QLabel(baslik.upper(), objectName="kart_baslik")
    d = QtWidgets.QLabel(deger, objectName="kart_deger")
    v.addWidget(b)
    v.addWidget(d)
    k.deger = d
    return k
