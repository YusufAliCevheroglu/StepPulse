"""
panel_analiz.py — 8 · SAĞLIK ANALİZİ, MODEL EĞİTİMİ VE RAPORLAMA

  A  Maksimum dayanım parametreleri → sağlık değerlendirmesi (panel 4) ve test güvenliği kullanır
  B  Sağlık testi   : seçilen süre boyunca sabit sinyal listesi → kayıt → dönem analizi → sonuç
  C  Model eğitimi  : seçilen süre boyunca rastgele sinyaller → kayıt → model (en küçük kareler)
  D  PDF rapor      : son 1 dk … 1 saatin gerçek kayıtlarından teknik sağlık raporu
Sağlık testi ve model eğitimi ayrı işlemlerdir; aynı anda yalnız biri çalışır.
"""
import csv
import json
import os
import shutil
import time
from datetime import datetime

import numpy as np

from PySide6 import QtCore, QtWidgets

from . import pdf_rapor, rutinler
from . import karakteristik as kr
from . import saglik_modeli as sm
from .ayarlar import VERI_KLASORU
from .kayma_gostergesi import KaymaGostergesi
from .ortak import KIRMIZI, MAVI, SARI, YESIL, Panel, buton, durum_rengi, kutu, sayi_kutusu
from .sinyal_kontrol import AD as SINYAL_ADLARI

SURELER = [("1 dakika", 1), ("5 dakika", 5), ("10 dakika", 10), ("15 dakika", 15), ("30 dakika", 30), ("1 saat", 60)]
MODEL_DOSYASI = os.path.join(VERI_KLASORU, "saglik_modeli.json")


def sure_kutusu():
    k = QtWidgets.QComboBox()
    k.addItems([s for s, _ in SURELER])
    return k


