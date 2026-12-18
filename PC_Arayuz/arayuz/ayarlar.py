"""
ayarlar.py — Sistemin ayarları ve birim dönüşümleri.

Kart step ve enkoder sayımı ile çalışır; arayüz mm ve mm/s gösterir.
Dönüşüm için gereken mekanik bilgiler burada tutulur ve veri/ayarlar.json
dosyasına kaydedilir.
"""
import json
import os

KLASOR = os.path.dirname(os.path.abspath(__file__))
VERI_KLASORU = os.path.join(os.path.dirname(KLASOR), "veri")
AYAR_DOSYASI = os.path.join(VERI_KLASORU, "ayarlar.json")

DONANIM_MAKS_STEP_S = 96000.0     # kartın üretebildiği en yüksek STEP hızı (ayarlar.h MAKS_STEP_HIZI)

VARSAYILAN = {
    # mekanik
    "tam_adim": 200,          # motorun tam adım sayısı / tur
    "mikroadim": 16,          # A4988 MS1-MS2-MS3 ayarı
    "enkoder_ppr": 360,       # enkoder darbe / tur
    "enkoder_yon": -1,        # +1 / -1
    "motor_yon": 1,           # +1 / -1
    "hatve_mm": 8.0,          # vida: bir turda kızağın gittiği yol (mm)
    # hareket
    "maks_hiz": 40.0,         # mm/s
    "maks_ivme": 200.0,       # mm/s²
    "kp": 40.0,               # kapalı çevrim kazancı
    # sensör
    "sont_mohm": 100.0,       # INA219 şönt direnci
    # motor datasheet'i (motor_katalogu.py): sağlık puanındaki sıcaklık / akım / adım kaçırma / hız sınırları
    "motor_modeli": "NEMA 17 — tek gövde (39.8 mm)",
    # kalibrasyon: uc_mm (ileri uç), maks_mm (yazılım kilidi), sifir_mm (kullanıcı sıfırı) — makine koordinatı
    "kalibrasyon": {},
    # 8A — maksimum dayanım parametreleri (sağlık değerlendirmesi ve test güvenliği)
    "sinirlar": {
        "sicaklik": 45.0,         # °C
        "akim": 1.2,              # A
        "hiz": 40.0,              # mm/s
        "mesafe": 150.0,          # mm  (sıfırdan her iki yöne izin verilen en büyük yol)
        "kayma": 200,             # adım (son 10 dakikada izin verilen kaçırılan adım)
        "konum_hatasi": 1.0,      # mm  (sürekli referanslarda, %95'lik değer)
        "hiz_hatasi": 5.0,        # mm/s
    },
    # 4 — sağlık puanı hesaplama ölçütleri (Ölçütler penceresinden değiştirilebilir)
    "olcutler": {
        "surum": 5,               # 5 = kullanıcı eşikleri + 100 üzerinden önem
        "agirlik": {"sicaklik": 30, "akim": 30, "kayma": 40},     # önem (toplam 100)
        "esikler": {},            # {"sicaklik": [normal, kritik], ...}; boşsa datasheet'ten hesaplanır
        "normal_oran": 0.8,       # sınırın bu oranına kadar NORMAL
        "uyari_esigi": 80,        # puan ≥ bu değer → NORMAL
        "kritik_esigi": 50,       # puan < bu değer → KRİTİK (arası UYARI)
        "en_kotu_payi": 20,       # genel puan ≤ en kötü parametre + bu değer
        "model_kullan": True,     # eğitilmiş model varsa beklenen değerle karşılaştır
    },
}


