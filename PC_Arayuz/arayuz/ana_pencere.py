"""
ana_pencere.py — Ana pencere: panel yerleşimi, kartla haberleşme, acil durdurma.

  ┌───────────────────────────── 1 · GENEL KONTROL VE BAĞLANTI ─────────────────────────────┐
  ├──────────────┬───────────────────────────────────────────────────────┬──────────────────┤
  │ 2 · 3B MODEL │ 5 · SİNYAL TÜRÜ VE PARAMETRELER                       │ 6 · BİLEŞEN      │
  ├──────────────┤───────────────────────────────────────────────────────┤     ÖMRÜ         │
  │ 3 · KALİB.   │ 7 · SİNYAL VE SİSTEM YANITI (konum | konum hata /     │                  │
  ├──────────────┤                              hız   | hız hata)       │                  │
  │ 4 · SAĞLIK   ├───────────────────────────────────────────────────────┴──────────────────┤
  │    PUANI     │ 8 · SAĞLIK ANALİZİ · MODEL EĞİTİMİ · RAPORLAMA                           │
  └──────────────┴──────────────────────────────────────────────────────────────────────────┘

Acil durdurma: hareket anında durur ve KİLİT devreye girer. Kilit açıkken hiçbir hareket komutu
gönderilmez; yeniden çalıştırmak için "Kilidi kaldır" ile bilinçli onay gerekir.
Açık / kapalı çevrim seçimi bu arayüzde yoktur (kart varsayılan modda çalışır).
"""
import os
import time

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from . import saglik_modeli as sm
from . import sinyal_kontrol as sk
from .ayarlar import Ayarlar, VERI_KLASORU
from .ayarlar_penceresi import AyarlarPenceresi
from .baglanti import SIMULATOR, SeriBaglanti, SimBaglanti, port_listesi, satir_coz
from .ortak import GRI, KIRMIZI, MAVI, SARI, YESIL, Panel, buton
from .panel_analiz import MODEL_DOSYASI, AnalizPaneli
from .panel_grafik import GrafikPaneli
from .panel_kalibrasyon import KalibrasyonPaneli
from .panel_omur import OmurPaneli
from .panel_saglik import SaglikPaneli
from .panel_sinyal import SinyalPaneli
from .sirali_islem import SiraliIslem
from .veri_kaydi import VeriKaydi

HAREKET_KOMUTLARI = ("EN 1", "JOG", "MOVE", "MOVR", "SIG", "HOME")


