"""
panel_grafik.py — 7 · SİNYAL VE SİSTEM YANIT GRAFİKLERİ

   ┌───────────────────────┬───────────────────────┐
   │ Konum: referans/gerçek │ Konum hatası           │
   ├───────────────────────┼───────────────────────┤
   │ Hız: referans/gerçek   │ Hız hatası             │
   └───────────────────────┴───────────────────────┘

CANLI mod
  - Zaman ekseni kayar: sağ kenar = şimdi (0 s), sol kenar = seçilen aralık (ör. −30 s).
  - Dikey eksen yalnız ekranda görünen veriye göre ölçeklenir:
      büyüyen veri  → eksen hemen genişler (veri ekrandan taşmaz)
      küçülen veri  → eksen yavaşça daralır (titreme olmaz)
      en küçük açıklık vardır (ör. konum ≥ 2 mm) → gürültü büyütülüp abartılmaz
      hata grafikleri 0 etrafında simetriktir; kesikli sarı çizgi = 8A'daki hata sınırı
  - Başlıkta anlık değerler yazar.
DURAKLAT (veya grafiğe fareyle dokununca otomatik)
  - Görüntü donar; son 10 dakikanın tamamı çizilir.
  - Sürükle = kaydır, tekerlek = yakınlaştır, sağ tık = eksen menüsü.
  - "Sığdır" görünen aralığı veriye oturtur; "▶ Canlı" ile kayan görünüme dönülür.
"""
import math

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from .ortak import Panel

ARALIKLAR = [("Son 10 s", 10), ("Son 30 s", 30), ("Son 1 dk", 60), ("Son 5 dk", 300), ("Son 10 dk", 600)]

ARKA, EKSEN, YAZI = "#10151c", "#3b4757", "#94a3b8"
MAVI, TURUNCU, YESIL, KIRMIZI, SARI = "#60a5fa", "#fb923c", "#4ade80", "#f87171", "#fbbf24"

pg.setConfigOptions(antialias=True, background=ARKA, foreground=YAZI)


def guzel(x):
    """x'e eşit ya da büyük 'yuvarlak' sayı: 1, 2, 2.5, 5 × 10ⁿ (eksen aralığı okunaklı olsun)."""
    us = 10 ** math.floor(math.log10(max(x, 1e-9)))
    for k in (1, 2, 2.5, 5, 10):
        if k * us >= x - 1e-12:
            return k * us
    return 10 * us


class EksenTakip:
    """Bir grafiğin dikey eksenini SABİT ve yuvarlak aralıkta tutar (eksen kenarları kaymasın).
    Aralık yalnız şu durumlarda değişir:
      - veri aralığın dışına taşarsa (hemen, bir üst yuvarlak aralığa)
      - veri 3 saniye boyunca aralığın %30'undan küçük kalırsa (daralır)
    Hata grafikleri 0 etrafında simetriktir."""

    def __init__(self, en_az, simetrik=False):
        self.en_az, self.simetrik = en_az, simetrik
        self.alt = self.ust = None
        self._kucuk = 0                                   # aralığın gereğinden büyük kaldığı kare sayısı

    def hedef(self, *diziler):
        dolu = [d[np.isfinite(d)] for d in diziler if len(d)]
        dolu = [d for d in dolu if len(d)]
        if not dolu:
            return 0.0, 0.0
        return float(min(d.min() for d in dolu)), float(max(d.max() for d in dolu))

    def aralik(self, lo, hi):
        """Veriyi pay bırakarak kapsayan yuvarlak aralık."""
        if self.simetrik:
            m = guzel(max(abs(lo), abs(hi), self.en_az / 2) * 1.2)
            return -m, m
        acik = guzel(max(hi - lo, self.en_az) * 1.25)
        adim = acik / 5                                   # 5 ızgara aralığı
        alt = math.floor(((lo + hi) / 2 - acik / 2) / adim) * adim
        while alt + acik < hi:                            # yuvarlama yüzünden üst taşmasın
            alt += adim
        return alt, alt + acik

    def adim(self, lo, hi, zorla=False):
        if zorla or self.alt is None or lo < self.alt or hi > self.ust:
            self.alt, self.ust = self.aralik(lo, hi)
            self._kucuk = 0
            return self.alt, self.ust
        if max(hi - lo, self.en_az) < 0.3 * (self.ust - self.alt):
            self._kucuk += 1
            if self._kucuk > 60:                          # 3 s (20 Hz) boyunca küçük: daralt
                self.alt, self.ust = self.aralik(lo, hi)
                self._kucuk = 0
        else:
            self._kucuk = 0
        return self.alt, self.ust

    def sifirla(self):
        self.alt = self.ust = None


