"""ortak.py — Sekmelerin ortak kullandığı küçük arayüz parçaları."""
import numpy as np
from PySide6 import QtWidgets
from PySide6.QtCore import Qt

YESIL, SARI, KIRMIZI, MAVI, GRI = "#22c55e", "#f59e0b", "#ef4444", "#3b82f6", "#64748b"


def sayi_kutusu(alt, ust, deger, ondalik=1, adim=1.0, birim=""):
    k = QtWidgets.QDoubleSpinBox()
    k.setRange(alt, ust)
    k.setDecimals(ondalik)
    k.setSingleStep(adim)
    k.setValue(deger)
    if birim:
        k.setSuffix(" " + birim)
    return k


def kutu(baslik, icerik):
    """Başlıklı çerçeve (QGroupBox)."""
    g = QtWidgets.QGroupBox(baslik)
    g.setLayout(icerik)
    return g


def buton(yazi, renk=None, yukseklik=36):
    b = QtWidgets.QPushButton(yazi)
    b.setMinimumHeight(yukseklik)
    if renk:
        b.setStyleSheet(f"QPushButton{{background:{renk};color:white;font-weight:600;border-radius:6px;}}"
                        f"QPushButton:disabled{{background:#334155;color:#94a3b8;}}")
    return b


class Panel(QtWidgets.QFrame):
    """Numaralı panel çerçevesi:  '3 · KALİBRASYON' başlığı + içerik."""
    def __init__(self, numara, baslik):
        super().__init__()
        self.setObjectName("panel")
        self.setStyleSheet("#panel{background:#1c222b;border:1px solid #2f3a48;border-radius:6px;}")
        d = QtWidgets.QVBoxLayout(self)
        d.setContentsMargins(8, 6, 8, 8)
        d.setSpacing(6)
        b = QtWidgets.QLabel(baslik)
        b.setStyleSheet("font-size:12px;font-weight:700;letter-spacing:1px;color:#cbd5e1;")
        d.addWidget(b)
        self.govde = d


def durum_rengi(durum):
    return {"NORMAL": YESIL, "UYARI": SARI, "KRİTİK": KIRMIZI, "AŞILDI": KIRMIZI}.get(durum, GRI)


class Isik(QtWidgets.QLabel):
    """Açık / kapalı durum ışığı."""
    def __init__(self, yazi, renk=YESIL):
        super().__init__(yazi)
        self.renk = renk
        self.setAlignment(Qt.AlignCenter)
        self.yak(False)

    def yak(self, acik):
        arka = self.renk if acik else "#273040"
        yazi = "#0b0d10" if acik else "#7c8796"
        self.setStyleSheet(f"background:{arka};color:{yazi};border-radius:4px;padding:3px 8px;font-weight:600;")


class HalkaTampon:
    """Grafikler için son N veriyi tutan tampon."""
    def __init__(self, n, sutun):
        self.a = np.zeros((n, sutun))
        self.n, self.i, self.dolu = n, 0, False

    def ekle(self, satir):
        self.a[self.i] = satir
        self.i = (self.i + 1) % self.n
        self.dolu = self.dolu or self.i == 0

    def veri(self):
        return np.vstack((self.a[self.i:], self.a[:self.i])) if self.dolu else self.a[:self.i]

    def temizle(self):
        self.i, self.dolu = 0, False