class AnaPencere(QtWidgets.QMainWindow):
    telemetri_geldi = QtCore.Signal(object)
    olay_geldi = QtCore.Signal(str, int)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Kızaklı Step Motor — Kontrol ve Sağlık İzleme")
        os.makedirs(VERI_KLASORU, exist_ok=True)
        self.ayarlar = Ayarlar()
        self.veri = VeriKaydi(self.ayarlar, VERI_KLASORU)
        self.model = sm.model_oku(MODEL_DOSYASI)
        self.baglanti = None
        self.son = None
        self.saglik_sonucu = None
        self.kilitli = False                       # acil durdurma kilidi
        self._ilk_telemetri = False
        self._bekleyen_sinyal = None               # sıfıra varınca başlatılacak konum sinyali
        self._sinyal_zamani = 0.0
        self.islem = SiraliIslem()
        self.olay_geldi.connect(self.islem.olay_geldi)

        self._yerlesim()
        for zaman, is_ in ((5, self._oku), (300, lambda: self.gonder("PING")), (100, self._ikizi_guncelle)):
            z = QtCore.QTimer(self)
            z.timeout.connect(is_)
            z.start(zaman)
        for tus in ("Escape", "F12"):
            k = QtGui.QShortcut(QtGui.QKeySequence(tus), self)
            k.setContext(Qt.ApplicationShortcut)
            k.activated.connect(self.acil_stop)

    # ================================================================ yerleşim
    def _yerlesim(self):
        kok = QtWidgets.QWidget()
        self.setCentralWidget(kok)
        dikey = QtWidgets.QVBoxLayout(kok)
        dikey.setContentsMargins(6, 6, 6, 4)
        dikey.setSpacing(6)
        self.uyari = QtWidgets.QLabel("")
        self.uyari.setAlignment(Qt.AlignCenter)
        self.uyari.setVisible(False)
        dikey.addWidget(self._panel1())
        dikey.addWidget(self.uyari)

        # sol sütun: 2 → 3 → 4
        sol = QtWidgets.QSplitter(Qt.Vertical)
        p2 = Panel(2, "3B SİSTEM GÖRÜNÜMÜ")
        try:
            if os.environ.get("KIZAK_3B_KAPALI"):
                raise RuntimeError("3B görünüm kapalı")
            from .dijital_ikiz import Twin3D
            self.ikiz = Twin3D(self.ayarlar["kalibrasyon"].get("uc_mm", 200.0))
            p2.govde.addWidget(self.ikiz, 1)
        except Exception as hata:
            self.ikiz = None
            p2.govde.addWidget(QtWidgets.QLabel(f"3B görünüm açılamadı: {hata}"), 1)
        p2.setMinimumHeight(160)
        self.kalibrasyon = KalibrasyonPaneli(self)
        self.saglik = SaglikPaneli(self)
        for w in (p2, self.kalibrasyon, self.saglik):
            sol.addWidget(w)
        sol.setSizes([250, 240, 330])
        sol.setMinimumWidth(360)

        # orta sütun: 5 → 7 ; sağ sütun: 6 ; altta: 8
        self.sinyal = SinyalPaneli(self)
        self.grafik = GrafikPaneli(self)
        self.omur = OmurPaneli(self)
        self.analiz = AnalizPaneli(self)
        orta = QtWidgets.QVBoxLayout()
        orta.setSpacing(6)
        orta.addWidget(self.sinyal)
        orta.addWidget(self.grafik, 1)
        ust = QtWidgets.QHBoxLayout()
        ust.setSpacing(6)
        ust.addLayout(orta, 1)
        self.omur.setFixedWidth(230)
        ust.addWidget(self.omur)
        ust_w = QtWidgets.QWidget()
        ust_w.setLayout(ust)
        ust.setContentsMargins(0, 0, 0, 0)
        sag = QtWidgets.QSplitter(Qt.Vertical)
        sag.addWidget(ust_w)
        sag.addWidget(self.analiz)
        sag.setSizes([620, 230])

        govde = QtWidgets.QSplitter(Qt.Horizontal)
        govde.addWidget(sol)
        govde.addWidget(sag)
        govde.setSizes([380, 1150])
        dikey.addWidget(govde, 1)

        self.durum_cubugu = self.statusBar()
        self.gunluk = QtWidgets.QPlainTextEdit()
        self.gunluk.setReadOnly(True)
        self.gunluk.setMaximumBlockCount(3000)
        b = QtWidgets.QPushButton("Günlük")
        b.clicked.connect(self._gunlugu_goster)
        self.durum_cubugu.addPermanentWidget(b)

    def _panel1(self):
        p = QtWidgets.QFrame()
        p.setObjectName("p1")
        p.setStyleSheet("#p1{background:#1c222b;border:1px solid #2f3a48;border-radius:6px;}")
        y = QtWidgets.QHBoxLayout(p)
        y.setContentsMargins(8, 6, 8, 6)
        baslik = QtWidgets.QLabel("GENEL KONTROL")
        baslik.setStyleSheet("font-size:12px;font-weight:700;color:#cbd5e1;")
        self.port_kutusu = QtWidgets.QComboBox()
        self.port_kutusu.setMinimumWidth(170)
        self.port_kutusu.addItems(port_listesi())
        self.baglan_butonu = buton("Bağlan", MAVI, 34)
        self.baglan_butonu.clicked.connect(self.baglan_kes)
        yenile = buton("↻ Yenile", None, 34)
        yenile.clicked.connect(self._portlari_yenile)
        ayar = buton("⚙ Ayarlar", None, 34)
        ayar.clicked.connect(self._ayarlari_ac)
        self.baglanti_yazisi = QtWidgets.QLabel("Bağlı değil")
        self.baglanti_yazisi.setStyleSheet(f"color:{GRI};font-weight:700;")

        self.kilit_yazisi = QtWidgets.QLabel("KİLİT: AÇIK DEĞİL")
        self.kilit_butonu = buton("🔓 Kilidi kaldır", None, 34)
        self.kilit_butonu.clicked.connect(self._kilidi_kaldir)
        estop = QtWidgets.QPushButton("⛔  ACİL DURDUR")
        estop.setMinimumSize(170, 48)
        estop.setStyleSheet(f"QPushButton{{background:{KIRMIZI};color:white;font-size:17px;font-weight:800;"
                            f"border-radius:8px;border:3px solid #7f1d1d;}}QPushButton:pressed{{background:#991b1b;}}")
        estop.setToolTip("Esc veya F12 tuşu da acil durdurur")
        estop.clicked.connect(self.acil_stop)

        for w in (baslik, QtWidgets.QLabel("Port"), self.port_kutusu, self.baglan_butonu, yenile, ayar,
                  self.baglanti_yazisi):
            y.addWidget(w)
        y.addStretch(1)
        y.addWidget(self.kilit_yazisi)
        y.addWidget(self.kilit_butonu)
        y.addWidget(estop)
        self._kilit_goster()
        return p

    # ================================================================ bağlantı
    def _portlari_yenile(self):
        secili = self.port_kutusu.currentText()
        self.port_kutusu.clear()
        self.port_kutusu.addItems(port_listesi())
        i = self.port_kutusu.findText(secili)
        if i >= 0:
            self.port_kutusu.setCurrentIndex(i)
        self.mesaj(f"Portlar yenilendi: {self.port_kutusu.count() - 1} seri port bulundu")

    def baglan_kes(self):
        if self.baglanti:
            self.islem.durdur()
            self.gonder("STOP")
            self.baglanti.gonder("EN 0")
            self.baglanti.kapat()
            self.baglanti = None
            self.baglan_butonu.setText("Bağlan")
            self.baglanti_yazisi.setText("Bağlı değil")
            self.baglanti_yazisi.setStyleSheet(f"color:{GRI};font-weight:700;")
            self.mesaj("Bağlantı kesildi")
            return
        port = self.port_kutusu.currentText()
        try:
            self.baglanti = SimBaglanti() if port == SIMULATOR else SeriBaglanti(port)
        except Exception as hata:
            QtWidgets.QMessageBox.critical(self, "Bağlantı hatası", str(hata))
            return
        self.veri.grafik.temizle()
        self._ilk_telemetri = True
        self.baglan_butonu.setText("Bağlantıyı kes")
        if port == SIMULATOR:
            self.baglanti_yazisi.setText("● SİMÜLATÖR — veriler gerçek değil")
            self.baglanti_yazisi.setStyleSheet(f"color:{SARI};font-weight:800;")
        else:
            self.baglanti_yazisi.setText(f"● Bağlı: {self.baglanti.ad}")
            self.baglanti_yazisi.setStyleSheet(f"color:{YESIL};font-weight:800;")
        for komut in self.ayarlar.kart_komutlari():
            self.gonder(komut)
        self.mesaj(f"Bağlandı: {self.baglanti.ad}", YESIL)

    def gonder(self, komut):
        if not self.baglanti:
            return False
        if self.kilitli and komut.startswith(HAREKET_KOMUTLARI):
            self.mesaj("Acil durdurma kilidi devrede: hareket komutu gönderilmedi.", KIRMIZI)
            return False
        try:
            self.baglanti.gonder(komut)
        except Exception as hata:
            self.mesaj(f"Gönderme hatası: {hata}", KIRMIZI)
            return False
        if komut != "PING" and not komut.startswith("SET"):
            self.gunluk.appendPlainText(f"> {komut}")
        return True

    def _oku(self):
        if not self.baglanti:
            return
        try:
            satirlar = self.baglanti.satirlari_oku()
        except Exception as hata:
            self.mesaj(f"Bağlantı koptu: {hata}", KIRMIZI)
            self.baglanti = None
            self.baglan_butonu.setText("Bağlan")
            self.baglanti_yazisi.setText("Bağlantı koptu")
            self.baglanti_yazisi.setStyleSheet(f"color:{KIRMIZI};font-weight:800;")
            return
        for satir in satirlar:
            tur, veri = satir_coz(satir)
            if tur == "T":
                self.son = veri
                self.veri.isle(veri)
                self._konum_esitle(veri)
                if veri.mod == 0 and time.time() - self._sinyal_zamani > 0.5:   # eski satırlar silmesin
                    self.veri.aktif_sinyal = None
                if self._ilk_telemetri:                   # bağlanınca kart zaten acil durdurmadaysa kilitle
                    self._ilk_telemetri = False
                    if veri.var("ESTOP"):
                        self._kilitle()
                    if veri.var("HOMED"):                 # kart zaten referanslıysa kayıtlı kilidi kur
                        self.kalibrasyon.kilidi_kur()
                self.telemetri_geldi.emit(veri)
            elif tur == "EV":
                self._olay(*veri)
            elif satir != "PONG" and not satir.startswith("OK SET"):
                self.gunluk.appendPlainText(f"< {satir}")

    def _olay(self, ad, sayi):
        aciklama = {"DONE": "Hedefe varıldı", "STALL": "Adım kaçırma algılandı", "LIMIT": "Limit anahtarı",
                    "HOMED": "Referans tamamlandı", "HOMEFAIL": "Referans başarısız", "SIGEND": "Sinyal tamamlandı",
                    "WDOG": "PC iletişimi kesildi, motor durdu", "ESTOP": "ACİL DURDURMA"}
        if ad == "STALL":
            self.veri.kayma_olayi()
        if ad == "DONE" and self._bekleyen_sinyal:          # sıfır noktasına varıldı → sinyali başlat
            p, self._bekleyen_sinyal = self._bekleyen_sinyal, None
            self._sinyali_gonder(p)
        elif ad in ("ESTOP", "LIMIT", "WDOG"):
            self._bekleyen_sinyal = None
        if ad in ("SIGEND", "ESTOP", "WDOG", "LIMIT"):
            self.veri.aktif_sinyal = None
        if ad == "SIGEND" and sayi == 2:
            self.mesaj("Kızak çalışma aralığının ucuna geldi; sinyal durduruldu.", SARI)
        elif ad in aciklama:
            renk = KIRMIZI if ad in ("ESTOP", "HOMEFAIL", "WDOG") else (SARI if ad in ("STALL", "LIMIT") else None)
            self.mesaj(aciklama[ad], renk)
        if ad == "ESTOP":
            self._kilitle()
        self.olay_geldi.emit(ad, sayi)

    # ================================================================ hareket
    def surucuyu_ac(self):
        if self.kilitli:
            QtWidgets.QMessageBox.warning(self, "Acil durdurma", "Acil durdurma kilidi devrede. Önce kilidi kaldırın.")
            return False
        if not self.baglanti:
            QtWidgets.QMessageBox.warning(self, "Bağlantı", "Önce karta bağlanın.")
            return False
        if not (self.son and self.son.var("SURUCU")):
            self.gonder("EN 1")
        return True

    def besleme_v(self):
        """INA219'un ölçtüğü motor besleme gerilimi (V); ölçüm yoksa None."""
        return self.son.gerilim_mV / 1000 if self.son and self.son.gerilim_mV > 3000 else None

    def _konum_esitle(self, t):
        """Adım kaçırılınca motorun step sayacı gerçek konumdan (enkoder) kopar. Kaçırma kaydedildikten sonra,
        motor boştayken sayaç enkodere eşitlenir (SYNC): konum, yazılım kilidi ve sağlık puanı doğru değere döner."""
        if t.mod != 0 or t.var("HAREKET") or t.v_enkoder != 0 or not self.veri.esitle_gerek:
            return
        simdi = time.time()
        if simdi - getattr(self, "_son_esitleme", 0) > 1.0:
            self._son_esitleme = simdi
            self.gonder("SYNC")

    def sinyal_baslat(self, p, sessiz=False):
        hata, uyari = sk.dogrula(p, self.ayarlar, self.konum_mm())
        if hata:
            if not sessiz:
                QtWidgets.QMessageBox.warning(self, "Sinyal", "\n\n".join(hata))
            self.mesaj("Sinyal reddedildi: " + hata[0], KIRMIZI)
            return False
        if sessiz and (self.kilitli or not self.baglanti):
            return False
        if not sessiz and not self.surucuyu_ac():
            return False
        if sessiz and not (self.son and self.son.var("SURUCU")):
            self.gonder("EN 1")
        self.gonder(f"SET vmax {self.ayarlar.mm_den_step(self.ayarlar.calisma_maks_hiz):.1f}")   # ⚙ maks hız
        esik = 0.05 if p.get("sifirdan") else 0.5
        if (p["alan"] == 0 or p.get("sifirdan")) and abs(self.konum_mm()) > esik:
            # konum sinyali sıfır noktası etrafındadır / "sıfırdan başla" seçili:
            # önce sıfır noktasına git, varınca (DONE) sinyali başlat
            self._bekleyen_sinyal = p
            self.gonder(f"MOVE {self.ayarlar.mm_den_step(self.ayarlar.makine_mm(0.0)):.0f}")
            self.mesaj("Kızak sıfır noktasına gidiyor; varınca sinyal başlayacak.")
            return True
        return self._sinyali_gonder(p)

    def _sinyali_gonder(self, p):
        if self.gonder(sk.komut(p, self.ayarlar)):
            self.veri.aktif_sinyal = {k: p[k] for k in ("tur", "alan", "genlik", "frekans", "tekrar")}
            self._sinyal_zamani = self.veri.sinyal_baslangic = time.time()
            return True
        return False

    def sinyal_durdur(self):
        self._bekleyen_sinyal = None
        self.gonder("STOP")
        self.veri.aktif_sinyal = None

    # ================================================================ acil durdurma ve kilit
    def acil_stop(self):
        if self.baglanti:
            self.baglanti.gonder("ESTOP")             # kilitten bağımsız, doğrudan
        self.islem.durdur()
        if self.analiz.calisan:
            self.analiz.calisan = None
        self._kilitle()

    def _kilitle(self):
        self.kilitli = True
        self.veri.aktif_sinyal = None
        self._kilit_goster()

    def _kilidi_kaldir(self):
        if not self.kilitli:
            return
        cevap = QtWidgets.QMessageBox.question(
            self, "Acil durdurma kilidi",
            "Kilidi kaldırmadan önce:\n\n• Kızağın ve çevresinin güvenli olduğunu,\n• Durdurma nedeninin giderildiğini\n\n"
            "kontrol ettiniz mi? Kilit kaldırılınca sistem yeniden hareket komutu kabul eder.")
        if cevap != QtWidgets.QMessageBox.Yes:
            return
        if self.baglanti:
            self.baglanti.gonder("RESET")
        self.kilitli = False
        self._kilit_goster()
        self.mesaj("Acil durdurma kilidi kaldırıldı", YESIL)

    def _kilit_goster(self):
        if self.kilitli:
            self.kilit_yazisi.setText("🔒 KİLİTLİ")
            self.kilit_yazisi.setStyleSheet(f"background:{KIRMIZI};color:white;font-weight:800;padding:6px 10px;border-radius:4px;")
            self.kilit_butonu.setEnabled(True)
            self.uyari.setText("⛔  ACİL DURDURMA — tüm hareket komutları kilitli. Güvenliği kontrol edip 'Kilidi kaldır'a basın.")
            self.uyari.setStyleSheet(f"background:{KIRMIZI};color:white;font-size:15px;font-weight:800;padding:6px;")
            self.uyari.setVisible(True)
        else:
            self.kilit_yazisi.setText("🔓 Kilit yok")
            self.kilit_yazisi.setStyleSheet(f"color:{GRI};font-weight:700;padding:6px 10px;")
            self.kilit_butonu.setEnabled(False)
            self.uyari.setVisible(False)

    # ================================================================ yardımcılar
    def _ayarlari_ac(self):
        if AyarlarPenceresi(self.ayarlar, self).exec():
            self.ayarlar.kaydet()
            for komut in self.ayarlar.kart_komutlari():
                self.gonder(komut)
            self.mesaj("Ayarlar kaydedildi ve karta gönderildi", YESIL)

    def konum_mm(self):
        """Kullanıcı koordinatında (sıfır noktasına göre) gerçek konum."""
        return self.ayarlar.kullanici_mm(self.ayarlar.sayim_dan_mm(self.son.enkoder)) if self.son else 0.0

    def mesaj(self, yazi, renk=None):
        self.durum_cubugu.showMessage(yazi, 8000)
        self.durum_cubugu.setStyleSheet(f"color:{renk};font-weight:600;" if renk else "")
        self.gunluk.appendPlainText(f"• {yazi}")

    def _gunlugu_goster(self):
        d = QtWidgets.QDialog(self)
        d.setWindowTitle("Günlük")
        d.resize(720, 500)
        k = QtWidgets.QVBoxLayout(d)
        metin = QtWidgets.QPlainTextEdit(self.gunluk.toPlainText())
        metin.setReadOnly(True)
        k.addWidget(metin)
        d.exec()

    def _ikizi_guncelle(self):
        t = self.son
        if t is None or self.ikiz is None:
            return
        a = self.ayarlar
        self.ikiz.durum_guncelle(a.sayim_dan_mm(t.enkoder), a.step_den_mm(t.komut), t.enkoder / a.sayim_tur * 360.0,
                                 t.var("LMIN"), a.sayim_dan_mm(t.v_enkoder), a.sifir_mm)

    def closeEvent(self, olay):
        self.islem.durdur()
        self.veri.kapat()
        self.ayarlar.kaydet()
        if self.baglanti:
            self.baglanti.gonder("STOP")
            self.baglanti.gonder("EN 0")
            self.baglanti.kapat()
        super().closeEvent(olay)
