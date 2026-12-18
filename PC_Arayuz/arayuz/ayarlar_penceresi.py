"""ayarlar_penceresi.py — ⚙ Ayarlar: yalnız gerekli mekanik ve hareket parametreleri."""
from PySide6 import QtWidgets

from .ortak import sayi_kutusu


class AyarlarPenceresi(QtWidgets.QDialog):
    def __init__(self, ayarlar, ust=None):
        super().__init__(ust)
        self.setWindowTitle("Ayarlar")
        self.a = ayarlar
        f = QtWidgets.QFormLayout(self)

        self.tam_adim = sayi_kutusu(1, 1000, ayarlar["tam_adim"], 0, 1, "adım/tur")
        self.mikroadim = QtWidgets.QComboBox()
        self.mikroadim.addItems(["1", "2", "4", "8", "16"])
        self.mikroadim.setCurrentText(str(ayarlar["mikroadim"]))
        self.ppr = sayi_kutusu(1, 100000, ayarlar["enkoder_ppr"], 0, 1, "darbe/tur")
        self.enk_yon = QtWidgets.QComboBox()
        self.enk_yon.addItems(["+1", "-1"])
        self.enk_yon.setCurrentIndex(0 if ayarlar["enkoder_yon"] > 0 else 1)
        self.mot_yon = QtWidgets.QComboBox()
        self.mot_yon.addItems(["+1", "-1"])
        self.mot_yon.setCurrentIndex(0 if ayarlar["motor_yon"] > 0 else 1)
        self.hatve = sayi_kutusu(0.1, 200, ayarlar["hatve_mm"], 2, 0.5, "mm/tur")
        self.vmax = sayi_kutusu(1, round(ayarlar.donanim_maks_hiz), min(ayarlar["maks_hiz"], ayarlar.donanim_maks_hiz),
                                1, 5, "mm/s")
        self.vmax.setToolTip(f"Kart en fazla {ayarlar.donanim_maks_hiz:.0f} mm/s step üretebilir (1/16 mikroadım). "
                             "Yüksek hızda motor torku düşer.")
        self.amax = sayi_kutusu(10, 20000, ayarlar["maks_ivme"], 0, 50, "mm/s²")
        self.kp = sayi_kutusu(1, 500, ayarlar["kp"], 1, 5)
        self.sont = sayi_kutusu(1, 10000, ayarlar["sont_mohm"], 0, 10, "mΩ")

        f.addRow(QtWidgets.QLabel("<b>Mekanik</b>"))
        f.addRow("Motor tam adım", self.tam_adim)
        f.addRow("Mikroadım (A4988)", self.mikroadim)
        f.addRow("Enkoder çözünürlüğü", self.ppr)
        f.addRow("Enkoder yönü", self.enk_yon)
        f.addRow("Motor yönü", self.mot_yon)
        f.addRow("Vida hatvesi", self.hatve)
        f.addRow(QtWidgets.QLabel("<b>Hareket</b>"))
        f.addRow("Maksimum hız", self.vmax)
        f.addRow("Maksimum ivme", self.amax)
        f.addRow("Kapalı çevrim kazancı (Kp)", self.kp)
        f.addRow(QtWidgets.QLabel("<b>Sensör</b>"))
        f.addRow("INA219 şönt direnci", self.sont)

        butonlar = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        butonlar.accepted.connect(self._kaydet)
        butonlar.rejected.connect(self.reject)
        f.addRow(butonlar)

    def _kaydet(self):
        a = self.a
        a["tam_adim"] = int(self.tam_adim.value())
        a["mikroadim"] = int(self.mikroadim.currentText())
        a["enkoder_ppr"] = int(self.ppr.value())
        a["enkoder_yon"] = 1 if self.enk_yon.currentIndex() == 0 else -1
        a["motor_yon"] = 1 if self.mot_yon.currentIndex() == 0 else -1
        a["hatve_mm"] = self.hatve.value()
        a["maks_hiz"] = self.vmax.value()
        a["maks_ivme"] = self.amax.value()
        a["kp"] = self.kp.value()
        a["sont_mohm"] = self.sont.value()
        self.accept()
