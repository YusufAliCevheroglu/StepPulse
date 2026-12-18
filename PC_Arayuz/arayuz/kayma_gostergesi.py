"""
kayma_gostergesi.py — 8A · ADIM KAÇIRMA GÖSTERGELERİ

Kaçırılan adımı birkaç birimde ve zaman içinde gösterir:
  Şu anki sapma : motor dururken gönderilen step ile enkoderin gördüğü konum farkı
                  (tam adım, mm, derece). Kaçırma kaydedilince arayüz SYNC ile bunu sıfırlar.
  Son kaçırma   : en son olayın saati ve büyüklüğü
  Son 1 dk / 10 dk / bu oturum / toplam (bileşen ömrü)
  İki disk      : STEP diski   = motora gönderilen adım (kartın step sayacı) → mil açısı
                  ENKODER diski = enkoderin algıladığı dönüş, adıma çevrilmiş → gerçek mil açısı
                  İki ibre üst üste ise adım kaçırma yok; aradaki açı = kaçırılan adım.
1 tam adım = 1.8° = mikroadım sayısı kadar STEP darbesi (1/16'da 16 darbe).
"""
import time
from datetime import datetime

from PySide6 import QtCore, QtGui, QtWidgets

from . import motor_katalogu as mk
from .ortak import GRI, KIRMIZI, SARI, YESIL


