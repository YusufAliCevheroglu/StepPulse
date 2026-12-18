<div align="center">

# StepPulse

**Step motorlu sistemler için durum izleme ve kestirimci bakım platformu**

![MCU](https://img.shields.io/badge/MCU-STM32F410RB-03234B?style=flat-square&logo=stmicroelectronics&logoColor=white)
![Firmware](https://img.shields.io/badge/Firmware-C%20%7C%20CMSIS-A8B9CC?style=flat-square&logo=c&logoColor=white)
![Application](https://img.shields.io/badge/Uygulama-Python%203.12-3776AB?style=flat-square&logo=python&logoColor=white)
![GUI](https://img.shields.io/badge/GUI-PySide6-41CD52?style=flat-square&logo=qt&logoColor=white)
![Status](https://img.shields.io/badge/Durum-Çalışan%20Prototip-0E7C6B?style=flat-square)

<img src="docs/img/kizak_foto_1.jpg" alt="Lineer kızak test düzeneği" width="62%">&nbsp;<img src="docs/img/kizak_foto_2.jpg" alt="Kontrol elektroniği" width="34.6%">

</div>

---

## Genel Bakış

Step motorlar CNC tezgâhları, paketleme ve etiketleme makineleri, lazer kesiciler ve laboratuvar otomasyonunda yaygın olarak kullanılır. Bu sistemlerin büyük bölümü açık çevrim çalışır: kontrolcü konumu yalnızca gönderdiği adımları sayarak bilir. Motor adım kaçırdığında, aşırı ısındığında veya mekanik yük arttığında makine çalışmaya devam eder ve hata ancak hatalı ürün ortaya çıktığında fark edilir.

StepPulse; sürücü akımını, mil konumunu ve motor sıcaklığını eş zamanlı olarak ölçer, bu verileri motorun datasheet sınırlarıyla karşılaştırarak **0–100 arası bir sağlık puanı** üretir ve bozulma eğilimini arıza oluşmadan önce raporlar. Sistem, ek titreşim sensörü gerektirmeden mevcut makinelere sonradan eklenebilecek şekilde tasarlanmıştır.

<p align="center"><img src="docs/img/pazar_grafik.png" alt="Step motor pazarı" width="85%"></p>

## Temel Özellikler

| | |
|---|---|
| **Adım kaçırma tespiti** | Komut edilen konum ile enkoder konumu her milisaniye karşılaştırılır; 0,2 tam adıma kadar sapma tespit edilir, kayıt altına alınır ve konum otomatik olarak düzeltilir. |
| **Datasheet tabanlı sağlık puanı** | Sıcaklık, akım ve konum sapması üreticinin sınır değerlerine göre puanlanır; sonuç NORMAL / UYARI / KRİTİK olarak sınıflandırılır. Eşikler ve ağırlıklar kullanıcı tarafından ayarlanabilir. |
| **Davranış modeli** | Sistemin akım, ısınma ve kaçırma karakteristiği eğitim oturumlarından öğrenilir; zaman içindeki sapmalar bozulma göstergesi olarak raporlanır. |
| **Gerçek zamanlı izleme** | 100 Hz telemetri, kayan zaman eksenli grafikler, bileşen ömrü takibi ve otomatik rapor üretimi. |
| **Donanım güvenliği** | Acil durdurma, referans anahtarı, yazılımsal hareket sınırları, hız sınırı ve haberleşme kopma denetimi. |

## Sistem Mimarisi

<p align="center"><img src="docs/img/kizak_cizim.png" alt="Lineer kızak düzeneği" width="90%"></p>

```mermaid
flowchart LR
    PC["İzleme Uygulaması<br/>Python · PySide6"] <-->|"USB · 230400 baud"| MCU["NUCLEO-F410RB<br/>STM32F410RB"]
    MCU -->|"STEP · DIR · EN"| DRV["A4988<br/>1/16 mikroadım"]
    PSU["DC Güç Kaynağı"] --> INA["INA219<br/>akım · gerilim"] --> DRV
    INA -->|I2C| MCU
    DRV --> MOT["NEMA 17<br/>Step Motor"] --> AX["Vidalı Kızak<br/>8 mm/tur"]
    ENC["Optik Enkoder<br/>360 P/R"] -->|"A · B · Z"| MCU
    DHT["DHT11<br/>sıcaklık"] --> MCU
    LIM["Referans Anahtarı"] --> MCU
```

### Donanım

| Bileşen | Görev |
|---|---|
| STM32 NUCLEO-F410RB | Adım üretimi, hareket kontrolü, sensör okuma, telemetri |
| A4988 | Bipolar step motor sürücüsü, 1/16 mikroadım |
| NEMA 17 step motor | 200 adım/tur, vidalı lineer eksen tahriki |
| E38S6G5 optik enkoder | 360 P/R, donanım enkoder arayüzü ile 1440 sayım/tur |
| INA219 | Motor besleme akımı ve gerilimi |
| DHT11 | Motor gövdesi ve ortam sıcaklığı |
| Limit anahtarı | Referans (HOME) konumu |

### Gömülü Yazılım

Register seviyesinde C (CMSIS) ile yazılmıştır; HAL kütüphanesi kullanılmaz.

| Birim | Uygulama |
|---|---|
| Adım üretimi | TIM6 kesmesi, 200 kHz faz akümülatörü — en fazla 96 000 adım/s (240 mm/s) |
| Hareket kontrolü | TIM9, 1 kHz kontrol döngüsü — trapez hız profili, konum ve hız referanslı test sinyalleri |
| Konum ölçümü | TIM5 donanım enkoder modu, 32 bit sayaç |
| Sensörler | INA219 (I2C, hat kurtarma), DHT11 (harici kesme ve DWT zamanlayıcı) |
| Haberleşme | USART2, 230400 baud, 100 Hz telemetri ve olay bildirimi |

### İzleme Uygulaması

<p align="center"><img src="docs/img/arayuz_ekran.jpg" alt="İzleme uygulaması" width="100%"></p>

| Modül | İşlev |
|---|---|
| Kalibrasyon | Referans arama, hareket sınırlarının belirlenmesi, sıfır noktası |
| Sinyal üretimi | 11 sinyal türü, konum veya hız referansı |
| Canlı grafikler | Konum, hız ve takip hataları |
| Sistem sağlığı | Parametre bazlı puanlama ve genel sağlık durumu |
| Adım kaçırma | Komut ve enkoder konumunun karşılaştırmalı gösterimi, olay sayaçları |
| Bileşen ömrü | Çalışma süresi, kat edilen yol, rulman ömrü tahmini |
| Analiz | Sağlık testi, model eğitimi, rapor üretimi |

## Sağlık Değerlendirmesi

Her parametre üç noktalı bir ölçekle puanlanır: normal sınırda **100**, kritik sınırda **50**, ötesinde doğrusal olarak **0**. Varsayılan sınırlar seçilen motorun datasheet değerlerinden türetilir.

| Parametre | Kaynak | Normal | Kritik | Ağırlık |
|---|---|---|---|---|
| Sıcaklık | DHT11 | ≤ 35 °C | 40 °C | 30 |
| Akım | INA219 | ≤ 0,71 A | 1,10 A | 30 |
| Konum sapması | Komut − enkoder | ≤ 0,19 tam adım | 1 tam adım | 40 |

Genel puan ağırlıklı ortalamadır; kritik sınırı aşan bir parametre genel puanı kendi puanıyla sınırlar. Davranış modeli yeterli eğitim verisi oluşmadan değerlendirmeye katılmaz ve tek başına en fazla UYARI seviyesi üretebilir; KRİTİK seviye yalnızca datasheet sınırlarının aşılmasıyla oluşur.

**Davranış modeli bileşenleri**

| Model | Yöntem |
|---|---|
| Hareket akımı | Hız, ivme ve sıcaklığa bağlı en küçük kareler regresyonu |
| Tutma akımı | Sıcaklığa bağlı doğrusal model |
| Isıl davranış | Birinci derece ısınma modeli: dT/dt = k₁·P − k₂·(T − T₀) |
| Adım kaçırma riski | Lojistik regresyon |
| Eğilim analizi | Eğitim oturumları arası karşılaştırma |

## Ölçüm Sonuçları

Lineer kızak test düzeneğinde 29 oturum, 8,6 saat ve 271 201 ölçüm üzerinden elde edilmiştir.

| Büyüklük | Değer |
|---|---|
| Maksimum adım hızı | 96 000 adım/s (240 mm/s) |
| Telemetri hızı | 100 Hz |
| Tutma akımı | 0,180 A |
| Hareket akımı (ortalama / %95) | 0,205 A / 0,265 A |
| Konum takip hatası (medyan / %95) | 0,006 mm / 0,053 mm |
| Hız takip hatası (medyan / %95) | 0,23 mm/s / 0,81 mm/s |
| Durma anında konum sapması (medyan) | 0,08 tam adım |
| Isıl direnç / zaman sabiti | 1,28 °C/W / 21,7 dk |

## Kurulum

### Gömülü yazılım

1. STM32CubeIDE'de **File → Import → Existing Projects into Workspace** ile `STM32_Firmware` klasörünü açın.
2. Projeyi derleyin ve **Run As → STM32 C/C++ Application** ile karta yükleyin.

### İzleme uygulaması

```bash
cd PC_Arayuz
pip install -r requirements.txt
python main.py          # kart bağlıyken
python main.py --sim    # donanım olmadan, simülatör ile
```

## Pin Bağlantıları

| Bileşen | Sinyal | NUCLEO-F410RB |
|---|---|---|
| A4988 | STEP · DIR · EN | D2 (PA10) · D4 (PB5) · D5 (PB4) |
| A4988 | MS1 · MS2 · MS3 · RESET · SLEEP | 3V3 |
| Enkoder | A · B · Z | A0 (PA0) · A1 (PA1) · A2 (PA4) |
| INA219 | SDA · SCL | D14 (PB9) · D15 (PB8) |
| DHT11 | DATA | A3 (PB0) |
| Limit anahtarı | NO | D7 (PA8) |
| Acil durdurma | Kart üzeri buton | PC13 |

## Haberleşme Protokolü

```text
Komutlar   EN · JOG · MOVE · MOVR · STOP · ESTOP · RESET · HOME · SYNC · SET · GET · SIG
Telemetri  T,ms,mod,bayrak,referans,komut,enkoder,v_komut,v_enkoder,z,akım,gerilim,sıcaklık,nem
Olaylar    EV DONE · STALL · LIMIT · HOMED · SIGEND · WDOG · ESTOP
```

## Proje Yapısı

```text
STM32_Firmware/
├── Core/Inc/            pin tanımları ve modül başlıkları
├── Core/Src/            adım üretimi, kontrol, enkoder, sensörler, haberleşme
└── Drivers/CMSIS/
PC_Arayuz/
├── main.py
└── arayuz/              arayüz panelleri, sağlık modeli, veri kaydı, simülatör
docs/img/
```

## Yol Haritası

- [x] Lineer kızak test düzeneği ve gömülü kontrol yazılımı
- [x] Gerçek zamanlı izleme uygulaması ve sağlık puanlama
- [x] Davranış modeli ve eğilim analizi
- [ ] Saha pilotu — 2027 Q1
- [ ] Çok eksenli izleme ve farklı sürücülerle doğrulama — 2027 Q2
- [ ] Endüstriyel kontrol kartı ve merkezi izleme panosu — 2027 Q3
- [ ] Ürünleşme — 2027 Q4
