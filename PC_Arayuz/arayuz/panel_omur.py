"""
panel_omur.py — BİLEŞEN ÖMRÜ

Bileşenin ilk çalıştığı günden beri biriken istatistikler (veri/bilesen_omru.json).
Program kapatılıp açılınca kaybolmaz; ilk çalışma tarihi bir kez yazılır, arayüzden değiştirilemez.
Her kart: başlık · büyük değer · küçük açıklama satırı.
"""
from PySide6 import QtCore, QtWidgets

from . import motor_katalogu as mk
from .ortak import Panel


class OmurKarti(QtWidgets.QFrame):
    def __init__(self, baslik):
        super().__init__()
        self.setStyleSheet("QFrame{background:#151a21;border-radius:6px;}")
        d = QtWidgets.QVBoxLayout(self)
        d.setContentsMargins(12, 7, 12, 8)
        d.setSpacing(1)
        b = QtWidgets.QLabel(baslik)
        b.setStyleSheet("color:#94a3b8;font-size:11px;")
        self.deger = QtWidgets.QLabel("—")
        self.deger.setStyleSheet("font-size:16px;font-weight:700;font-family:Consolas;color:#e2e8f0;")
        self.ek = QtWidgets.QLabel("")
        self.ek.setStyleSheet("color:#64748b;font-size:10px;")
        self.ek.setWordWrap(True)
        for w in (b, self.deger, self.ek):
            d.addWidget(w)

    def yaz(self, deger, ek=""):
        self.deger.setText(deger)
        self.ek.setText(ek)
        self.ek.setVisible(bool(ek))


class OmurPaneli(Panel):
    def __init__(self, pencere):
        super().__init__(6, "BİLEŞEN ÖMRÜ")
        self.p = pencere
        self.setToolTip("Veriler kalıcıdır (veri/bilesen_omru.json); ilk çalışma tarihi otomatik kaydedilir "
                        "ve değiştirilemez.")
        self.kart = {}
        for anahtar, ad in [("calisma", "Toplam çalışma süresi"), ("yol", "Toplam alınan yol"),
                            ("sicaklik", "En yüksek sıcaklık"), ("rulman", "Rulman ömrü (datasheet)"),
                            ("ilk", "İlk çalışma tarihi")]:
            k = OmurKarti(ad)
            self.govde.addWidget(k)
            self.kart[anahtar] = k
        self.govde.setSpacing(6)
        self.govde.addStretch(1)
        z = QtCore.QTimer(self)
        z.timeout.connect(self.guncelle)
        z.start(1000)
        self.guncelle()

    def guncelle(self):
        a, o = self.p.ayarlar, self.p.veri.omur
        sn = o["calisma_s"]
        self.kart["calisma"].yaz(f"{int(sn // 3600)} sa {int(sn % 3600 // 60):02d} dk", "motorun hareket ettiği süre")
        self.kart["yol"].yaz(f"{o['yol_mm'] / 1000:.2f} m", f"{o['yol_mm'] / a.d['hatve_mm']:.0f} motor turu")
        self.kart["sicaklik"].yaz("—" if o["maks_sicaklik"] is None else f"{o['maks_sicaklik']:.1f} °C",
                                  f"datasheet sınırı {mk.ORTAK['ortam_maks']:.0f} °C")
        m = mk.motor(a)
        oran = mk.rulman_kullanimi(m, o["yol_mm"], a.d["hatve_mm"])
        self.kart["rulman"].yaz(f"%{100 * oran:.4f}", f"kullanıldı · {m['rulman_saat']:.0f} sa @ {m['rulman_rpm']:.0f} rpm")
        ilk = o["ilk_calisma"] or "henüz çalışmadı"
        tarih, _, saat = ilk.partition(" ")
        self.kart["ilk"].yaz(tarih, saat)
