"""
panel_saglik.py — 4 · ANLIK SİSTEM SAĞLIĞI

Saniyede bir saglik_modeli.degerlendir() çağrılır:
  - 5 parametre: anlık değer, normal aralık, kritik sınır (seçili motorun datasheet değerlerinden), durum
  - Genel sağlık puanı (0–100) ve seviye (NORMAL / UYARI / KRİTİK)
"Ölçütler" penceresi hesaplama yöntemini gösterir; ağırlıklar ve eşikler buradan değiştirilir.
"""
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import Qt

from . import motor_katalogu as mk
from . import saglik_modeli as sm
from .ortak import GRI, Panel, durum_rengi, sayi_kutusu


class SaglikPaneli(Panel):
    def __init__(self, pencere):
        super().__init__(4, "SİSTEM SAĞLIĞI")
        self.p = pencere

        ust = QtWidgets.QHBoxLayout()
        self.puan = QtWidgets.QLabel("—")
        self.puan.setStyleSheet("font-size:40px;font-weight:800;font-family:Consolas;")
        self.puan.setMinimumWidth(96)
        self.seviye = QtWidgets.QLabel("VERİ YOK")
        self.seviye.setAlignment(Qt.AlignCenter)
        self.seviye.setMinimumHeight(36)
        self._seviye_rengi(GRI)
        olcut = QtWidgets.QPushButton("Ölçütler…")
        olcut.clicked.connect(lambda: OlcutPenceresi(self.p, self).exec())
        ust.addWidget(self.puan)
        ust.addWidget(self.seviye, 1)
        ust.addWidget(olcut)
        self.govde.addLayout(ust)

        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(3)
        for c, b in enumerate(["Parametre", "Anlık", "Normal", "Kritik", "Durum"]):
            e = QtWidgets.QLabel(b)
            e.setStyleSheet("color:#94a3b8;font-size:11px;")
            g.addWidget(e, 0, c)
        self.satir = {}
        for r, (ad, yazi, birim) in enumerate(sm.PARAMETRELER, 1):
            hucre = [QtWidgets.QLabel(f"{yazi} ({birim})")] + [QtWidgets.QLabel("—") for _ in range(4)]
            for c, h in enumerate(hucre):
                h.setStyleSheet("font-family:Consolas;font-size:12px;" if 0 < c < 4 else "font-size:12px;")
                g.addWidget(h, r, c)
            hucre[4].setAlignment(Qt.AlignCenter)
            self.satir[ad] = hucre
        self.govde.addLayout(g)

        self.govde.addStretch(1)

        z = QtCore.QTimer(self)
        z.timeout.connect(self.guncelle)
        z.start(1000)

    def _seviye_rengi(self, renk):
        self.seviye.setStyleSheet(f"background:{renk};color:#0b0d10;border-radius:5px;font-size:16px;font-weight:800;")

    def guncelle(self):
        a = self.p.ayarlar
        kal = a["kalibrasyon"]
        aralik = (-a.sifir_mm, kal["uc_mm"] - a.sifir_mm) if kal.get("uc_mm") else None    # fiziksel uçlar
        s = sm.degerlendir(self.p.veri.son_satirlar(10), 0.0, a["sinirlar"],
                           a["olcutler"], self.p.model, aralik, a, self.p.veri.kayma_yeni(sm.KAYMA_SONME_S),
                           self.p.veri.anlik_fark())
        self.p.saglik_sonucu = s
        if s is None:
            return
        renk = durum_rengi(s["seviye"])
        self.puan.setText(f"{s['puan']:.0f}")
        self.puan.setStyleSheet(f"font-size:40px;font-weight:800;font-family:Consolas;color:{renk};")
        self.seviye.setText(s["seviye"])
        self._seviye_rengi(renk)
        for ad, hucre in self.satir.items():
            d = s["parametreler"][ad]
            hucre[1].setText(d["deger"])
            hucre[2].setText(d["normal"])
            hucre[3].setText(d["kritik"])
            hucre[4].setText(d["durum"])
            hucre[4].setStyleSheet(f"background:{durum_rengi(d['durum'])};color:#0b0d10;border-radius:3px;"
                                   f"font-weight:700;font-size:11px;padding:1px 4px;")


