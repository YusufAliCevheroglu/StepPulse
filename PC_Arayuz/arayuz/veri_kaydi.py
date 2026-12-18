"""
veri_kaydi.py — Karttan gelen telemetriyi işler ve saklar.

  - Grafikler için 100 Hz tampon (son 10 dakika): zaman, ref konum, konum, konum hatası, ref hız, hız, hız hatası
  - Sağlık/model/rapor için 10 Hz geçmiş (son 1 saat bellekte + diskte oturum dosyası, veri/kayitlar/)
  - Adım kaçırma olayları (zaman, adım)
  - Bileşen ömrü (kalıcı): toplam çalışma, yol, kaçırılan adım, olay sayısı, en yüksek sıcaklık, ilk çalışma tarihi
"""
import csv
import json
import os
import time
from collections import deque
from datetime import datetime

import numpy as np

from . import motor_katalogu as mk
from .ortak import HalkaTampon
from .saglik_modeli import SUTUNLAR


class VeriKaydi:
    def __init__(self, ayarlar, klasor):
        self.a = ayarlar
        self.klasor = klasor
        self.grafik = HalkaTampon(60000, 7)              # 100 Hz x 10 dk
        self.gecmis = deque(maxlen=40000)                # 10 Hz x ~1 saat
        self.kayma_olaylari = deque(maxlen=5000)         # (duvar saati, adım)
        self.aktif_sinyal = None                         # {"tur", "alan", "genlik", "frekans", "tekrar"}
        self.sinyal_baslangic = 0.0                      # aktif sinyalin başladığı an (duvar saati)
        self._onceki = None
        self._sifir = None
        self._ref_hiz = 0.0
        self._ref_ivme = 0.0
        self._son_satir = 0.0
        self._tepe = 0.0
        self.son_kayip = 0.0                             # mikroadım: gönderilen step − enkoder (dururken anlamlı)
        self.son_durus_fark = 0.0                        # son duruşta ölçülen fark (mikroadım)
        self._asim = 0
        self.esitle_gerek = False                        # sayılmış ama henüz SYNC yapılmamış kaçırma var mı
        self._oturum = None
        self._son_omur_kayit = time.time()

        self.omur_dosyasi = os.path.join(klasor, "bilesen_omru.json")
        self.omur = {"calisma_s": 0.0, "yol_mm": 0.0, "kayip_adim": 0, "kayma_olayi": 0,
                     "maks_sicaklik": None, "ilk_calisma": None}
        try:
            with open(self.omur_dosyasi, encoding="utf-8") as f:
                self.omur.update(json.load(f))
        except Exception:
            pass

    # ------------------------------------------------------------------ telemetri
    def isle(self, t):
        a = self.a
        # Sıfır noktası (kalibrasyon) değiştiyse eski grafik verisini yeni koordinata kaydır;
        # yoksa konum grafiğinde yüzlerce mm'lik sahte sıçrama görünür.
        if self._sifir is not None and a.sifir_mm != self._sifir:
            self.grafik.a[:, 1:3] -= a.sifir_mm - self._sifir
            self._onceki = None
        self._sifir = a.sifir_mm
        # HOME sırasında kartın 'referans' alanı eski hedefte kalır → onun yerine gönderilen step sayısı.
        ref_adim = t.komut if t.mod == 4 else t.referans
        ref = a.kullanici_mm(a.step_den_mm(ref_adim))
        konum = a.kullanici_mm(a.sayim_dan_mm(t.enkoder))
        hiz = a.sayim_dan_mm(t.v_enkoder)
        ref_hiz = a.step_den_mm(t.v_komut)              # karta komut edilen hız (gecikmesiz referans)
        if self._onceki is not None and t.zaman > self._onceki[0]:
            dt = t.zaman - self._onceki[0]
            self._ref_ivme += 0.2 * ((ref_hiz - self._onceki[1]) / dt - self._ref_ivme)
            if abs(self._ref_ivme) < 1e-6:              # çok küçük sayılar grafikte sıfıra bölmeye yol açıyordu
                self._ref_ivme = 0.0
        self._ref_hiz = ref_hiz
        self._onceki = (t.zaman, ref_hiz)
        konum_hata, hiz_hata = ref - konum, self._ref_hiz - hiz
        self.grafik.ekle((t.zaman, ref, konum, konum_hata, self._ref_hiz, hiz, hiz_hata))

        # Kaçırılan adım = gönderilen step − enkoderin gördüğü step.
        # Hareket sırasında bu fark ölçüm gecikmesi yüzünden geçici olarak büyür (40 mm/s'de ~16 step),
        # bu yüzden YALNIZ MOTOR DURURKEN ölçülür: bir önceki duruştan bu yana artan kısım kaçırılmıştır.
        kayip = t.komut - t.enkoder * a.step_tur / a.sayim_tur
        self.son_kayip = kayip
        if not t.var("HAREKET") and t.v_enkoder == 0:
            self.son_durus_fark = kayip                  # "şu anki fark": sağlık paneli ve kart AYNI değeri gösterir
            k = abs(kayip)
            tol = self.tolerans_mikro()                  # datasheet ±%5 + enkoder çözünürlüğü (≈3 mikroadım)
            # taban: daha önce sayılmış ama henüz eşitlenmemiş (SYNC) fark; tolerans içindeki oynama taban sayılmaz
            taban = self._tepe if self._tepe > tol else 0.0
            # tek bir gürültülü okuma sayılmasın: fark en az 5 ardışık okumada (50 ms) eşiğin üstünde kalmalı
            self._asim = self._asim + 1 if k > taban + tol else 0
            if self._asim >= 5:
                artis = k - taban
                self.kayma_olaylari.append((time.time(), artis))
                self.omur["kayip_adim"] += int(round(artis))
                self.omur["kayma_olayi"] += 1            # olay sayacı: oturum ve ömür aynı yöntemle sayılır
                self._tepe = k
                self._asim = 0
                self.esitle_gerek = True                 # kaydedildi: artık SYNC ile sıfırlanabilir
            elif self._asim == 0:
                self._tepe = k                           # SYNC ile sıfırlanırsa referans da sıfırlanır
                if k <= tol:
                    self.esitle_gerek = False
        else:
            self._asim = 0

        simdi = time.time()
        if simdi - self._son_satir < 0.1:
            return
        dt = min(simdi - self._son_satir, 0.5) if self._son_satir else 0.1
        self._son_satir = simdi
        s = self.aktif_sinyal or {}
        hareket = 1 if t.var("HAREKET") else 0
        # takip hatası yalnız konuma gitme ve sinyal sırasında anlamlı; sinyalin ilk 0.5 s'si (durgunluktan
        # hızlanma geçişi) dahil edilmez
        izle = t.mod in (2, 3) and simdi - self.sinyal_baslangic > 0.5
        satir = [simdi, s.get("tur", 0), s.get("alan", 0), s.get("genlik", 0), s.get("frekans", 0), s.get("tekrar", 0),
                 ref, konum, konum_hata if izle else 0.0, self._ref_hiz, hiz, hiz_hata if izle else 0.0,
                 t.sicaklik, t.akim_mA / 1000, t.gerilim_mV / 1000, kayip, hareket, 1 if t.var("SURUCU") else 0,
                 self._ref_ivme]
        self.gecmis.append(satir)
        self._oturum_yaz(satir)

        o = self.omur
        if o["ilk_calisma"] is None:
            o["ilk_calisma"] = datetime.now().strftime("%d.%m.%Y %H:%M")     # yalnız ilk kez yazılır
        if hareket:
            o["calisma_s"] += dt
        o["yol_mm"] += abs(hiz) * dt
        if t.sicaklik > 0:
            o["maks_sicaklik"] = max(o["maks_sicaklik"] or 0.0, t.sicaklik)
        if simdi - self._son_omur_kayit > 10:
            self.omru_kaydet()

    def tolerans_mikro(self):
        """Kaçırma sayılmayan fark (mikroadım): sağlık panelindeki tolerans ile aynı (0.19 tam adım ≈ 3 mikroadım)."""
        from .saglik_modeli import esikler
        return esikler(self.a)[0]["kayma"][0] * self.a.d["mikroadim"]

    def kayma_olayi(self):
        """Kartın hareket sırasındaki STALL uyarısı (fark > 200 mikroadım). Olay SAYACINA eklenmez: olaylar motor
        dururken tek yöntemle sayılır; STALL yalnız günlükte ve mesaj çubuğunda uyarı olarak görünür."""

    def anlik_fark(self):
        """Şu anki fark (mikroadım, mutlak): son duruşta ölçülen step − enkoder."""
        return abs(self.son_durus_fark)

    # ------------------------------------------------------------------ sorgular
    def son_satirlar(self, saniye):
        if not self.gecmis:
            return np.zeros((0, len(SUTUNLAR)))
        v = np.array(self.gecmis, float)
        return v[v[:, 0] >= v[-1, 0] - saniye]

    def satirlar_arasi(self, bas, bit):
        v = np.array(self.gecmis, float) if self.gecmis else np.zeros((0, len(SUTUNLAR)))
        return v[(v[:, 0] >= bas) & (v[:, 0] <= bit)] if len(v) else v

    def kayma_son(self, saniye):
        sinir = time.time() - saniye
        return sum(a for z, a in self.kayma_olaylari if z >= sinir)

    def kayma_yeni(self, saniye=30.0):
        """Son 'saniye' içindeki kaçırma olayları: [(kaç saniye önce, mikroadım), ...]."""
        simdi = time.time()
        return [(simdi - z, a) for z, a in self.kayma_olaylari if simdi - z < saniye]

    def kaymalar_arasi(self, bas, bit):
        return [(z, a) for z, a in self.kayma_olaylari if bas <= z <= bit]

    # ------------------------------------------------------------------ dosyalar
    def _oturum_yaz(self, satir):
        if self._oturum is None:
            k = os.path.join(self.klasor, "kayitlar")
            os.makedirs(k, exist_ok=True)
            self._oturum = open(os.path.join(k, f"oturum_{datetime.now():%Y%m%d_%H%M%S}.csv"), "w",
                                newline="", encoding="utf-8")
            self._yazici = csv.writer(self._oturum, delimiter=";")
            self._yazici.writerow(SUTUNLAR)
        self._yazici.writerow([f"{x:.4f}" for x in satir])

    def omru_kaydet(self):
        self._son_omur_kayit = time.time()
        with open(self.omur_dosyasi, "w", encoding="utf-8") as f:
            json.dump(self.omur, f, indent=2, ensure_ascii=False)
        if self._oturum:
            self._oturum.flush()

    def kapat(self):
        self.omru_kaydet()
        if self._oturum:
            self._oturum.close()
            self._oturum = None
