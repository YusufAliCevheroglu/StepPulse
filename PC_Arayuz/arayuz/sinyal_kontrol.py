"""
sinyal_kontrol.py — Sinyal parametrelerinin güvenlik kontrolü ve kart komutuna çevrilmesi.

  Konum sinyali : kızak SIFIR NOKTASI etrafında (Kalibrasyon → Merkezi sıfır) genlik kadar gider.
  Hız sinyali   : hız = taban hız + sinyal; kızak tek yönde ilerler, uca gelince durur.
  "Sıfır noktasından başla" seçiliyse: kızak önce sıfır noktasına gider, sinyal oradan başlar ve
                  yalnız seçilen yönde gider (konum: 0 … ±genlik; hız: taban hız seçilen yönde).
Hatalar (çalışma aralığı / maksimum hız aşımı) başlatmayı engeller; uyarılar yalnız bilgi verir.
"""
import math

from .sinyaller import TURLER, CHIRP, KARE, BASAMAK, DARBE, UCGEN, TESTERE, TERS_TESTERE, TRAPEZ, RASTGELE, SINUS, Sinyal

AD = {kod: ad for ad, kod, _ in TURLER}


def tepe_hiz(tur, A, f, duty=0.5, f2=0.0):
    """Konum sinyalinde ideal takip için gereken tepe hız (mm/s). Sıçramalı sinyallerde None."""
    if tur == SINUS:
        return 2 * math.pi * A * f
    if tur == CHIRP:
        return 2 * math.pi * A * max(f, f2)
    if tur == UCGEN:
        return 2 * A * f / min(duty, 1 - duty)
    if tur == TRAPEZ:
        return 2 * A / 0.25 * f
    if tur in (TESTERE, TERS_TESTERE):
        return 2 * A * f
    return None                                       # kare, basamak, darbe, rastgele: sıçrama


TEK_YONLU = (DARBE, BASAMAK, 7)                       # zaten 0 … +A giden türler (7 = rampa)


def tek_yon(p):
    """Sıfırdan tek yönlü konum sinyali: (sinyal genliği mm [işaretli], sıfıra göre ofset mm, başlangıç fazı).
    Sinyal sıfırdan başlar, seçilen yönde en fazla 'genlik' kadar uzaklaşır.
    −A … +A giden türlerde genlik yarıya bölünür ve ofset = yarı genlik yapılır; faz, sinyalin
    en alt noktasından (−A) başlamasını sağlar → başlangıçta konum tam sıfırdır."""
    y = 1 if p.get("yon", 1) >= 0 else -1
    if p["tur"] in TEK_YONLU:
        return y * p["genlik"], 0.0, 0.0
    A = p["genlik"] / 2
    faz = {KARE: p["duty"], SINUS: 0.75}.get(p["tur"], 0.0)          # bu fazlarda sinyal −A'dan başlar
    return y * A, y * A, faz


def hiz_kontrol(v, ayarlar, hata, uyari):
    """Ayarlanan hız sınırı (8A maksimum hız) aşılamaz; sınırı yükseltmek için 8A'dan değiştirin."""
    sinir = ayarlar.calisma_maks_hiz
    if v > sinir:
        hata.append(f"Sinyal {v:.1f} mm/s hız gerektiriyor; ayarlanan hız sınırı {sinir:g} mm/s. "
                    f"Genliği/frekansı düşürün veya sınırı ⚙ Ayarlar → Maksimum hız alanından artırın "
                    f"(kart en fazla {ayarlar.donanim_maks_hiz:.0f} mm/s).")
    elif v > 0.9 * sinir:
        uyari.append(f"Gereken hız {v:.1f} mm/s, hız sınırının (%{100 * v / sinir:.0f}'i).")