class Ayarlar:
    def __init__(self):
        self.d = {k: (dict(v) if isinstance(v, dict) else v) for k, v in VARSAYILAN.items()}
        self.d["olcutler"]["agirlik"] = dict(VARSAYILAN["olcutler"]["agirlik"])
        self.yukle()

    # ---- dosya
    def yukle(self):
        if os.path.exists(AYAR_DOSYASI):
            try:
                with open(AYAR_DOSYASI, encoding="utf-8") as f:
                    kayit = json.load(f)
                if "maks_hiz_tasindi" not in kayit:     # hız sınırı artık yalnız ⚙ Ayarlar'da: eski 8A değeri korunur
                    kayit["maks_hiz"] = min(kayit.get("maks_hiz", 40.0), kayit.get("sinirlar", {}).get("hiz", 40.0))
                    kayit["maks_hiz_tasindi"] = True
                for k, v in kayit.items():               # iç içe sözlükleri birleştir (yeni anahtarlar kaybolmasın)
                    if k == "olcutler" and v.get("surum", 1) < VARSAYILAN["olcutler"]["surum"]:
                        continue                             # eski puanlama ölçütleri: yeni varsayılanlar kullanılır
                    if isinstance(v, dict) and isinstance(self.d.get(k), dict):
                        self.d[k].update(v)
                    else:
                        self.d[k] = v
            except Exception:
                pass

    # ---- kullanıcı koordinatı (sıfır noktasına göre) ↔ makine koordinatı (HOME = 0)
    @property
    def sifir_mm(self):
        return self.d["kalibrasyon"].get("sifir_mm", 0.0)

    def kullanici_mm(self, makine_mm):
        return makine_mm - self.sifir_mm

    def makine_mm(self, kullanici_mm):
        return kullanici_mm + self.sifir_mm

    def kaydet(self):
        os.makedirs(VERI_KLASORU, exist_ok=True)
        with open(AYAR_DOSYASI, "w", encoding="utf-8") as f:
            json.dump(self.d, f, indent=2, ensure_ascii=False)

    def __getitem__(self, k):
        return self.d[k]

    def __setitem__(self, k, v):
        self.d[k] = v

    # ---- birimler
    @property
    def step_tur(self):              # step / tur
        return self.d["tam_adim"] * self.d["mikroadim"]

    @property
    def sayim_tur(self):             # enkoder sayımı / tur (x4)
        return self.d["enkoder_ppr"] * 4

    def mm_den_step(self, mm):
        return mm * self.step_tur / self.d["hatve_mm"]

    def step_den_mm(self, step):
        return step * self.d["hatve_mm"] / self.step_tur

    def sayim_dan_mm(self, sayim):
        return sayim * self.d["hatve_mm"] / self.sayim_tur

    # ---- karta gönderilecek komutlar
    @property
    def donanim_maks_hiz(self):
        """Kartın fiziksel olarak verebileceği en yüksek hız (mm/s)."""
        return self.step_den_mm(DONANIM_MAKS_STEP_S)

    @property
    def calisma_maks_hiz(self):
        """Kızağın ASLA geçmeyeceği hız (mm/s): ⚙ Ayarlar'daki maksimum hız (kartın donanım sınırını aşamaz).
        Karta 'SET vmax' olarak gönderilir; kart her harekette (elle sürme, konuma gitme, sinyal) bu hızı keser."""
        return min(self.d["maks_hiz"], self.donanim_maks_hiz)

    def kart_komutlari(self):
        return [
            f"SET spr {self.step_tur}",
            f"SET cpr {self.sayim_tur}",
            f"SET encdir {self.d['enkoder_yon']}",
            f"SET motdir {self.d['motor_yon']}",
            f"SET vmax {self.mm_den_step(self.calisma_maks_hiz):.1f}",
            f"SET amax {self.mm_den_step(self.d['maks_ivme']):.1f}",
            f"SET kp {self.d['kp']:.2f}",
            f"SET rshunt {self.d['sont_mohm']:.1f}",
            "SET homedir -1",                          # anahtar geri uçta
            "SET homem 0",                             # limit anahtarı ile home
            f"SET homev {self.mm_den_step(2.5):.1f}",  # home hızı 2.5 mm/s
            f"SET backoff {self.mm_den_step(1.0):.0f}",
        ]
