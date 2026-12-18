"""
panel_sinyal.py — 5 · SİNYAL TÜRÜ VE PARAMETRELER

  Sinyal türü   : sinyaller.TURLER listesinden (yeni tür eklemek için o listeye ve karttaki
                  sinyal_uretec.c'ye eklemek yeterli)
  Etki alanı    : Konum (sıfır noktası etrafında)  /  Hız (taban hız + sinyal, tek yönde ilerleme)
  Sıfır noktasından başla + Yön: kızak önce manuel sıfır noktasına gider, sinyal oradan başlar
                  ve yalnız seçilen yönde (İleri + / Geri −) en fazla genlik kadar gider
  Sinyali Uygula: parametreleri güvenlik sınırlarına göre kontrol eder, ön izlemeyi çizer
  Başlat        : uygulanan (kontrol edilmiş) sinyali karta gönderir
  Durdur / Sıfırla
"""
import re

import pyqtgraph as pg
from PySide6 import QtWidgets

from . import sinyal_kontrol as sk
from .ortak import KIRMIZI, SARI, YESIL, MAVI, Panel, buton, sayi_kutusu
from .sinyaller import CHIRP, TURLER

VARSAYILAN = dict(tur=1, alan=0, genlik=10.0, frekans=0.5, tekrar=3, taban=15.0, duty=50.0, f2=3.0)