def dogrula(p, ayarlar, konum):
    """p: {tur, alan, genlik, frekans, tekrar, taban, duty, f2}; konum: kullanıcı koordinatında anlık konum."""
    hata, uyari = [], []
    lim = ayarlar["sinirlar"]
    kal = ayarlar["kalibrasyon"]
    if p["genlik"] <= 0:
        hata.append("Genlik sıfırdan büyük olmalı.")
    if not 0.01 <= p["frekans"] <= 20:
        hata.append("Frekans 0.01–20 Hz arasında olmalı.")
    if p["tekrar"] < 0 or p["tekrar"] != int(p["tekrar"]):
        hata.append("Tekrar sayısı 0 veya pozitif tam sayı olmalı (0 = durdurulana kadar).")
    if not kal.get("maks_mm"):
        hata.append("Kalibrasyon yok: önce Referansa Git ve İleri Ucu Kaydet işlemlerini yapın.")
        return hata, uyari
    alt = -ayarlar.sifir_mm                               # kullanıcı koordinatında çalışma aralığı
    ust = kal["maks_mm"] - ayarlar.sifir_mm

    if p["alan"] == 0:                                    # KONUM
        if p["genlik"] > lim["mesafe"]:
            hata.append(f"Genlik ({p['genlik']:g} mm) maksimum hareket mesafesini ({lim['mesafe']:g} mm) aşıyor.")
        tek_yonlu = p["tur"] in (DARBE, BASAMAK, RAMPA_KOD)          # 0 … +A,  diğerleri −A … +A
        en_alt, en_ust = (0.0 if tek_yonlu else -p["genlik"]), p["genlik"]
        A_hiz = p["genlik"]                                          # hız/ivme hesabındaki genlik
        if p.get("sifirdan"):
            en_alt, en_ust = sorted((0.0, p["genlik"] * (1 if p.get("yon", 1) >= 0 else -1)))
            A_hiz = abs(tek_yon(p)[0])
        if en_alt < alt or en_ust > ust:
            hata.append(f"Sinyal {en_alt:+.1f} … {en_ust:+.1f} mm arasında gider; çalışma aralığı "
                        f"{alt:.1f} … {ust:.1f} mm. Genliği düşürün veya sıfır noktasını ortalayın.")
        v = tepe_hiz(p["tur"], A_hiz, p["frekans"], p["duty"], p["f2"])
        if p["tur"] in (SINUS, CHIRP):                    # gereken ivme = A·(2πf)²
            ivme = A_hiz * (2 * math.pi * max(p["frekans"], p["f2"] if p["tur"] == CHIRP else 0)) ** 2
            if ivme > ayarlar["maks_ivme"]:
                hata.append(f"İdeal takip için {ivme:.0f} mm/s² ivme gerekiyor; motorun maksimum ivmesi "
                            f"{ayarlar['maks_ivme']:g} mm/s². Genliği veya frekansı düşürün.")
            elif ivme > 0.8 * ayarlar["maks_ivme"]:
                uyari.append(f"Gereken ivme {ivme:.0f} mm/s², sınırın %{100 * ivme / ayarlar['maks_ivme']:.0f}'i.")
        elif p["tur"] in (UCGEN, TRAPEZ, TESTERE, TERS_TESTERE):
            uyari.append(f"{AD[p['tur']]} sinyalinin köşelerinde hız anında değişir: köşelerde geçici takip hatası beklenir.")
        if v is None:
            uyari.append(f"{AD[p['tur']]} sinyalinde ani sıçrama var: motor maksimum hız/ivmeyle takip eder.")
        else:
            hiz_kontrol(v, ayarlar, hata, uyari)
        if abs(konum) > 1 and not p.get("sifirdan"):
            uyari.append(f"Kızak şu an {konum:+.1f} mm'de; sinyal sıfır noktası etrafında uygulanacak.")
    else:                                                 # HIZ
        if p.get("sifirdan"):
            konum = 0.0                                   # önce sıfıra gidilecek
        tepe = abs(p["taban"]) + p["genlik"]
        hiz_kontrol(tepe, ayarlar, hata, uyari)
        if p["taban"] == 0:
            uyari.append("Taban hız 0: kızak tek yönde ilerlemez, sinyale göre ileri-geri gider.")
        kalan = (ust - konum) if p["taban"] >= 0 else (konum - alt)
        if p["tekrar"] > 0:
            yol = abs(p["taban"]) * p["tekrar"] / p["frekans"]
            if yol > kalan:
                uyari.append(f"Tahmini yol {yol:.0f} mm, bu yönde kalan aralık {kalan:.0f} mm: kızak uca "
                             f"gelince sinyal otomatik durur.")
        else:
            uyari.append(f"Tekrar 0: kızak {kalan:.0f} mm sonra aralığın ucuna gelince sinyal durur.")
    return hata, uyari


RAMPA_KOD = 7


def komut(p, ayarlar):
    """Kartın SIG komutu: SIG tür hedef genlik ofset frekans duty faz tekrar frekans2 (step biriminde)."""
    a = ayarlar
    faz = 0.0
    if p["alan"] == 0:
        genlik, ofset = a.mm_den_step(p["genlik"]), a.mm_den_step(a.makine_mm(0.0))   # merkez = sıfır noktası
        if p.get("sifirdan"):
            g, o, faz = tek_yon(p)
            genlik, ofset = a.mm_den_step(g), a.mm_den_step(a.makine_mm(o))
    else:
        genlik, ofset = a.mm_den_step(p["genlik"]), a.mm_den_step(taban_hiz(p))
    return (f"SIG {p['tur']} {p['alan']} {genlik:.2f} {ofset:.2f} {p['frekans']:.4f} {p['duty']:.3f} {faz:.4f} "
            f"{int(p['tekrar'])} {p['f2']:.4f}")


def taban_hiz(p):
    """Hız sinyalinin taban hızı; sıfırdan başlarken işareti seçilen yön belirler."""
    if p.get("sifirdan"):
        return abs(p["taban"]) * (1 if p.get("yon", 1) >= 0 else -1)
    return p["taban"]


def onizleme(p, nokta=1200):
    """Ön izleme için (zaman, değer) dizileri."""
    genlik, ofset, faz = p["genlik"], 0.0, 0.0
    if p["alan"] == 0 and p.get("sifirdan"):
        genlik, ofset, faz = tek_yon(p)
    s = Sinyal(p["tur"], genlik, p["frekans"], p["duty"], faz, p["tekrar"], p["f2"])
    T = s.suresi() or 3 / p["frekans"]
    zaman = [T * i / nokta for i in range(nokta + 1)]
    taban = taban_hiz(p) if p["alan"] == 1 else ofset
    return zaman, [taban + s.deger(x) for x in zaman]