class AnalizPaneli(Panel):
    def __init__(self, pencere):
        super().__init__(8, "SAĞLIK ANALİZİ · MODEL EĞİTİMİ · RAPORLAMA")
        self.p = pencere
        self.calisan = None            # "test" / "egitim"
        self.baslangic = None
        self.son_test = None           # (satırlar, analiz, kaymalar)
        yatay = QtWidgets.QHBoxLayout()
        self.kayma = KaymaGostergesi(pencere)
        yatay.addWidget(kutu("A · Adım kaçırma", self._sar(self.kayma)), 6)
        yatay.addWidget(self._test(), 2)
        yatay.addWidget(self._egitim(), 2)
        yatay.addWidget(self._rapor(), 2)
        for etiket in (self.test_sonuc, self.egitim_sonuc, self.rapor_sonuc):
            etiket.setMinimumWidth(120)
            etiket.setStyleSheet("font-size:11px;")
        self.govde.addLayout(yatay)
        pencere.islem.bitti.connect(self._islem_bitti)
        self._model_yazisi()

    @staticmethod
    def _sar(w):
        d = QtWidgets.QVBoxLayout()
        d.setContentsMargins(0, 0, 0, 0)
        d.addWidget(w)
        return d

    # ============================================================ B — sağlık testi
    def _test(self):
        d = QtWidgets.QVBoxLayout()
        self.test_sure = sure_kutusu()
        s = QtWidgets.QHBoxLayout()
        self.test_bas = buton("Başlat", MAVI, 30)
        self.test_dur = buton("Durdur", None, 30)
        self.test_bas.clicked.connect(lambda: self._baslat("test"))
        self.test_dur.clicked.connect(self._durdur)
        d.addWidget(self.test_sure)
        s.addWidget(self.test_bas)
        s.addWidget(self.test_dur)
        d.addLayout(s)
        self.test_ilerleme = QtWidgets.QProgressBar()
        d.addWidget(self.test_ilerleme)
        self.test_sonuc = QtWidgets.QLabel("Test yapılmadı.")
        self.test_sonuc.setWordWrap(True)
        d.addWidget(self.test_sonuc)
        ayr = QtWidgets.QPushButton("Ayrıntı")
        ayr.clicked.connect(self._test_ayrinti)
        d.addWidget(ayr)
        return kutu("B · Sağlık testi", d)

    # ============================================================ C — model eğitimi
    def _egitim(self):
        d = QtWidgets.QVBoxLayout()
        self.egitim_sure = sure_kutusu()
        s = QtWidgets.QHBoxLayout()
        self.egitim_bas = buton("Başlat", MAVI, 30)
        self.egitim_dur = buton("Durdur", None, 30)
        self.egitim_bas.clicked.connect(lambda: self._baslat("egitim"))
        self.egitim_dur.clicked.connect(self._durdur)
        d.addWidget(self.egitim_sure)
        s.addWidget(self.egitim_bas)
        s.addWidget(self.egitim_dur)
        d.addLayout(s)
        self.egitim_ilerleme = QtWidgets.QProgressBar()
        d.addWidget(self.egitim_ilerleme)
        self.egitim_sonuc = QtWidgets.QLabel()
        self.egitim_sonuc.setWordWrap(True)
        d.addWidget(self.egitim_sonuc)
        self.canli_model = QtWidgets.QLabel("")                    # modelin anlık tahminleri
        self.canli_model.setWordWrap(True)
        self.canli_model.setStyleSheet("color:#cbd5e1;font-size:11px;")
        d.addWidget(self.canli_model)
        z = QtCore.QTimer(self)
        z.timeout.connect(self._canli_model_yaz)
        z.start(1000)
        ayr = QtWidgets.QPushButton("Ayrıntı")
        ayr.clicked.connect(self._model_ayrinti)
        sifirla = QtWidgets.QPushButton("Veriyi sıfırla")
        sifirla.setToolTip("Biriken eğitim kayıtlarını ve modeli arşive taşır (silinmez); sonraki eğitim sıfırdan başlar.\n"
                           "Motor değiştirildiğinde, bakım/yağlama sonrası veya ayar (Vref) değişince kullanılır.")
        sifirla.clicked.connect(self._egitim_sifirla)
        a = QtWidgets.QHBoxLayout()
        a.addWidget(ayr)
        a.addWidget(sifirla)
        d.addLayout(a)
        return kutu("C · Model eğitimi", d)

    def _egitim_sifirla(self):
        klasor = os.path.join(VERI_KLASORU, "egitim")
        dosyalar = [f for f in os.listdir(klasor) if f.endswith(".csv")] if os.path.isdir(klasor) else []
        if QtWidgets.QMessageBox.question(
                self, "Eğitim verisi",
                f"{len(dosyalar)} eğitim kaydı ve mevcut model arşive taşınsın mı?\n"
                "Dosyalar silinmez (veri/egitim/arsiv_…), sonraki eğitim sıfırdan başlar.") != QtWidgets.QMessageBox.Yes:
            return
        arsiv = os.path.join(klasor, f"arsiv_{datetime.now():%Y%m%d_%H%M%S}")
        os.makedirs(arsiv, exist_ok=True)
        for f in dosyalar:
            shutil.move(os.path.join(klasor, f), os.path.join(arsiv, f))
        if os.path.exists(MODEL_DOSYASI):
            shutil.move(MODEL_DOSYASI, os.path.join(arsiv, "saglik_modeli.json"))
        self.p.model = None
        self._model_yazisi()
        self.p.mesaj(f"Eğitim verisi arşivlendi: {arsiv}", SARI)

    # ============================================================ D — PDF rapor
    def _rapor(self):
        d = QtWidgets.QVBoxLayout()
        self.rapor_sure = sure_kutusu()
        self.rapor_sure.setToolTip("Son seçilen sürenin gerçek kayıtlarından grafikli teknik sağlık raporu")
        d.addWidget(self.rapor_sure)
        b = buton("PDF oluştur…", YESIL, 30)
        b.clicked.connect(self._pdf)
        d.addWidget(b)
        self.rapor_sonuc = QtWidgets.QLabel("")
        self.rapor_sonuc.setWordWrap(True)
        d.addWidget(self.rapor_sonuc)
        d.addStretch(1)
        return kutu("D · PDF rapor", d)

    # ============================================================ işlemler
    def _baslat(self, tur):
        if self.p.islem.calisiyor:
            QtWidgets.QMessageBox.warning(self, "Analiz", "Başka bir işlem sürüyor. Önce onu durdurun.")
            return
        t = self.p.son
        if not (self.p.baglanti and t and t.var("HOMED") and self.p.ayarlar["kalibrasyon"].get("maks_mm")):
            QtWidgets.QMessageBox.warning(self, "Analiz", "Önce karta bağlanın; Kalibrasyon panelinden Referansa Git, "
                                          "İleri Ucu Kaydet ve Kalibrasyonu Kaydet işlemlerini yapın.")
            return
        if not self.p.surucuyu_ac():
            return
        kutu_ = self.test_sure if tur == "test" else self.egitim_sure
        dk = SURELER[kutu_.currentIndex()][1]
        self.calisan, self.baslangic = tur, time.time()
        ilerleme = self.test_ilerleme if tur == "test" else self.egitim_ilerleme
        def yaz(yuzde, yazi):
            ilerleme.setValue(int(yuzde))
            ilerleme.setFormat(yazi)
        uretec = rutinler.saglik_testi if tur == "test" else rutinler.egitim
        self.p.islem.baslat(uretec(self.p, dk, yaz))
        self.p.mesaj(f"{'Sağlık testi' if tur == 'test' else 'Model eğitimi'} başladı ({dk} dk)", MAVI)

    def _durdur(self):
        if self.calisan:
            self.p.islem.durdur()
            self.p.sinyal_durdur()
            self._islem_bitti()

    def _islem_bitti(self):
        tur, self.calisan = self.calisan, None
        if tur is None:
            return
        bas, bit = self.baslangic, time.time()
        v = self.p.veri.satirlar_arasi(bas, bit)
        if len(v) < 50:
            QtWidgets.QMessageBox.information(self, "Analiz", "Kayıt çok kısa; sonuç üretilemedi.")
            return
        os.makedirs(os.path.join(VERI_KLASORU, "testler"), exist_ok=True)
        if tur == "test":
            kayma = self.p.veri.kaymalar_arasi(bas, bit)
            a = sm.donem_analizi(v, kayma, self.p.ayarlar["sinirlar"], self.p.ayarlar["olcutler"], self.p.model, SINYAL_ADLARI, self.p.ayarlar)
            self.son_test = (v, a, kayma)
            ad = os.path.join(VERI_KLASORU, "testler", f"saglik_testi_{datetime.now():%Y%m%d_%H%M%S}")
            self._csv(ad + ".csv", v)
            with open(ad + ".json", "w", encoding="utf-8") as f:
                json.dump({"puan": a["puan"], "seviye": a["seviye"], "sure_s": a["sure_s"], "yorumlar": a["yorumlar"],
                           "karsilastirma": a["karsilastirma"]}, f, indent=2, ensure_ascii=False, default=str)
            self.test_sonuc.setText(f"<b style='color:{durum_rengi(a['seviye'])}'>{a['puan']:.0f}/100 — {a['seviye']}</b> "
                                    f"({a['sure_s'] / 60:.1f} dk, {len(a['tepkiler'])} sinyal)<br>{a['genel']}")
        else:
            klasor = os.path.join(VERI_KLASORU, "egitim")
            ad = os.path.join(klasor, f"egitim_{datetime.now():%Y%m%d_%H%M%S}")
            self._csv(ad + ".csv", v)
            olaylar = self.p.veri.kaymalar_arasi(bas, bit)          # adım kaçırmalar da eğitim verisinin parçası
            with open(ad + "_kayma.json", "w", encoding="utf-8") as f:
                json.dump(olaylar, f)
            kayitlar = kr.egitim_kayitlari(klasor)                 # birikimli: tüm eğitim kayıtları birlikte
            toplam_dk = sum(float(k[0][-1, 0] - k[0][0, 0]) for k in kayitlar) / 60
            try:
                model = sm.egit(np.vstack([k[0] for k in kayitlar]), toplam_dk, len(kayitlar))
                model.update(kr.genislet(kayitlar, self.p.ayarlar))   # sıcaklıklı akım, tutma, ısınma, risk
                kr.gecmise_ekle(VERI_KLASORU, (v, olaylar), self.p.ayarlar)   # bu oturumun özeti → eğilim
            except Exception as hata:
                self.egitim_sonuc.setText(f"<span style='color:{KIRMIZI}'>Model eğitilemedi: {hata}</span>")
                return
            sm.model_yaz(MODEL_DOSYASI, model)
            self.p.model = model
            self._model_yazisi()
            self.p.mesaj("Sağlık modeli eğitildi", YESIL)

    @staticmethod
    def _csv(yol, v):
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        with open(yol, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(sm.SUTUNLAR)
            w.writerows([[f"{x:.4f}" for x in r] for r in v])

    # ============================================================ sonuçlar
    def _model_yazisi(self):
        m = self.p.model
        if not m:
            self.egitim_sonuc.setText(f"<span style='color:{SARI}'>Model eğitilmedi.</span>")
            return
        ek = []
        if "akim" in m:
            ek.append(f"akım R² {m['akim']['r2']:.2f}")
        i = m.get("isinma") or {}
        if "tau_dk" in i:
            ek.append(f"ısınma τ {i['tau_dk']:.0f} dk")
        if m.get("risk"):
            ek.append(f"kaçırma: {m['risk']['olay']}/{m['risk']['bolum']} hareket")
        if m["sure_dk"] >= sm.MODEL_EN_AZ_DK:
            ek.append(f"<span style='color:{YESIL}'>puanda etkin</span>")
        else:
            ek.append(f"<span style='color:{SARI}'>puana {sm.MODEL_EN_AZ_DK - m['sure_dk']:.0f} dk sonra katılır</span>")
        self.egitim_sonuc.setText(f"<b style='color:{YESIL}'>Eğitildi</b> {m['tarih']} · {m.get('dosya', 1)} kayıt, "
                                  f"toplam {m['sure_dk']} dk · " + " · ".join(ek))

    def _canli_model_yaz(self):
        """Modelin şu anki koşul için beklentisi ile ölçülen değerin karşılaştırması."""
        m = self.p.model
        v = self.p.veri.son_satirlar(10)
        if not m or len(v) < 20:
            self.canli_model.setText("")
            return
        S = sm.S
        parca = []
        bek, _ = kr.beklenen_akim(m, v[-20:])
        if bek is not None:
            parca.append(f"akım {np.mean(v[-20:, S['akim']]):.2f} / beklenen {bek:.2f} A")
        T = v[-1, S["sicaklik"]]
        Tss = kr.beklenen_sicaklik(m, (m.get("isinma") or {}).get("T_ortam", T),
                                   float(np.mean(v[:, S["gerilim"]] * v[:, S["akim"]])))
        if Tss is not None and T > 0:
            parca.append(f"sıcaklık {T:.0f} / kararlı ≈ {Tss:.0f} °C")
        risk = kr.kayma_riski(m, v)
        if risk is not None:
            parca.append(f"kaçırma riski %{100 * risk:.0f}")
        self.canli_model.setText("<b>Model şu an:</b> " + " · ".join(parca) if parca else "")

    def _goster(self, baslik, metin):
        d = QtWidgets.QMessageBox(self)
        d.setWindowTitle(baslik)
        d.setText(metin)
        d.exec()

    def _test_ayrinti(self):
        if not self.son_test:
            self._goster("Sağlık testi", "Henüz test yapılmadı.")
            return
        a = self.son_test[1]
        satirlar = [f"<b>Puan: {a['puan']:.0f}/100 — {a['seviye']}</b>", a["genel"], "<br><b>Sınırlarla karşılaştırma</b>"]
        satirlar += [f"{k[0]}: {k[1]:.3g} {k[3]} / {k[2]:g} {k[3]} — {k[5]}" for k in a["karsilastirma"]]
        satirlar += ["<br><b>Değerlendirme</b>"] + [f"• {y}" for y in a["yorumlar"]]
        self._goster("Sağlık testi sonucu", "<br>".join(satirlar))

    def _model_ayrinti(self):
        m = self.p.model
        if not m:
            self._goster("Model", "Model eğitilmedi.")
            return
        satir = [f"Eğitim: {m['tarih']}, {m['sure_dk']} dk, {m['ornek']} örnek"]
        for ad, yazi in (("akim", "Akım"), ("konum_hata", "Konum hatası"), ("hiz_hata", "Hız hatası")):
            if ad in m:
                k = m[ad]["k"]
                satir.append(f"<b>{yazi}</b>: " + " + ".join(f"{x:.4g}·{t}" for x, t in
                             zip(k, ["1", "|v|", "v²" if ad == "akim" else "|a|", "|a|" if ad == "akim" else "f"])) +
                             f"  (σ = {m[ad]['sigma']:.4f}, R² = {m[ad]['r2']:.2f})")
        satir.append(f"Eğitimdeki en yüksek sıcaklık: {m['sicaklik_maks']:.1f} °C")
        satir.append("Kullanılan sinyal türleri: " + ", ".join(SINYAL_ADLARI.get(x, str(x)) for x in m["sinyal_turleri"]))
        satir.append("<br><b>Sistem karakteristiği</b>")
        if m.get("akim") and len(m["akim"]["k"]) > 4:
            satir.append(f"Sıcaklığın akıma etkisi: {1000 * m['akim']['k'][4]:+.1f} mA / °C")
        if m.get("tutma"):
            satir.append(f"Tutma akımı (25 °C): {m['tutma']['k'][0] + 5 * m['tutma']['k'][1]:.3f} A")
        i = m.get("isinma") or {}
        if "k1" in i:
            satir.append(f"Isınma: 1 W başına {i['derece_per_W']:.2f} °C kalıcı artış, zaman sabiti {i['tau_dk']:.1f} dk "
                         f"(ortam ≈ {i['T_ortam']:.0f} °C)")
        elif i.get("not"):
            satir.append("Isınma: " + i["not"])
        r = m.get("risk")
        if r and "w" in r:
            w = r["w"]
            satir.append(f"Kaçırma riski modeli: {r['olay']} kaçırma / {r['bolum']} hareket. Etki katsayıları — "
                         f"hız {w[1]:+.2f}, ivme {w[2]:+.2f}, akım {w[3]:+.2f}, sıcaklık {w[4]:+.2f} "
                         "(pozitif = riski artırır)")
        elif r:
            satir.append(f"Kaçırma riski: {r.get('not', '')} ({r['bolum']} hareket)")
        g = kr.gecmis_oku(VERI_KLASORU)
        if g:
            satir.append("<br><b>Eğilim (her eğitim oturumu ayrı)</b>")
            anahtarlar = [a for a in kr.ADLAR if any(a in x["ozet"] for x in g)]
            satir.append("<table cellspacing=6><tr><td>Tarih</td><td>dk</td>" +
                         "".join(f"<td>{kr.ADLAR[a][0]}</td>" for a in anahtarlar) + "</tr>" +
                         "".join("<tr><td>" + x["tarih"] + f"</td><td>{x['sure_dk']}</td>" +
                                 "".join(f"<td>{x['ozet'][a]:.3g}</td>" if a in x["ozet"] else "<td>—</td>"
                                         for a in anahtarlar) + "</tr>" for x in g[-8:]) + "</table>")
            satir += [f"• {y}" for y in kr.egilim_yorumlari(g)]
        self._goster("Sağlık modeli", "<br>".join(satir))

    def _pdf(self):
        dk = SURELER[self.rapor_sure.currentIndex()][1]
        v = self.p.veri.son_satirlar(dk * 60)
        if len(v) < 50:
            QtWidgets.QMessageBox.information(self, "PDF rapor", "Bu süre için yeterli gerçek kayıt yok. Karta bağlanıp "
                                              "sistemi çalıştırdıktan sonra tekrar deneyin.")
            return
        yol, _ = QtWidgets.QFileDialog.getSaveFileName(self, "PDF raporu kaydet",
                                                       os.path.join(os.path.expanduser("~"), "Desktop",
                                                                    f"saglik_raporu_{datetime.now():%Y%m%d_%H%M}.pdf"),
                                                       "PDF (*.pdf)")
        if not yol:
            return
        kayma = self.p.veri.kaymalar_arasi(v[0, 0], v[-1, 0])
        a = sm.donem_analizi(v, kayma, self.p.ayarlar["sinirlar"], self.p.ayarlar["olcutler"], self.p.model, SINYAL_ADLARI, self.p.ayarlar)
        baslik = f"Sistem Sağlık Raporu — son {SURELER[self.rapor_sure.currentIndex()][0]}"
        if self.p.baglanti and self.p.baglanti.ad == "SİMÜLATÖR":
            baslik += " (SİMÜLATÖR VERİSİ)"
        pdf_rapor.olustur(yol, v, a, self.p.ayarlar["sinirlar"], baslik)
        gercek = a["sure_s"] / 60
        self.rapor_sonuc.setText(f"<span style='color:{YESIL}'>Kaydedildi: {os.path.basename(yol)}</span>"
                                 + (f"<br><span style='color:{SARI}'>Bu sürede yalnız {gercek:.1f} dk kayıt vardı.</span>"
                                    if gercek < dk * 0.95 else ""))
        os.startfile(yol)