class OlcutPenceresi(QtWidgets.QDialog):
    """Sağlık puanı ölçütleri: her parametre için normal / kritik değer ve 100 üzerinden önem."""
    PARAM = [("sicaklik", "Sıcaklık", "°C", 0, 150, 1), ("akim", "Akım", "A", 0.01, 5, 2),
             ("kayma", "Adım kaçırma", "adım", 0.01, 100, 2)]

    def __init__(self, pencere, ust=None):
        super().__init__(ust)
        self.setWindowTitle("Sağlık puanı ölçütleri")
        self.p = pencere
        a = pencere.ayarlar
        o = a["olcutler"]
        d = QtWidgets.QVBoxLayout(self)

        m = QtWidgets.QHBoxLayout()
        m.addWidget(QtWidgets.QLabel("Motor (datasheet)"))
        self.motor = QtWidgets.QComboBox()
        self.motor.addItems(list(mk.MOTORLAR))
        self.motor.setCurrentText(a.d.get("motor_modeli", mk.VARSAYILAN_MOTOR))
        m.addWidget(self.motor, 1)
        d.addLayout(m)

        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        for c, b in enumerate(["Parametre", "Normal (≤)", "Kritik (>)", "Önem (puan / 100)"]):
            e = QtWidgets.QLabel(b)
            e.setStyleSheet("color:#94a3b8;font-size:11px;")
            g.addWidget(e, 0, c)
        gecerli, _ = sm.esikler(a, self._gerilim(), self._sicaklik())
        self.normal, self.kritik, self.onem = {}, {}, {}
        for r, (ad, yazi, birim, alt, ust_, ond) in enumerate(self.PARAM, 1):
            g.addWidget(QtWidgets.QLabel(yazi), r, 0)
            self.normal[ad] = sayi_kutusu(alt, ust_, gecerli[ad][0], ond, 10 ** -ond * 5 if ond else 1, birim)
            self.kritik[ad] = sayi_kutusu(alt, ust_, gecerli[ad][1], ond, 10 ** -ond * 5 if ond else 1, birim)
            self.onem[ad] = sayi_kutusu(0, 100, o["agirlik"].get(ad, 0), 0, 5)
            self.onem[ad].valueChanged.connect(self._toplam_yaz)
            g.addWidget(self.normal[ad], r, 1)
            g.addWidget(self.kritik[ad], r, 2)
            g.addWidget(self.onem[ad], r, 3)
        self.toplam = QtWidgets.QLabel()
        g.addWidget(self.toplam, len(self.PARAM) + 1, 3)
        varsayilan = QtWidgets.QPushButton("Varsayılanlara dön")
        varsayilan.setToolTip("Normal / kritik değerleri seçili motorun datasheet'inden, önemi 30 / 30 / 40 yapar")
        varsayilan.clicked.connect(self._varsayilan)
        g.addWidget(varsayilan, len(self.PARAM) + 1, 0, 1, 2)
        d.addLayout(g)

        f = QtWidgets.QFormLayout()
        self.uyari = sayi_kutusu(1, 100, o["uyari_esigi"], 0, 5)
        self.kritik_esik = sayi_kutusu(0, 99, o["kritik_esigi"], 0, 5)
        self.model = QtWidgets.QCheckBox("Eğitilmiş modeli kullan")
        self.model.setChecked(o["model_kullan"])
        f.addRow("NORMAL için en az puan", self.uyari)
        f.addRow("UYARI için en az puan (altı KRİTİK)", self.kritik_esik)
        f.addRow(self.model)
        d.addLayout(f)

        b = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        b.accepted.connect(self._kaydet)
        b.rejected.connect(self.reject)
        d.addWidget(b)
        self._toplam_yaz()

    def _gerilim(self):
        t = self.p.son
        return t.gerilim_mV / 1000 if t and t.gerilim_mV > 3000 else None

    def _sicaklik(self):
        t = self.p.son
        return t.sicaklik if t and t.sicaklik > 0 else None

    def _toplam_yaz(self):
        top = sum(k.value() for k in self.onem.values())
        renk = "#22c55e" if abs(top - 100) < 0.5 else "#ef4444"
        self.toplam.setText(f"<b style='color:{renk}'>Toplam: {top:.0f} / 100</b>")

    def _varsayilan(self):
        a = self.p.ayarlar
        eski = dict(a["olcutler"].get("esikler") or {})
        motor_eski = a.d.get("motor_modeli")
        a["olcutler"]["esikler"] = {}
        a.d["motor_modeli"] = self.motor.currentText()
        _, ds = sm.esikler(a, self._gerilim(), self._sicaklik())
        a["olcutler"]["esikler"], a.d["motor_modeli"] = eski, motor_eski          # kaydet'e basılana kadar değişmez
        for ad in ds:
            self.normal[ad].setValue(ds[ad][0])
            self.kritik[ad].setValue(ds[ad][1])
        for ad, deger in (("sicaklik", 30), ("akim", 30), ("kayma", 40)):
            self.onem[ad].setValue(deger)

    def _kaydet(self):
        for ad, yazi, *_ in self.PARAM:
            if self.normal[ad].value() >= self.kritik[ad].value():
                QtWidgets.QMessageBox.warning(self, "Ölçütler", f"{yazi}: normal değer kritik değerden küçük olmalı.")
                return
        if abs(sum(k.value() for k in self.onem.values()) - 100) >= 0.5:
            QtWidgets.QMessageBox.warning(self, "Ölçütler", "Önem değerlerinin toplamı 100 olmalı.")
            return
        if self.kritik_esik.value() >= self.uyari.value():
            QtWidgets.QMessageBox.warning(self, "Ölçütler", "UYARI puanı, NORMAL puanından küçük olmalı.")
            return
        a = self.p.ayarlar
        a["motor_modeli"] = self.motor.currentText()
        o = a["olcutler"]
        o["agirlik"] = {ad: k.value() for ad, k in self.onem.items()}
        o["esikler"] = {ad: [self.normal[ad].value(), self.kritik[ad].value()] for ad, *_ in self.PARAM}
        o.update(uyari_esigi=self.uyari.value(), kritik_esigi=self.kritik_esik.value(),
                 model_kullan=self.model.isChecked())
        a.kaydet()
        self.p.mesaj("Sağlık ölçütleri kaydedildi")
        self.accept()