class GrafikPaneli(Panel):
    def __init__(self, pencere):
        super().__init__(7, "SİNYAL VE SİSTEM YANITI")
        self.p = pencere
        self._kod_ile = False                            # eksenleri program mı değiştiriyor?

        cubuk = QtWidgets.QHBoxLayout()
        self.aralik = QtWidgets.QComboBox()
        self.aralik.addItems([a for a, _ in ARALIKLAR])
        self.aralik.setCurrentIndex(1)
        self.aralik.currentIndexChanged.connect(self._aralik_degisti)
        self.duraklat = QtWidgets.QPushButton("⏸ Duraklat")
        self.duraklat.setCheckable(True)
        self.duraklat.toggled.connect(self._duraklat)
        sigdir = QtWidgets.QPushButton("Sığdır")
        sigdir.setToolTip("Görünen zaman aralığındaki veriye eksenleri oturt")
        sigdir.clicked.connect(self._sigdir)
        self.durum = QtWidgets.QLabel()
        bilgi = QtWidgets.QLabel("ⓘ")
        bilgi.setToolTip("Canlı: eksenler otomatik kayar ve ölçeklenir.\n"
                         "Grafiğe fareyle dokunmak görüntüyü dondurur (Duraklat).\n"
                         "Duraklatınca: sürükle = kaydır, tekerlek = yakınlaştır, sağ tık = eksen menüsü.")
        bilgi.setStyleSheet("color:#64748b;")
        for w in (QtWidgets.QLabel("Aralık"), self.aralik, self.duraklat, sigdir, bilgi):
            cubuk.addWidget(w)
        cubuk.addStretch(1)
        cubuk.addWidget(self.durum)
        self.govde.addLayout(cubuk)

        g = pg.GraphicsLayoutWidget()
        g.setMinimumHeight(230)
        g.setMinimumWidth(420)
        g.ci.setSpacing(6)
        self.konum = g.addPlot(row=0, col=0)
        self.konum_hata = g.addPlot(row=0, col=1)
        self.hiz = g.addPlot(row=1, col=0)
        self.hiz_hata = g.addPlot(row=1, col=1)
        self.grafikler = (self.konum, self.konum_hata, self.hiz, self.hiz_hata)
        alt_sira = (self.hiz, self.hiz_hata)
        for gr, birim in zip(self.grafikler, ("mm", "mm", "mm/s", "mm/s")):
            gr.showGrid(x=True, y=True, alpha=0.15)
            gr.setLabel("left", birim)
            for ad in ("left", "bottom"):
                ax = gr.getAxis(ad)
                ax.setPen(pg.mkPen(EKSEN))
                ax.setTextPen(pg.mkPen(YAZI))
                ax.setStyle(tickLength=-5)
                ax.enableAutoSIPrefix(False)               # "mm (x0.001)" gibi kendiliğinden birim değişmesin
            gr.getAxis("left").setWidth(58)                # sabit genişlik: sayı uzunluğu değişse de kaymaz
            alt = gr.getAxis("bottom")
            if gr in alt_sira:                             # zaman ekseni yalnız alt sırada (üst sıra aynı zamanı paylaşır)
                gr.setLabel("bottom", "zaman (s)  —  0 = şimdi")
                alt.setHeight(38)
            else:
                alt.setStyle(showValues=False)
                alt.setHeight(6)
            gr.titleLabel.setMaximumHeight(20)
            gr.titleLabel.setMinimumHeight(20)
            gr.setXLink(self.konum)
            gr.setMenuEnabled(True)
            gr.hideButtons()
            gr.setClipToView(True)
            gr.setDownsampling(auto=True, mode="peak")
            gr.getViewBox().sigRangeChangedManually.connect(self._fare_ile)

        kalem = lambda r, w=2, s=Qt.SolidLine: pg.mkPen(r, width=w, style=s)
        self.c_ref = self.konum.plot(pen=kalem(MAVI, 2, Qt.DashLine))
        self.c_konum = self.konum.plot(pen=kalem(TURUNCU))
        self.c_konum_hata = self.konum_hata.plot(pen=kalem(KIRMIZI, 1.5), fillLevel=0, brush=(248, 113, 113, 45))
        self.c_ref_hiz = self.hiz.plot(pen=kalem(MAVI, 2, Qt.DashLine))
        self.c_hiz = self.hiz.plot(pen=kalem(YESIL))
        self.c_hiz_hata = self.hiz_hata.plot(pen=kalem(KIRMIZI, 1.5), fillLevel=0, brush=(248, 113, 113, 45))
        self.egriler = (self.c_ref, self.c_konum, self.c_konum_hata, self.c_ref_hiz, self.c_hiz, self.c_hiz_hata)

        # hata grafiklerinde 0 çizgisi ve 8A'daki sınır çizgileri
        self.sinir_cizgileri = {}
        for gr, ad in ((self.konum_hata, "konum_hatasi"), (self.hiz_hata, "hiz_hatasi")):
            gr.addLine(y=0, pen=pg.mkPen("#475569", width=1))
            cizgiler = [gr.addLine(y=0, pen=pg.mkPen(SARI, width=1, style=Qt.DashLine)) for _ in range(2)]
            self.sinir_cizgileri[ad] = cizgiler

        self.takip = {self.konum: EksenTakip(2.0), self.konum_hata: EksenTakip(0.2, True),
                      self.hiz: EksenTakip(5.0), self.hiz_hata: EksenTakip(1.0, True)}
        self.govde.addWidget(g, 1)
        self._basliklar()
        self._duraklat(False)

        z = QtCore.QTimer(self)
        z.timeout.connect(self.guncelle)
        z.start(50)                                      # 20 Hz ekran yenileme

    # ------------------------------------------------------------ kullanıcı işlemleri
    def _fare_ile(self, *_):
        """Canlıyken grafiğe fareyle dokunulursa görüntü donar ki incelenebilsin."""
        if not self._kod_ile and not self.duraklat.isChecked():
            self._kullanici_gorunumu = True
            self.duraklat.setChecked(True)

    def _duraklat(self, durdu):
        self.duraklat.setText("▶ Canlı" if durdu else "⏸ Duraklat")
        self.duraklat.setStyleSheet("background:#b45309;color:white;font-weight:600;" if durdu else "")
        self.durum.setText("<span style='color:#fbbf24'>● DURAKLATILDI — son 10 dk incelenebilir</span>" if durdu else
                           "<span style='color:#4ade80'>● CANLI</span>")
        if durdu:
            self._ciz(600, eksen=False)                  # tüm geçmiş çizilir, görünüm yerinde kalır
            if not getattr(self, "_kullanici_gorunumu", False):
                self._sigdir()
        else:
            for t in self.takip.values():
                t.sifirla()
        self._kullanici_gorunumu = False

    def _aralik_degisti(self):
        for t in self.takip.values():
            t.sifirla()
        if self.duraklat.isChecked():
            self._sigdir()

    def _sigdir(self):
        """Görünen zaman aralığını seçili aralığa getirir ve dikey eksenleri veriye oturtur."""
        sure = ARALIKLAR[self.aralik.currentIndex()][1]
        v = self._son_veri
        if v is None or len(v) < 2:
            return
        m = v[:, 0] >= v[-1, 0] - sure
        self._eksenleri_kur(v[m], sure, yumusak=False)

    # ------------------------------------------------------------ çizim
    def guncelle(self):
        if self.duraklat.isChecked():                    # donmuş: kullanıcı inceliyor
            return
        self._ciz(ARALIKLAR[self.aralik.currentIndex()][1])

    _son_veri = None

    def _ciz(self, sure, eksen=True):
        v = self.p.veri.grafik.veri()
        if len(v) < 2:
            return
        v = v[v[:, 0] >= v[-1, 0] - sure]
        self._son_veri = v
        t = v[:, 0] - v[-1, 0]                           # son an = 0, geçmiş negatif saniye
        for egri, sutun in zip(self.egriler, range(1, 7)):
            egri.setData(t, v[:, sutun])
        self._basliklar(v[-1])
        if eksen:
            self._eksenleri_kur(v, sure, yumusak=True)

    def _eksenleri_kur(self, v, sure, yumusak):
        s = self.p.ayarlar["sinirlar"]
        for ad, (a, b) in self.sinir_cizgileri.items():
            a.setValue(s[ad])
            b.setValue(-s[ad])
        sutunlar = {self.konum: (1, 2), self.konum_hata: (3,), self.hiz: (4, 5), self.hiz_hata: (6,)}
        self._kod_ile = True
        try:
            for gr, cols in sutunlar.items():
                tk = self.takip[gr]
                lo, hi = tk.adim(*tk.hedef(*[v[:, c] for c in cols]), zorla=not yumusak)
                if gr.getViewBox().viewRange()[1] != [lo, hi]:
                    gr.setYRange(lo, hi, padding=0)
            self.konum.setXRange(-sure, 0, padding=0)
        finally:
            self._kod_ile = False

    def _basliklar(self, son=None):
        def b(ad, *parcalar):
            return f"<span style='color:#e2e8f0;font-weight:600'>{ad}</span>&nbsp;&nbsp;" + "&nbsp;&nbsp;".join(parcalar)

        def d(renk, yazi, deger, birim, ond=2):
            sayi = "—" if deger is None else f"{deger:+.{ond}f}"
            return f"<span style='color:{renk}'>{yazi} {sayi}</span> <span style='color:#64748b'>{birim}</span>"

        x = (lambda i: None) if son is None else (lambda i: float(son[i]))
        self.konum.setTitle(b("Konum", d(MAVI, "ref", x(1), "mm"), d(TURUNCU, "gerçek", x(2), "mm")), size="9pt")
        self.konum_hata.setTitle(b("Konum hatası", d(KIRMIZI, "", x(3), "mm", 3)), size="9pt")
        self.hiz.setTitle(b("Hız", d(MAVI, "ref", x(4), "mm/s", 1), d(YESIL, "gerçek", x(5), "mm/s", 1)), size="9pt")
        self.hiz_hata.setTitle(b("Hız hatası", d(KIRMIZI, "", x(6), "mm/s", 2)), size="9pt")

    def temizle(self):
        self.p.veri.grafik.temizle()
        for c in self.egriler:
            c.setData([], [])
        for t in self.takip.values():
            t.sifirla()
