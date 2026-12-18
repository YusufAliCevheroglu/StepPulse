"""
panel_kalibrasyon.py — 3 · KALİBRASYON

  Referansa Git            : kızak geri uçtaki limit anahtarına gider; orası makine 0'ı (HOME)
  ◀ ▶                      : elle sürme (basılı tut) — ileri uca götürmek için
  İleri Ucu Kaydet         : kızağın şu anki konumu ileri hareket sınırı olur
  Merkezi Sıfır Kabul Et   : iki sınırın tam ortası sıfır noktası olur
  Manuel Sıfır             : sıfır noktası sayısal girilir (HOME'dan mm)
  Kalibrasyonu Kaydet      : değerler kalıcı kaydedilir ve yazılım kilidi kurulur
  Kayıtlı Kalibrasyonu Sil : kayıt silinir, kilit kaldırılır
Değişiklikler "Kaydet"e basılana kadar taslaktır ve panelde "kaydedilmedi" olarak görünür.
"""
from datetime import datetime

from PySide6 import QtCore, QtWidgets

from .ortak import GRI, KIRMIZI, MAVI, SARI, YESIL, Panel, buton, sayi_kutusu

GUVENLIK_PAYI_MM = 2.0


class KalibrasyonPaneli(Panel):
    def __init__(self, pencere):
        super().__init__(3, "KALİBRASYON")
        self.p = pencere
        self.taslak = dict(pencere.ayarlar["kalibrasyon"])
        g = QtWidgets.QGridLayout()
        g.setSpacing(5)

        self.durum = QtWidgets.QLabel()
        self.durum.setWordWrap(True)
        self.durum.setStyleSheet("background:#151a21;border-radius:4px;padding:6px;font-family:Consolas;")
        self.govde.addWidget(self.durum)

        referans = buton("Referansa Git", MAVI, 32)
        referans.clicked.connect(self.referansa_git)
        geri, ileri = buton("◀", None, 32), buton("▶", None, 32)
        geri.pressed.connect(lambda: self.jog(-1))
        ileri.pressed.connect(lambda: self.jog(1))
        for b in (geri, ileri):
            b.released.connect(self.jog_bitti)
            b.setFixedWidth(44)
        self.jog_hizi = sayi_kutusu(0.5, round(pencere.ayarlar.donanim_maks_hiz), 5, 1, 1, "mm/s")
        g.addWidget(referans, 0, 0, 1, 2)
        jog = QtWidgets.QHBoxLayout()
        jog.addWidget(geri)
        jog.addWidget(self.jog_hizi)
        jog.addWidget(ileri)
        g.addLayout(jog, 0, 2, 1, 2)

        ileri_uc = buton("İleri Ucu Kaydet", None, 32)
        ileri_uc.clicked.connect(self.ileri_ucu_kaydet)
        merkez = buton("Merkezi Sıfır Kabul Et", None, 32)
        merkez.clicked.connect(self.merkezi_sifir)
        self.tara = buton("▶▶ İleri Uca Sür", MAVI, 32)
        self.tara.clicked.connect(self.tarama)
        self.taraniyor = False
        g.addWidget(self.tara, 1, 0, 1, 4)
        g.addWidget(ileri_uc, 2, 0, 1, 2)
        g.addWidget(merkez, 2, 2, 1, 2)

        self.manuel = sayi_kutusu(0, 2000, 0, 2, 1, "mm")
        self.manuel.setToolTip("Sıfır noktasının HOME'a (makine 0) uzaklığı")
        uygula = QtWidgets.QPushButton("Sıfırı uygula")
        uygula.clicked.connect(self.manuel_sifir)
        g.addWidget(QtWidgets.QLabel("Manuel sıfır"), 3, 0)
        g.addWidget(self.manuel, 3, 1, 1, 2)
        g.addWidget(uygula, 3, 3)

        kaydet = buton("Kalibrasyonu Kaydet", YESIL, 32)
        kaydet.clicked.connect(self.kaydet)
        sil = buton("Kayıtlı Kalibrasyonu Sil", None, 32)
        sil.clicked.connect(self.sil)
        g.addWidget(kaydet, 4, 0, 1, 2)
        g.addWidget(sil, 4, 2, 1, 2)
        self.govde.addLayout(g)

        pencere.olay_geldi.connect(self._olay)
        z = QtCore.QTimer(self)
        z.timeout.connect(self._yaz)
        z.start(1000)
        self._yaz()

    # ------------------------------------------------------------ işlemler
    def referansa_git(self):
        if self.p.surucuyu_ac():
            self.p.gonder("HOME")                        # HOME sırasında kart yazılım kilidine bakmaz

    def jog(self, yon):
        """Elle sürme (basılı tut). Yazılım kilidi açıksa kızak kayıtlı uçlarda kendiliğinden durur.
        Yeni ileri uç aramak için '▶▶ İleri Uca Sür' kullanılır."""
        if self.p.surucuyu_ac():
            hiz = min(self.jog_hizi.value(), self.p.ayarlar.calisma_maks_hiz)   # hız sınırı geçilmez
            self.p.gonder(f"JOG {yon * self.p.ayarlar.mm_den_step(hiz):.0f}")

    def jog_bitti(self):
        self.p.gonder("STOP")

    def tarama(self):
        """HOME'dan sonra: 1. basış kızağı ileri (anahtarın tersi yönde) sabit hızla sürer,
        2. basış ('DUR') durdurur ve durduğu nokta İleri Uç olarak taslağa yazılır."""
        if not self.taraniyor:
            if not (self.p.son and self.p.son.var("HOMED")):
                QtWidgets.QMessageBox.warning(self, "Kalibrasyon", "Önce 'Referansa Git' yapılmalı.")
                return
            if not self.p.surucuyu_ac():
                return
            self.p.gonder("SET slim 0")                  # eski kilit yeni ucu bulmayı engellemesin
            self.p.gonder(f"JOG {self.p.ayarlar.mm_den_step(min(self.jog_hizi.value(), self.p.ayarlar.calisma_maks_hiz)):.0f}")
            self._tara_dugmesi(True)
        else:
            self.p.gonder("STOP")
            self._tara_dugmesi(False)
            QtCore.QTimer.singleShot(600, self._tarama_bitti)
            QtCore.QTimer.singleShot(700, self.kilidi_kur)   # kaydedilene kadar eski kilit geri gelir   # kızak tamamen dursun, sonra ölç

    def _tara_dugmesi(self, aktif):
        self.taraniyor = aktif
        renk = KIRMIZI if aktif else MAVI
        self.tara.setText("■ DUR  — burası ileri uç" if aktif else "▶▶ İleri Uca Sür")
        self.tara.setStyleSheet(f"QPushButton{{background:{renk};color:white;font-weight:600;border-radius:6px;}}")

    def _tarama_bitti(self):
        self.ileri_ucu_kaydet()
        if self.taslak.get("uc_mm"):
            self.p.mesaj(f"İleri uç {self.taslak['uc_mm']:.2f} mm olarak alındı — "
                         "'Merkezi Sıfır Kabul Et' ve 'Kalibrasyonu Kaydet' ile bitirin", SARI)

    def _makine_konum(self):
        t = self.p.son
        return self.p.ayarlar.sayim_dan_mm(t.enkoder) if t else 0.0

    def ileri_ucu_kaydet(self):
        t = self.p.son
        if t is None or not t.var("HOMED"):
            QtWidgets.QMessageBox.warning(self, "Kalibrasyon", "Önce 'Referansa Git' yapılmalı.")
            return
        uc = self._makine_konum()
        if uc < 5:
            QtWidgets.QMessageBox.warning(self, "Kalibrasyon", "Kızak referans noktasına çok yakın. Önce ▶ ile ileri uca götürün.")
            return
        self.taslak.update(uc_mm=round(uc, 2), maks_mm=round(uc - GUVENLIK_PAYI_MM, 2))
        self.taslak.setdefault("sifir_mm", 0.0)
        self._yaz()

    def merkezi_sifir(self):
        if not self.taslak.get("maks_mm"):
            QtWidgets.QMessageBox.warning(self, "Kalibrasyon", "Önce ileri ucu kaydedin.")
            return
        self.taslak["sifir_mm"] = round(self.taslak["maks_mm"] / 2, 2)
        self.manuel.setValue(self.taslak["sifir_mm"])
        self._yaz()

    def manuel_sifir(self):
        ust = self.taslak.get("maks_mm")
        if ust is not None and not 0 <= self.manuel.value() <= ust:
            QtWidgets.QMessageBox.warning(self, "Kalibrasyon", f"Sıfır noktası 0 … {ust:.1f} mm arasında olmalı.")
            return
        self.taslak["sifir_mm"] = round(self.manuel.value(), 2)
        self._yaz()

    def kaydet(self):
        if not self.taslak.get("maks_mm"):
            QtWidgets.QMessageBox.warning(self, "Kalibrasyon", "Kaydedilecek kalibrasyon yok (ileri uç kaydedilmedi).")
            return
        self.taslak["tarih"] = datetime.now().strftime("%d.%m.%Y %H:%M")
        self.p.ayarlar["kalibrasyon"] = dict(self.taslak)
        self.p.ayarlar.kaydet()
        self.kilidi_kur()
        if self.p.ikiz:
            self.p.ikiz.set_travel(self.taslak["uc_mm"])
        self.p.mesaj(f"Kalibrasyon kaydedildi — sıfır {self.taslak['sifir_mm']:.2f} mm", YESIL)
        self._yaz()

    def sil(self):
        if QtWidgets.QMessageBox.question(self, "Kalibrasyon", "Kayıtlı kalibrasyon silinsin mi?") != QtWidgets.QMessageBox.Yes:
            return
        self.taslak = {}
        self.p.ayarlar["kalibrasyon"] = {}
        self.p.ayarlar.kaydet()
        self.p.gonder("SET slim 0")
        self.p.mesaj("Kalibrasyon silindi; yazılım kilidi kaldırıldı", SARI)
        self._yaz()

    def kilidi_kur(self):
        kal = self.p.ayarlar["kalibrasyon"]
        if kal.get("maks_mm"):
            self.p.gonder("SET smin 0")
            self.p.gonder(f"SET smax {self.p.ayarlar.mm_den_step(kal['maks_mm']):.0f}")
            self.p.gonder("SET slim 1")

    def _olay(self, ad, sayi):
        if self.taraniyor and ad in ("ESTOP", "STALL", "LIMIT", "WDOG", "STOP"):
            self._tara_dugmesi(False)                    # tarama kesildi; uç kaydedilmez
            self.p.mesaj(f"İleri uca sürme kesildi ({ad}) — uç kaydedilmedi", SARI)
            self.kilidi_kur()
        if ad == "HOMED":
            self.kilidi_kur()
            self._yaz()

    # ------------------------------------------------------------ durum yazısı
    def _yaz(self):
        kayitli = self.p.ayarlar["kalibrasyon"]
        t = self.taslak
        homed = bool(self.p.son and self.p.son.var("HOMED"))
        degisti = t != kayitli
        satirlar = [f"Referans (HOME) : <b style='color:{YESIL if homed else SARI}'>{'yapıldı' if homed else 'yapılmadı'}</b>"]
        if self.p.son:
            kilit = self.p.son.var("KILIT")
            satirlar.append(f"Yazılım kilidi  : <b style='color:{YESIL if kilit else KIRMIZI}'>"
                            f"{'AKTİF' if kilit else 'KAPALI'}</b>"
                            + ("" if kilit or homed else " <span style='color:#94a3b8'>(Referansa Git ile kurulur)</span>"))
        if t.get("uc_mm"):
            satirlar.append(f"İleri uç        : {t['uc_mm']:.2f} mm  (kilit {t['maks_mm']:.2f})")
            satirlar.append(f"Sıfır noktası   : <b style='color:#60a5fa'>{t.get('sifir_mm', 0):.2f} mm</b> (HOME'dan)")
            alt, ust = -t.get("sifir_mm", 0), t["maks_mm"] - t.get("sifir_mm", 0)
            satirlar.append(f"Çalışma aralığı : {alt:+.1f} … {ust:+.1f} mm")
        else:
            satirlar.append("İleri uç        : <span style='color:#94a3b8'>kaydedilmedi</span>")
        if degisti:
            satirlar.append(f"<b style='color:{SARI}'>● Değişiklikler kaydedilmedi</b>")
        elif kayitli.get("tarih"):
            satirlar.append(f"<span style='color:{YESIL}'>✔ Kayıtlı ({kayitli['tarih']})</span>")
        self.durum.setText("<br>".join(satirlar).replace("  ", "&nbsp;&nbsp;"))