class Disk(QtWidgets.QWidget):
    """Mil açısını gösteren disk: 200 tam adım çentiği (her 10'da bir uzun), ibre ve ortada sayaç."""

    def __init__(self, baslik, renk):
        super().__init__()
        self.baslik, self.renk = baslik, QtGui.QColor(renk)
        self.aci, self.diger_aci = 0.0, None             # derece; diger_aci = karşı diskin ibresi (soluk)
        self.satir1, self.satir2 = "—", ""
        self.setMinimumSize(110, 140)

    def ayarla(self, aci, diger_aci, satir1, satir2):
        self.aci, self.diger_aci, self.satir1, self.satir2 = aci, diger_aci, satir1, satir2
        self.update()

    def paintEvent(self, _):
        import math
        q = QtGui.QPainter(self)
        q.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        r = min(w, h - 34) / 2 - 4
        cx, cy = w / 2, 16 + r + 2
        q.setPen(QtGui.QColor("#cbd5e1"))
        f = q.font(); f.setPointSize(8); f.setBold(True); q.setFont(f)
        q.drawText(QtCore.QRectF(0, 0, w, 14), QtCore.Qt.AlignCenter, self.baslik)
        q.setPen(QtGui.QPen(QtGui.QColor("#3b4757"), 2))
        q.setBrush(QtGui.QColor("#151a21"))
        q.drawEllipse(QtCore.QPointF(cx, cy), r, r)
        for i in range(0, 200, 5):                        # çentikler: 5 tam adımda bir, 50'de bir uzun
            a = math.radians(i * 1.8 - 90)
            uzun = i % 50 == 0
            r1 = r - (9 if uzun else 4)
            q.setPen(QtGui.QPen(QtGui.QColor("#64748b" if uzun else "#3b4757"), 2 if uzun else 1))
            q.drawLine(QtCore.QPointF(cx + r1 * math.cos(a), cy + r1 * math.sin(a)),
                       QtCore.QPointF(cx + (r - 1) * math.cos(a), cy + (r - 1) * math.sin(a)))

        def ibre(aci, renk, kalinlik):
            a = math.radians(aci - 90)
            q.setPen(QtGui.QPen(renk, kalinlik, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
            q.drawLine(QtCore.QPointF(cx, cy), QtCore.QPointF(cx + (r - 6) * math.cos(a), cy + (r - 6) * math.sin(a)))

        if self.diger_aci is not None:
            soluk = QtGui.QColor("#94a3b8"); soluk.setAlpha(110)
            ibre(self.diger_aci, soluk, 2)
        ibre(self.aci, self.renk, 3)
        q.setBrush(self.renk); q.setPen(QtCore.Qt.NoPen)
        q.drawEllipse(QtCore.QPointF(cx, cy), 4, 4)
        q.setPen(QtGui.QColor("#e2e8f0"))
        f.setPointSize(9); q.setFont(f)
        q.drawText(QtCore.QRectF(0, cy + r + 2, w, 15), QtCore.Qt.AlignCenter, self.satir1)
        f.setBold(False); f.setPointSize(8); q.setFont(f)
        q.setPen(QtGui.QColor("#94a3b8"))
        q.drawText(QtCore.QRectF(0, cy + r + 16, w, 14), QtCore.Qt.AlignCenter, self.satir2)


class Kart(QtWidgets.QFrame):
    """Başlık + büyük değer + küçük açıklama."""

    def __init__(self, baslik):
        super().__init__()
        self.setStyleSheet("QFrame{background:#151a21;border-radius:6px;}")
        d = QtWidgets.QVBoxLayout(self)
        d.setContentsMargins(8, 4, 8, 5)
        d.setSpacing(0)
        self.baslik = QtWidgets.QLabel(baslik)
        self.baslik.setStyleSheet("color:#94a3b8;font-size:11px;")
        self.deger = QtWidgets.QLabel("—")
        self.ek = QtWidgets.QLabel("")
        self.ek.setStyleSheet("color:#94a3b8;font-size:10px;")
        for w in (self.baslik, self.deger, self.ek):
            w.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)   # dar ekranda kısalır
            d.addWidget(w)
        self.yaz("—", "", "#e2e8f0")

    def yaz(self, deger, ek, renk="#e2e8f0"):
        self.deger.setText(deger)
        self.deger.setStyleSheet(f"font-size:17px;font-weight:800;font-family:Consolas;color:{renk};")
        self.ek.setText(ek)
        self.setToolTip(f"{self.baslik.text()}: {deger}  {ek}")


class KaymaGostergesi(QtWidgets.QWidget):
    def __init__(self, pencere):
        super().__init__()
        self.p = pencere
        d = QtWidgets.QHBoxLayout(self)
        d.setContentsMargins(0, 0, 0, 0)
        d.setSpacing(8)

        # iki disk: gönderilen step / enkoderin algıladığı
        self.disk_step = Disk("STEP (gönderilen)", "#60a5fa")
        self.disk_enk = Disk("ENKODER (algılanan)", "#fb923c")
        d.addWidget(self.disk_step)
        d.addWidget(self.disk_enk)
        hizli = QtCore.QTimer(self)
        hizli.timeout.connect(self._diskler)
        hizli.start(100)                                 # diskler 10 Hz

        # 2 sütun × 3 satır kart
        g = QtWidgets.QGridLayout()
        g.setSpacing(6)
        self.kart = {}
        for i, (ad, baslik) in enumerate([("fark", "Şu anki fark"), ("son", "Son kaçırma"),
                                          ("sayac", "Adım kaçırma sayacı"), ("derece", "Toplam kaçırılan derece"),
                                          ("oturum", "Bu oturumda kaçırılan"), ("toplam", "Ömür boyunca kaçırılan")]):
            k = Kart(baslik)
            g.addWidget(k, i // 2, i % 2)
            self.kart[ad] = k
        for c in range(2):
            g.setColumnStretch(c, 1)
        d.addLayout(g, 1)

        z = QtCore.QTimer(self)
        z.timeout.connect(self.guncelle)
        z.start(1000)
        self.guncelle()

    def _diskler(self):
        t, a = self.p.son, self.p.ayarlar
        if t is None:
            return
        mikro_tur = a.step_tur                                       # mikroadım / tur (ör. 3200)
        mikro = a.d["mikroadim"]
        step = t.komut                                               # gönderilen (mikroadım)
        enk = t.enkoder * a.step_tur / a.sayim_tur                   # algılanan, mikroadıma çevrilmiş
        aci_s = (step % mikro_tur) / mikro_tur * 360.0
        aci_e = (enk % mikro_tur) / mikro_tur * 360.0
        self.disk_step.ayarla(aci_s, aci_e, f"{step / mikro:.1f} adım", f"{step} mikroadım")
        self.disk_enk.ayarla(aci_e, aci_s, f"{enk / mikro:.1f} adım", f"{t.enkoder} sayım")

    # ------------------------------------------------------------ yardımcılar
    def _adim(self, mikroadim):
        tam = mikroadim / self.p.ayarlar.d["mikroadim"]
        return f"{tam:.2f} adım" if tam < 100 else f"{tam:.0f} adım"

    def _mm(self, mikroadim):
        return f"{self.p.ayarlar.step_den_mm(mikroadim):.2f} mm"

    def _renk(self, mikroadim, tol):
        tam = mikroadim / self.p.ayarlar.d["mikroadim"]
        return YESIL if tam <= tol else (SARI if tam <= getattr(self, "_kritik", 1.0) else KIRMIZI)

    def guncelle(self):
        a, v = self.p.ayarlar, self.p.veri
        from .saglik_modeli import esikler
        tol, self._kritik = esikler(a)[0]["kayma"]
        mikro, derece_adim = a.d["mikroadim"], 360.0 / a.d["tam_adim"]

        # 1) şu anki fark — sağlık panelindeki "Adım kaçırma" ile aynı ölçüm (son duruştaki step − enkoder)
        t = self.p.son
        k = v.anlik_fark()
        if t is None:
            self.kart["fark"].yaz("—", "bağlı değil")
        else:
            hareket = t.var("HAREKET") or t.v_enkoder != 0
            self.kart["fark"].yaz(self._adim(k), f"{k / mikro * derece_adim:.2f}° · {self._mm(k)}"
                                  + (" · son duruş" if hareket else f" · tolerans {tol:.2f}"), self._renk(k, tol))

        # 2) son kaçırma
        olaylar = list(v.kayma_olaylari)
        if olaylar:
            z, adet = olaylar[-1]
            self.kart["son"].yaz(self._adim(adet), f"saat {datetime.fromtimestamp(z):%H:%M:%S} · "
                                 f"{adet / mikro * derece_adim:.2f}°", self._renk(adet, tol))
        else:
            self.kart["son"].yaz("yok", "bu oturumda kaçırma olmadı", YESIL)

        # 3) sayaç, 4) derece, 5) oturum, 6) ömür
        o = v.omur
        top = sum(x for _, x in olaylar)
        self.kart["sayac"].yaz(f"{len(olaylar)} olay", f"ömür boyunca {o['kayma_olayi']} olay",
                               YESIL if not olaylar else SARI)
        self.kart["derece"].yaz(f"{top / mikro * derece_adim:.2f}°",
                                f"bu oturum · ömür boyunca {o['kayip_adim'] / mikro * derece_adim:.0f}°")
        self.kart["oturum"].yaz(self._adim(top), f"{self._mm(top)} · {top:.0f} mikroadım")
        self.kart["toplam"].yaz(self._adim(o["kayip_adim"]), f"{self._mm(o['kayip_adim'])} · {o['kayip_adim']} mikroadım")