class SinyalPaneli(Panel):
    def __init__(self, pencere):
        super().__init__(5, "SİNYAL TÜRÜ VE PARAMETRELER")
        self.p = pencere
        self.hazir = None                      # kontrol edilmiş parametreler
        yatay = QtWidgets.QHBoxLayout()
        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(8)

        self.tur = QtWidgets.QComboBox()
        self.tur.addItems([t[0] for t in TURLER])
        self.tur.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.tur.setMinimumContentsLength(12)
        self.alan = QtWidgets.QComboBox()
        self.alan.addItems(["Konum", "Hız"])
        self.genlik = sayi_kutusu(0, 500, 10, 2, 1)
        self.frekans = sayi_kutusu(0.01, 20, 0.5, 2, 0.1, "Hz")
        self.tekrar = sayi_kutusu(0, 1000, 3, 0, 1)
        self.tekrar.setToolTip("0 = Durdur'a basılana kadar")
        self.taban = sayi_kutusu(-500, 500, 15, 1, 1, "mm/s")
        self.duty = sayi_kutusu(1, 99, 50, 0, 5, "%")
        self.f2 = sayi_kutusu(0.01, 20, 3, 2, 0.5, "Hz")

        etiketler = ["Sinyal türü", "Etki alanı", "Genlik", "Frekans", "Tekrar", "Taban hız", "Duty", "Bitiş frek."]
        kutular = [self.tur, self.alan, self.genlik, self.frekans, self.tekrar, self.taban, self.duty, self.f2]
        self.etiket = {}
        for i, (e, k) in enumerate(zip(etiketler, kutular)):
            et = QtWidgets.QLabel(e)
            et.setStyleSheet("color:#94a3b8;font-size:11px;")
            g.addWidget(et, (i // 4) * 2, i % 4)          # 2 satır × 4 alan
            g.addWidget(k, (i // 4) * 2 + 1, i % 4)
            self.etiket[e] = (et, k)
        self.sifirdan = QtWidgets.QCheckBox("Sıfır noktasından başla")
        self.sifirdan.setToolTip("Kızak önce kalibrasyondaki sıfır noktasına gider; sinyal oradan başlar\n"
                                 "ve yalnız seçilen yönde hareket eder (konum: 0 … ±genlik).")
        self.yon = QtWidgets.QComboBox()
        self.yon.addItems(["İleri (+)", "Geri (−)"])
        sat = QtWidgets.QHBoxLayout()
        sat.addWidget(self.sifirdan)
        sat.addWidget(QtWidgets.QLabel("Yön"))
        sat.addWidget(self.yon)
        sat.addStretch(1)
        g.addLayout(sat, 4, 0, 1, 4)
        yatay.addLayout(g, 1)

        self.onizleme = pg.PlotWidget()
        self.onizleme.setFixedSize(230, 88)
        self.onizleme.hideAxis("bottom")
        self.onizleme.setMouseEnabled(False, False)
        self.onizleme_cizgi = self.onizleme.plot(pen=pg.mkPen("#60a5fa", width=2))
        yatay.addWidget(self.onizleme)
        self.govde.addLayout(yatay)

        alt = QtWidgets.QHBoxLayout()
        uygula = buton("Sinyali Uygula", MAVI, 32)
        self.baslat_b = buton("▶ Başlat", YESIL, 32)
        durdur = buton("■ Durdur", KIRMIZI, 32)
        sifirla = buton("Sıfırla", None, 32)
        uygula.clicked.connect(self.uygula)
        self.baslat_b.clicked.connect(self.baslat)
        durdur.clicked.connect(self.p.sinyal_durdur)
        sifirla.clicked.connect(self.sifirla)
        for b in (uygula, self.baslat_b, durdur, sifirla):
            b.setMinimumWidth(110)
            alt.addWidget(b)
        self.mesaj = QtWidgets.QLabel("")
        self.mesaj.setWordWrap(True)
        self.mesaj.setMaximumHeight(34)                # uzun uyarı paneli büyütüp grafikleri itmesin (tamamı ipucunda)
        self.mesaj.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        alt.addWidget(self.mesaj, 1)
        self.govde.addLayout(alt)

        self.sifirdan.toggled.connect(self._degisti)
        self.yon.currentIndexChanged.connect(self._degisti)
        for k in kutular:
            (k.currentIndexChanged if isinstance(k, QtWidgets.QComboBox) else k.valueChanged).connect(self._degisti)
        self.sifirla()

    # ------------------------------------------------------------ form
    def parametreler(self):
        return dict(tur=TURLER[self.tur.currentIndex()][1], alan=self.alan.currentIndex(), genlik=self.genlik.value(),
                    frekans=self.frekans.value(), tekrar=int(self.tekrar.value()), taban=self.taban.value(),
                    duty=self.duty.value() / 100, f2=self.f2.value(),
                    sifirdan=self.sifirdan.isChecked(), yon=1 if self.yon.currentIndex() == 0 else -1)

    def _degisti(self):
        hiz = self.alan.currentIndex() == 1
        self.genlik.setSuffix(" mm/s" if hiz else " mm")
        tur = TURLER[self.tur.currentIndex()]
        for ad, gorunur in (("Taban hız", hiz), ("Duty", tur[2]), ("Bitiş frek.", tur[1] == CHIRP)):
            for w in self.etiket[ad]:
                w.setVisible(gorunur)
        self.yon.setEnabled(self.sifirdan.isChecked())
        self.hazir = None                                   # değişiklik → yeniden uygulanmalı
        self.baslat_b.setEnabled(False)
        self._yaz(f"Parametreleri girip <b>Sinyali Uygula</b>'ya basın.", "#94a3b8")
        z, y = sk.onizleme(self.parametreler())
        self.onizleme_cizgi.setData(z, y)

    def _yaz(self, yazi, renk):
        self.mesaj.setText(f"<span style='color:{renk}'>{yazi}</span>")
        self.mesaj.setToolTip(re.sub("<[^>]+>", "", yazi))

    # ------------------------------------------------------------ butonlar
    def uygula(self):
        p = self.parametreler()
        hata, uyari = sk.dogrula(p, self.p.ayarlar, self.p.konum_mm())
        if hata:
            self._yaz("✖ " + " ".join(hata), KIRMIZI)
            QtWidgets.QMessageBox.warning(self, "Sinyal uygulanamaz", "\n\n".join(hata))
            return
        self.hazir = p
        self.baslat_b.setEnabled(True)
        ozet = f"✔ Hazır: {TURLER[self.tur.currentIndex()][0]}, {self.alan.currentText().lower()}, " \
               f"genlik {p['genlik']:g}, {p['frekans']:g} Hz, {p['tekrar']} tekrar" +                (f", sıfırdan {self.yon.currentText().lower()} yönde." if p["sifirdan"] else ".")
        self._yaz(ozet + ("  ⚠ " + " ".join(uyari) if uyari else ""), SARI if uyari else YESIL)

    def baslat(self):
        if self.hazir is None:
            return
        if self.p.sinyal_baslat(self.hazir):
            self._yaz("▶ Sinyal uygulanıyor…", YESIL)

    def sifirla(self):
        for k in (self.tur, self.alan, self.genlik, self.frekans, self.tekrar, self.taban, self.duty, self.f2):
            k.blockSignals(True)
        self.tur.setCurrentIndex(VARSAYILAN["tur"])
        self.alan.setCurrentIndex(VARSAYILAN["alan"])
        self.genlik.setValue(VARSAYILAN["genlik"])
        self.frekans.setValue(VARSAYILAN["frekans"])
        self.tekrar.setValue(VARSAYILAN["tekrar"])
        self.taban.setValue(VARSAYILAN["taban"])
        self.duty.setValue(VARSAYILAN["duty"])
        self.f2.setValue(VARSAYILAN["f2"])
        for k in (self.tur, self.alan, self.genlik, self.frekans, self.tekrar, self.taban, self.duty, self.f2):
            k.blockSignals(False)
        self._degisti()
