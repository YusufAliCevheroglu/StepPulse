"""
motor_katalogu.py — Step motor datasheet değerleri ve bunlardan türetilen sağlık sınırları
=========================================================================================

Kaynak: PBC Linear "Stepper Motor NEMA 17 / NEMA 23" datasheet (data-sheet-stepper-motor-support.pdf)

Sisteme yeni sensör EKLENMEDEN, mevcut ölçümler datasheet değerleriyle karşılaştırılır:

  Datasheet değeri                         Mevcut ölçüm                 Türetilen sağlık büyüklüğü
  ---------------------------------------  ---------------------------  ------------------------------------------
  Çalışma sıcaklığı −20…+40 °C             DHT11 (motor yanı)           sıcaklık ≤ 40 °C
  Anma akımı I_n, sargı direnci R (20 °C)  INA219 besleme akımı I       I_n'e karşılık gelen besleme akımı
                                                                         I_sınır = 2·I_n²·R_T / (η·V)
  Sargı endüktansı L                       INA219 besleme V             köşe hızı  f_k = V / (2·L·I_n)  [tam adım/s]
  200 adım/tur, adım doğruluğu ±%5         enkoder (1440 sayım/tur)     izin verilen sapma = %5 adım + enkoder çözünürlüğü
  Rulman: 1000 rpm'de 20 000 saat          toplam yol (bileşen ömrü)    kullanılan rulman ömrü = tur / (1000·60·20000)

Formüllerin açıklaması
  • Faz akımı: A4988 akımı PWM ile sınırlar; besleme gücü (V·I) sürücü verimi η ile çarpılınca iki sargıda
    ısıya dönüşen güç olur: η·V·I ≈ 2·I_faz²·R_T  →  I_faz = √(η·V·I / (2·R_T)).
    Bakır direnci sıcaklıkla artar: R_T = R_20·(1 + 0.00393·(T − 20)).
  • Köşe hızı: sargı akımı L·di/dt = V ile yükselir; bir adım süresi akımın I_n'e çıkma süresinden (≈ 2·L·I_n/V)
    kısalırsa tork hızla düşer ve adım kaçırma başlar. Bu hız, motorun güvenle sürülebileceği üst sınırdır.
  • Adım kaçırma: step motor adımları tam adımın ±%5'i doğrulukla atar. Enkoder 0.25° (≈0.14 tam adım) çözünürlüklüdür.
    Bu toplamdan büyük ve motor dururken kalıcı olan fark kaçırılmış adımdır. Motor 4 tam adımlık (bir elektriksel
    tur) gruplar halinde kayar; 4 tam adım = tamamen kaçırılmış bir senkron.
"""

# datasheet tablosu: (anma akımı A, sargı direnci Ω @20 °C, endüktans mH, tutma torku Nm, uzunluk mm)
MOTORLAR = {
    "NEMA 17 — tek gövde (39.8 mm)":   dict(akim=2.0, direnc=1.04, enduktans=2.2, tork=0.48, uzunluk=39.8),
    "NEMA 17 — çift gövde (48.3 mm)":  dict(akim=2.0, direnc=1.30, enduktans=2.9, tork=0.63, uzunluk=48.3),
    "NEMA 17 — üç gövde (62.8 mm)":    dict(akim=2.0, direnc=1.49, enduktans=3.8, tork=0.83, uzunluk=62.8),
    "NEMA 23 — tek gövde (55.0 mm)":   dict(akim=2.2, direnc=1.60, enduktans=6.9, tork=1.50, uzunluk=55.0),
    "NEMA 23 — çift gövde (77.0 mm)":  dict(akim=3.0, direnc=1.10, enduktans=4.5, tork=2.30, uzunluk=77.0),
    "NEMA 23 — Power Plus (77.0 mm)":  dict(akim=3.0, direnc=1.10, enduktans=3.7, tork=3.30, uzunluk=77.0),
}
VARSAYILAN_MOTOR = "NEMA 17 — tek gövde (39.8 mm)"

ORTAK = dict(
    adim_tur=200,             # adım / tur (1.8°)
    adim_dogrulugu=0.05,      # ±%5 tam adım
    ortam_maks=40.0,          # °C, çalışma sıcaklığı üst sınırı
    ortam_min=-20.0,          # °C
    yalitim="B sınıfı, 130 °C",
    rulman_saat=20000.0,      # 1000 rpm'de
    rulman_rpm=1000.0,
)
BAKIR_ALFA = 0.00393          # 1/°C
SURUCU_VERIMI = 0.85          # A4988 için tipik η


def motor(ayarlar):
    """Seçili motorun datasheet değerleri (ortak değerlerle birlikte)."""
    ad = ayarlar.d.get("motor_modeli", VARSAYILAN_MOTOR)
    m = dict(MOTORLAR.get(ad, MOTORLAR[VARSAYILAN_MOTOR]))
    m.update(ORTAK, ad=ad)
    return m


def sargi_direnci(m, sicaklik):
    T = sicaklik if sicaklik and sicaklik > -40 else 20.0
    return m["direnc"] * (1 + BAKIR_ALFA * (T - 20.0))


def faz_akimi(m, gerilim, akim, sicaklik):
    """Besleme gücünden tahmini faz akımı (A rms)."""
    P = max(gerilim * akim, 0.0) * SURUCU_VERIMI
    return (P / (2 * sargi_direnci(m, sicaklik))) ** 0.5


def besleme_akimi(m, faz_akimi_A, gerilim, sicaklik):
    """Datasheet faz akımına karşılık gelen besleme akımı (INA219'un ölçtüğü büyüklük):
    η·V·I_bes = 2·I_faz²·R_T  →  I_bes = 2·I_faz²·R_T / (η·V)."""
    V = gerilim if gerilim and gerilim > 3 else 12.0
    return 2 * faz_akimi_A ** 2 * sargi_direnci(m, sicaklik) / (SURUCU_VERIMI * V)


def kose_hizi_mm_s(m, gerilim, hatve_mm):
    """Torkun düşmeye başladığı hız (mm/s): f = V / (2·L·I_n) tam adım/s."""
    V = gerilim if gerilim and gerilim > 3 else 12.0
    f = V / (2 * m["enduktans"] / 1000 * m["akim"])                # tam adım / s
    return f / m["adim_tur"] * hatve_mm


def adim_toleransi(m, enkoder_sayim_tur):
    """İzin verilen sapma (tam adım): ±%5 adım doğruluğu + enkoder çözünürlüğü."""
    return m["adim_dogrulugu"] + m["adim_tur"] / enkoder_sayim_tur


def rulman_kullanimi(m, yol_mm, hatve_mm):
    """Kullanılan rulman ömrü oranı (0..1): datasheet ömrü tur cinsinden = rpm · 60 · saat."""
    toplam_tur = m["rulman_rpm"] * 60 * m["rulman_saat"]
    return (yol_mm / hatve_mm) / toplam_tur
