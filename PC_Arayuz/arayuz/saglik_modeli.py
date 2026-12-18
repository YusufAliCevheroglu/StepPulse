"""
saglik_modeli.py — Sağlık değerlendirmesi ve model eğitimi
==========================================================

1) DATASHEET TABANLI DEĞERLENDİRME  (motor_katalogu.py — seçili motorun datasheet değerleri)
   Her parametre üç noktalı ölçekle puanlanır:
       değer ≤ normal           → 100
       değer = datasheet sınırı →  50   (UYARI / KRİTİK sınırı)
       değer ≥ sıfır noktası    →   0
   Parametre      Ölçülen (mevcut sensörler)                   Normal         Datasheet sınırı      0 puan
   -------------  -------------------------------------------  -------------  --------------------  ----------
   Sıcaklık       DHT11                                        ≤ 35 °C        40 °C (çalışma maks)  50 °C
   Akım           INA219 besleme akımı (son 2 s ortalaması)    ≤ I(0.8·I_n)   I(I_n)                I(1.2·I_n)
                  I(x) = datasheet faz akımı x'e karşılık gelen besleme akımı = 2·x²·R_T / (η·V)
   Adım kaçırma   dururken |step − enkoder| ve son kaçırmalar   ≤ %5 adım +    1 tam adım            4 tam adım
                  (tam adım)                                    enkoder çöz.
                  Kaçırma kaydedilince arayüz step sayacını enkodere eşitler (SYNC). Olayın puan kaybı 30 s'de
                  doğrusal söner: büyük kaçırmada KRİTİK → UYARI → NORMAL. Toplam kaçırma bileşen ömrü panelinde kalır.
   Hız ve konum sağlık puanına girmez: hızı/konumu kullanıcı seçer, bunlar bir sağlık belirtisi değildir.

2) MODEL TABANLI DEĞERLENDİRME  (eğitilmişse)
   Model, normal çalışmada sinyallere verilen yanıtı öğrenir (en küçük kareler):
       beklenen akım        = a0 + a1·|v| + a2·v² + a3·|a|
       beklenen konum hatası = b0 + b1·|v_ref| + b2·|a_ref| + b3·f
       beklenen hız hatası   = c0 + c1·|v_ref| + c2·|a_ref| + c3·f
   Ölçülen değer beklenenden σ cinsinden ne kadar saparsa puan o kadar düşer (|z| ≤ 2 → 100, ≥ 6 → 0).
   Eğitim BİRİKİMLİDİR: her eğitimde veri/egitim/ klasöründeki tüm eğitim kayıtları birleştirilip model
   yeniden hesaplanır; birkaç kısa/uzun eğitim tek bir büyük veri kümesi gibi davranır.
   Model akım puanına ancak toplam eğitim ≥ 30 dk olunca katılır ve tek başına en fazla UYARI (55) verir;
   KRİTİK yalnız datasheet sınırı aşılınca. Sapma ölçeği en az %5 veya 0.02 A alınır, |z| ≤ 3 → etkisiz.
   (Kısa eğitimle öğrenilen dar dağılım normal akım değişimini arıza sanıyordu.)

3) GENEL SAĞLIK PUANI
   puan = Σ ağırlık·parametre_puanı / Σ ağırlık   (varsayılan: sıcaklık, akım, adım kaçırma eşit ağırlıkta)
   en fazla (en kötü parametre + en_kotu_payi);
   sıcaklık / akım / adım kaçırmadan biri datasheet sınırını aşarsa (puan < 50) genel puan onu geçemez → KRİTİK.
   NORMAL ≥ uyari_esigi > UYARI ≥ kritik_esigi > KRİTİK
   Ağırlıklar ve eşikler ⚙ "Ölçütler" penceresinden değiştirilir (veri/ayarlar.json).
"""
import json
from datetime import datetime

import numpy as np

from . import motor_katalogu as mk

# 10 Hz kayıt satırının sütunları (veri_kaydi.py üretir)
SUTUNLAR = ["zaman", "sinyal_tur", "alan", "genlik", "frekans", "tekrar",
            "ref_konum", "konum", "konum_hata", "ref_hiz", "hiz", "hiz_hata",
            "sicaklik", "akim", "gerilim", "kayip", "hareket", "surucu", "ref_ivme"]
S = {ad: i for i, ad in enumerate(SUTUNLAR)}

ANA_PARAMETRELER = ("sicaklik", "akim", "kayma")        # datasheet'e göre en önemli üçlü
PARAMETRELER = [("sicaklik", "Sıcaklık", "°C"), ("akim", "Akım", "A"), ("kayma", "Adım kaçırma", "tam adım")]


SUREKLI_KONUM_SINYALLERI = (2, 7, 10)         # sinüs, rampa, chirp (hızı sürekli değişen sinyaller)


def surekli_takip(v):
    """Takip hatasının sağlıkta değerlendirileceği satırlar: hız sinyalleri ve sürekli konum sinyalleri.
    Kare/basamak/darbe/rastgele/testere/trapez/üçgende referans veya hızı sıçrar; oradaki büyük hata
    basamak tepkisidir, arıza değil."""
    tur, alan = v[:, S["sinyal_tur"]], v[:, S["alan"]]
    return (v[:, S["konum_hata"]] != 0) & (tur > 0) & ((alan == 1) | np.isin(tur, SUREKLI_KONUM_SINYALLERI))


def puanla(deger, iyi, kotu):
    """deger <= iyi → 100,  deger >= kotu → 0,  arası doğrusal."""
    if deger <= iyi:
        return 100.0
    if deger >= kotu:
        return 0.0
    return 100.0 * (kotu - deger) / (kotu - iyi)


def puanla3(deger, normal, sinir, sifir):
    """Üç noktalı ölçek: ≤ normal → 100, = sınır (datasheet) → 50, ≥ sıfır → 0; aralar doğrusal."""
    if deger <= normal:
        return 100.0
    if deger <= sinir:
        return 100.0 - 50.0 * (deger - normal) / max(sinir - normal, 1e-9)
    if deger >= sifir:
        return 0.0
    return 50.0 - 50.0 * (deger - sinir) / max(sifir - sinir, 1e-9)


def sifir_noktasi(normal, kritik):
    """0 puanın verildiği değer: kritik değerden normal–kritik aralığının iki katı ötede."""
    return kritik + 2 * (kritik - normal)


def esikler(ayarlar=None, gerilim=None, sicaklik=None):
    """Sıcaklık, akım ve adım kaçırma için (normal, kritik) değerleri.
    Kullanıcı Ölçütler penceresinden girdiyse onlar; girmediyse seçili motorun datasheet'inden:
        sıcaklık  : normal = çalışma maks − 5 °C, kritik = çalışma maks (40 °C)
        akım      : anma akımının %80'i / %100'ü, INA219'un ölçtüğü besleme akımına çevrilmiş (V, T'ye bağlı)
        kaçırma   : normal = ±%5 adım + enkoder çözünürlüğü (0.19), kritik = 1 tam adım
    Döndürür: (geçerli eşikler, datasheet eşikleri)"""
    if ayarlar is not None:
        m, sayim, kul = mk.motor(ayarlar), ayarlar.sayim_tur, ayarlar["olcutler"].get("esikler") or {}
    else:
        m, sayim, kul = dict(mk.MOTORLAR[mk.VARSAYILAN_MOTOR], **mk.ORTAK), 1440, {}
    V = gerilim if gerilim and gerilim > 3 else 12.0
    T = sicaklik if sicaklik and sicaklik > 0 else 20.0
    ds = {"sicaklik": (m["ortam_maks"] - 5, m["ortam_maks"]),
          "akim": (round(mk.besleme_akimi(m, 0.8 * m["akim"], V, T), 2), round(mk.besleme_akimi(m, m["akim"], V, T), 2)),
          "kayma": (round(mk.adim_toleransi(m, sayim), 2), 1.0)}
    return {ad: tuple(kul.get(ad, ds[ad])) for ad in ds}, ds


def kayma_puani(tam_adim, tol, kritik=1.0):
    """Adım kaçırma puanı: normal değer içinde 100; aşınca hemen UYARI (79) ve kritik değere kadar 50'ye iner;
    kritikten sonra KRİTİK, sıfır noktasında 0."""
    if tam_adim <= tol:
        return 100.0
    if tam_adim <= kritik:
        return 79.0 - 29.0 * (tam_adim - tol) / max(kritik - tol, 1e-9)
    return puanla3(tam_adim, 0.0, kritik, sifir_noktasi(tol, kritik))


def seviye(puan, olcut):
    if puan >= olcut["uyari_esigi"]:
        return "NORMAL"
    return "UYARI" if puan >= olcut["kritik_esigi"] else "KRİTİK"


# =============================================================================== MODEL EĞİTİMİ
def _en_kucuk_kareler(X, y):
    k, *_ = np.linalg.lstsq(X, y, rcond=None)
    artik = y - X @ k
    sigma = max(float(np.std(artik)), 1e-3)
    r2 = float(1 - np.var(artik) / max(np.var(y), 1e-12))
    return [float(x) for x in k], sigma, r2


MODEL_EN_AZ_DK = 30            # model bu kadar toplam eğitimden sonra puana katılır


def egitim_verisi_oku(klasor):
    """Klasördeki tüm eğitim kayıtları: ([dizi, ...], atlanan_dosya_sayısı). Eski biçimli dosyalar atlanır."""
    import csv, glob, os
    diziler, atlanan = [], 0
    for yol in sorted(glob.glob(os.path.join(klasor, "*.csv"))):
        try:
            with open(yol, encoding="utf-8") as f:
                baslik = next(csv.reader(f, delimiter=";"))
            if baslik != SUTUNLAR:
                atlanan += 1
                continue
            v = np.genfromtxt(yol, delimiter=";", skip_header=1)
            if v.ndim == 2 and len(v) > 10:
                diziler.append(v)
        except Exception:
            atlanan += 1
    return diziler, atlanan


def egit(veri, sure_dk=None, dosya=1):
    """veri: (N x len(SUTUNLAR)) dizi, normal çalışmada toplanmış (birden çok eğitimin birleşimi olabilir).
    sure_dk: toplam eğitim süresi (birleşik veride zaman sütunu kesintili olduğu için ayrıca verilir)."""
    v = np.asarray(veri, float)
    h = v[(v[:, S["hareket"]] > 0) & (v[:, S["surucu"]] > 0)]
    if len(h) < 300:
        raise ValueError("Yeterli hareket verisi yok (en az 30 saniyelik hareket gerekli).")
    hiz, vref, aref, f = np.abs(h[:, S["hiz"]]), np.abs(h[:, S["ref_hiz"]]), np.abs(h[:, S["ref_ivme"]]), h[:, S["frekans"]]

    model = {"tarih": datetime.now().strftime("%d.%m.%Y %H:%M"), "ornek": int(len(v)), "dosya": int(dosya),
             "sure_dk": round(sure_dk if sure_dk is not None else float(v[-1, 0] - v[0, 0]) / 60, 1)}
    if np.any(h[:, S["akim"]] > 0):
        X = np.column_stack([np.ones(len(h)), hiz, hiz ** 2, aref])
        model["akim"] = dict(zip(("k", "sigma", "r2"), _en_kucuk_kareler(X, h[:, S["akim"]])))
    s = v[surekli_takip(v)]                                        # takip hatası modelleri: sürekli referanslar
    if len(s) >= 100:
        X = np.column_stack([np.ones(len(s)), np.abs(s[:, S["ref_hiz"]]), np.abs(s[:, S["ref_ivme"]]), s[:, S["frekans"]]])
        model["konum_hata"] = dict(zip(("k", "sigma", "r2"), _en_kucuk_kareler(X, np.abs(s[:, S["konum_hata"]]))))
        model["hiz_hata"] = dict(zip(("k", "sigma", "r2"), _en_kucuk_kareler(X, np.abs(s[:, S["hiz_hata"]]))))
    model["sicaklik_maks"] = float(np.max(v[:, S["sicaklik"]]))
    model["sinyal_turleri"] = sorted({int(x) for x in v[:, S["sinyal_tur"]] if x > 0})
    return model


def model_oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def model_yaz(yol, model):
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(model, f, indent=2, ensure_ascii=False)


# =============================================================================== DEĞERLENDİRME
KAYMA_SONME_S = 30.0          # adım kaçırma olayının puandaki etkisi bu sürede sıfıra iner


def degerlendir(pencere_satirlari, kayma_10dk, sinirlar, olcut, model=None, konum_araligi=None, ayarlar=None,
                kayma_olaylari=None, anlik_fark=None):
    """
    pencere_satirlari : son ~10 saniyenin 10 Hz satırları (np dizi)
    kayma_10dk        : dönemde kaçırılan toplam adım (mikroadım) — rapor / test için
    kayma_olaylari    : canlı panel için son olaylar [(kaç s önce, mikroadım)]; her olayın puan kaybı
                        KAYMA_SONME_S saniyede doğrusal olarak sıfıra iner (KRİTİK → UYARI → NORMAL)
    ayarlar           : Ayarlar nesnesi (motor modeli, mikroadım, enkoder, hatve)
    konum_araligi     : (alt, üst) kullanıcı koordinatında izin verilen konum aralığı
    Döndürür: {"parametreler": {ad: {...}}, "puan": .., "seviye": .., "yorumlar": [..]}
    """
    v = np.asarray(pencere_satirlari, float)
    if len(v) < 5:
        return None
    n = olcut["normal_oran"]
    model = model if olcut.get("model_kullan", True) else None
    son = v[-1]
    p, yorum = {}, []

    def ekle(ad, deger_yazi, normal, kritik, puan, sebep=None):
        d = "NORMAL" if puan >= 80 else ("UYARI" if puan >= 50 else "KRİTİK")
        p[ad] = {"deger": deger_yazi, "normal": normal, "kritik": kritik, "puan": puan, "durum": d}
        if sebep and d != "NORMAL":
            yorum.append(sebep)

    # datasheet değerleri ve mekanik dönüşümler
    m = mk.motor(ayarlar) if ayarlar is not None else dict(mk.MOTORLAR[mk.VARSAYILAN_MOTOR], **mk.ORTAK)
    mikro = ayarlar.d["mikroadim"] if ayarlar is not None else 16
    sayim = ayarlar.sayim_tur if ayarlar is not None else 1440
    hatve = ayarlar.d["hatve_mm"] if ayarlar is not None else 8.0
    son1 = v[-10:]                                                  # son 1 s
    T = son[S["sicaklik"]]
    V = float(np.mean(son1[:, S["gerilim"]]))

    E, _ = esikler(ayarlar, float(np.median(v[-20:, S["gerilim"]])), T)   # normal / kritik değerler

    # --- sıcaklık
    Tn, Tk = E["sicaklik"]
    if T > 0:
        ekle("sicaklik", f"{T:.1f}", f"≤ {Tn:g}", f"> {Tk:g}", puanla3(T, Tn, Tk, sifir_noktasi(Tn, Tk)),
             f"Sıcaklık {T:.1f} °C: kritik değer {Tk:g} °C. Akımı (Vref) azaltın, soğutun.")
    else:
        p["sicaklik"] = {"deger": "veri yok", "normal": f"≤ {Tn:g}", "kritik": f"> {Tk:g}",
                         "puan": None, "durum": "—"}

    # --- sıcaklık: ısınma modeli (bu güçte ulaşılabilecek kararlı sıcaklığı aşıyorsa soğutma/sürtünme sorunu)
    if model and model.get("sure_dk", 0) >= MODEL_EN_AZ_DK and p.get("sicaklik", {}).get("puan") is not None:
        from . import karakteristik as kr
        Tss = kr.beklenen_sicaklik(model, (model.get("isinma") or {}).get("T_ortam", T),
                                   float(np.mean(v[:, S["gerilim"]] * v[:, S["akim"]])))
        if Tss is not None and T > Tss + 5:
            p["sicaklik"]["puan"] = min(p["sicaklik"]["puan"], 55.0)
            p["sicaklik"]["durum"] = "UYARI"
            yorum.append(f"Sıcaklık {T:.0f} °C, modelin bu güçte beklediğinden ({Tss:.0f} °C) yüksek: "
                         "soğutma veya sürtünme kontrol edilmeli.")

    # --- akım: INA219'un ölçtüğü anlık besleme akımı; datasheet anma akımı (faz) besleme akımına çevrilir
    In = m["akim"]
    I_bes = float(np.mean(v[-3:, S["akim"]]))                     # gösterilen: anlık (son 0.3 s)
    I_puan = float(np.mean(v[-20:, S["akim"]]))                   # puanlanan: son 2 s ortalaması (titremesin)
    V_ort = float(np.median(v[-20:, S["gerilim"]]))
    I_normal, I_sinir = E["akim"]
    I_sifir = sifir_noktasi(I_normal, I_sinir)
    if np.any(v[:, S["akim"]] > 0) and V > 1:
        puan = puanla3(I_puan, I_normal, I_sinir, I_sifir)       # yalnız datasheet sınırı belirler
        from . import karakteristik as kr
        beklenen, sg = kr.beklenen_akim(model, v[-20:]) if (model and np.all(v[-20:, S["surucu"]] > 0)) else (None, None)
        if beklenen is not None:                                          # hız, ivme ve SICAKLIĞA göre beklenen akım
            z = (I_puan - beklenen) / max(sg, 0.05 * beklenen, 0.02)     # dar dağılım normal değişimi arıza saymasın
            if model.get("sure_dk", 0) >= MODEL_EN_AZ_DK:                    # yeterli eğitim varsa puana katıl
                puan = min(puan, max(puanla(abs(z), 3, 6), 55.0))          # model tek başına en fazla UYARI
            if abs(z) > 3:
                yorum.append(f"Besleme akımı modele göre beklenenden %{100 * (I_bes - beklenen) / max(beklenen, 0.01):+.0f} farklı: "
                             + ("sürtünme/yük artışı, vida-ray yağlaması kontrol edilmeli." if z > 0 else
                                "sürücü akım ayarı (Vref) veya kablo teması kontrol edilmeli."))
        ekle("akim", f"{I_bes:.3f}", f"≤ {I_normal:.2f}", f"> {I_sinir:.2f}", puan,
             f"Akım {I_bes:.2f} A: kritik değer {I_sinir:.2f} A. "
             "Vref'i düşürün; sargı ısınır.")
    else:
        p["akim"] = {"deger": "veri yok", "normal": f"≤ {I_normal:.2f}", "kritik": f"> {I_sinir:.2f}",
                     "puan": None, "durum": "—"}

    # --- adım kaçırma: datasheet adım doğruluğu ±%5 + enkoder çözünürlüğü
    tol, Kk = E["kayma"]
    if anlik_fark is not None:                                       # canlı: adım kaçırma kartıyla aynı ölçüm
        sapma = anlik_fark / mikro
    else:
        duran = v[v[:, S["hareket"]] == 0]
        sapma = abs(float(duran[-1, S["kayip"]])) / mikro if len(duran) else 0.0       # tam adım
    puan = kayma_puani(sapma, tol, Kk)
    if kayma_olaylari is None:                                       # rapor: dönem toplamı
        toplam = kayma_10dk / mikro
        puan = min(puan, kayma_puani(toplam, tol, Kk))
    else:                                                            # canlı: olay etkisi zamanla söner
        toplam = sum(a for _, a in kayma_olaylari) / mikro
        for yas, a in kayma_olaylari:
            kayip_puan = 100 - kayma_puani(a / mikro, tol, Kk)
            puan = min(puan, 100 - kayip_puan * max(0.0, 1 - yas / KAYMA_SONME_S))
    if model and model.get("sure_dk", 0) >= MODEL_EN_AZ_DK:          # öğrenilen kaçırma riski (en fazla UYARI)
        from . import karakteristik as kr
        risk = kr.kayma_riski(model, v)
        if risk is not None and risk >= 0.5:
            puan = min(puan, 79.0)
            yorum.append(f"Bu hız/ivme/akım/sıcaklık koşulunda kaçırma riski %{100 * risk:.0f} (modele göre).")
    ekle("kayma", f"{sapma:.2f}", f"≤ {tol:g}", f"> {Kk:g}", puan,
         f"Kaçırılan adım: şu an {sapma:.2f}, son 10 dk {toplam:.1f} tam adım (1 tam adım = {360 / m['adim_tur']:.1f}°). "
         "Tork yetersiz: hız/ivmeyi düşürün, Vref ve beslemeyi kontrol edin; mekanik sıkışma olabilir. "
         "Referansa Git konumu yeniden eşitler.")

    # --- genel puan
    gecerli = {a: d["puan"] for a, d in p.items() if d["puan"] is not None}
    ag = olcut["agirlik"]
    toplam = sum(ag[a] for a in gecerli) or 1.0
    puan = sum(ag[a] * x for a, x in gecerli.items()) / toplam
    puan = min(puan, min(gecerli.values()) + olcut["en_kotu_payi"])
    for a in ANA_PARAMETRELER:                       # datasheet sınırı aşıldıysa genel puan onu geçemez
        if a in gecerli and gecerli[a] < 50:
            puan = min(puan, gecerli[a])
    if not yorum:
        yorum.append("Tüm parametreler normal çalışma aralığında.")
    if not model:
        yorum.append("Model eğitilmedi: yalnızca maksimum sınırlara göre değerlendiriliyor.")
    return {"parametreler": p, "puan": puan, "seviye": seviye(puan, olcut), "yorumlar": yorum}


# =============================================================================== DÖNEM ANALİZİ (test / rapor)
def sinyal_bolumleri(v):
    """Kayıtları ardışık sinyal uygulamalarına böler: [(başlangıç_idx, bitiş_idx, tür, alan, genlik, frekans, tekrar)]"""
    bolumler, bas = [], None
    for i in range(len(v) + 1):
        tur = v[i, S["sinyal_tur"]] if i < len(v) else 0
        anahtar = tuple(v[i, S["sinyal_tur"]:S["tekrar"] + 1]) if i < len(v) else None
        if bas is not None and (i == len(v) or anahtar != tuple(v[bas, S["sinyal_tur"]:S["tekrar"] + 1])):
            r = v[bas]
            bolumler.append((bas, i, int(r[S["sinyal_tur"]]), int(r[S["alan"]]), r[S["genlik"]], r[S["frekans"]], r[S["tekrar"]]))
            bas = None
        if bas is None and i < len(v) and tur > 0:
            bas = i
    return bolumler


def donem_analizi(v, kayma_olaylari, sinirlar, olcut, model, sinyal_adlari, ayarlar=None):
    """Uzun süreli kayıtların (sağlık testi / rapor dönemi) değerlendirmesi."""
    v = np.asarray(v, float)
    sonuc = {"baslangic": datetime.fromtimestamp(v[0, 0]), "bitis": datetime.fromtimestamp(v[-1, 0]),
             "sure_s": float(v[-1, 0] - v[0, 0]), "ornek": len(v)}
    hareketli = v[surekli_takip(v)]
    kayip = sum(a for _, a in kayma_olaylari)

    # maksimum sınırlarla karşılaştırma
    karsilastirma = []
    def satir(ad, olculen, sinir, birim):
        oran = olculen / sinir if sinir else 0
        durum = "NORMAL" if oran < olcut["normal_oran"] else ("UYARI" if oran <= 1.02 else "AŞILDI")   # sınıra eşit = aşmadı
        karsilastirma.append((ad, olculen, sinir, birim, 100 * oran, durum))
    # sıcaklık, akım, adım kaçırma ve hız: datasheet sınırları (motor_katalogu.py)
    m = mk.motor(ayarlar) if ayarlar is not None else dict(mk.MOTORLAR[mk.VARSAYILAN_MOTOR], **mk.ORTAK)
    mikro = ayarlar.d["mikroadim"] if ayarlar is not None else 16
    hatve = ayarlar.d["hatve_mm"] if ayarlar is not None else 8.0
    V = v[:, S["gerilim"]]
    Vort = float(np.median(V[V > 1])) if np.any(V > 1) else 12.0
    Tort = float(np.median(v[:, S["sicaklik"]]))
    E, _ = esikler(ayarlar, Vort, Tort)
    satir("En yüksek sıcaklık", float(v[:, S["sicaklik"]].max()), E["sicaklik"][1], "°C")
    satir("En yüksek akım", float(v[:, S["akim"]].max()), E["akim"][1], "A")
    satir("Kaçırılan adım", sum(a for _, a in kayma_olaylari) / mikro, E["kayma"][1], "tam adım")
    satir("En yüksek hız (köşe hızı)", float(np.abs(v[:, S["hiz"]]).max()), mk.kose_hizi_mm_s(m, Vort, hatve), "mm/s")
    satir("En büyük konum (|sıfırdan|)", float(np.abs(v[:, S["konum"]]).max()), sinirlar["mesafe"], "mm")
    satir("Konum hatası (%95, sürekli ref.)", float(np.percentile(np.abs(hareketli[:, S["konum_hata"]]), 95))
          if len(hareketli) else 0.0, sinirlar["konum_hatasi"], "mm")
    satir("Hız hatası (%95, sürekli ref.)", float(np.percentile(np.abs(hareketli[:, S["hiz_hata"]]), 95))
          if len(hareketli) else 0.0, sinirlar["hiz_hatasi"], "mm/s")
    sonuc["karsilastirma"] = karsilastirma

    # sinyal tepkileri
    tepkiler = []
    for b, e, tur, alan, A, f, n in sinyal_bolumleri(v):
        s = v[b:e]
        t0, t1 = s[0, 0], s[-1, 0] + 1.0
        tepkiler.append({
            "tur": sinyal_adlari.get(tur, str(tur)), "alan": "Hız" if alan else "Konum", "genlik": A, "frekans": f,
            "tekrar": n, "sure": float(s[-1, 0] - s[0, 0]),
            "surekli": bool(alan == 1 or tur in SUREKLI_KONUM_SINYALLERI),
            "konum_rms": float(np.sqrt(np.mean(s[:, S["konum_hata"]] ** 2))),
            "konum_maks": float(np.max(np.abs(s[:, S["konum_hata"]]))),
            "hiz_rms": float(np.sqrt(np.mean(s[:, S["hiz_hata"]] ** 2))),
            "akim_ort": float(np.mean(s[:, S["akim"]])),
            "kayip": float(sum(a for z, a in kayma_olaylari if t0 <= z <= t1))})
    sonuc["tepkiler"] = tepkiler

    # dönem boyunca 10 s'lik pencerelerle sağlık puanı
    puanlar = []
    for i in range(100, len(v) + 1, 50):
        d = degerlendir(v[i - 100:i], 0.0, sinirlar, olcut, model, ayarlar=ayarlar)
        if d:
            puanlar.append((v[i - 1, 0], d["puan"]))
    sonuc["puan_zaman"] = puanlar
    son = degerlendir(v[-100:], sum(a for _, a in kayma_olaylari), sinirlar, olcut, model, ayarlar=ayarlar)
    ort = float(np.mean([p for _, p in puanlar])) if puanlar else (son["puan"] if son else 100.0)
    en_dusuk = float(np.min([p for _, p in puanlar])) if puanlar else ort
    asildi = [k for k in karsilastirma if k[5] == "AŞILDI"]
    genel = min(ort, en_dusuk + olcut["en_kotu_payi"]) - 15 * len(asildi)
    genel = max(0.0, genel)
    sonuc.update({"puan": genel, "seviye": seviye(genel, olcut), "puan_ort": ort, "puan_min": en_dusuk,
                  "kayip_toplam": kayip, "kayma_olaylari": kayma_olaylari})

    # değerlendirme metinleri
    yorum = []
    if tepkiler:
        surekli = [t for t in tepkiler if t["surekli"]]
        sicrama = [t for t in tepkiler if not t["surekli"]]
        yorum.append(f"{len(tepkiler)} sinyal uygulaması incelendi ({len(surekli)} sürekli, {len(sicrama)} sıçramalı).")
        if surekli:
            en_kotu = max(surekli, key=lambda t: t["konum_rms"])
            yorum.append(f"Sürekli sinyallerde (sinüs, rampa, chirp ve hız sinyalleri) ortalama RMS konum hatası "
                         f"{np.mean([t['konum_rms'] for t in surekli]):.3f} mm; en zor: {en_kotu['tur']} "
                         f"({en_kotu['alan']}, {en_kotu['frekans']:g} Hz) — {en_kotu['konum_rms']:.3f} mm.")
            hizli = [t["konum_rms"] for t in surekli if t["frekans"] >= 1.0]
            yavas = [t["konum_rms"] for t in surekli if t["frekans"] < 1.0]
            if hizli and yavas:
                fark = np.mean(hizli) - np.mean(yavas)
                yorum.append(f"Frekans etkisi: ≥1 Hz'de {np.mean(hizli):.3f} mm, <1 Hz'de {np.mean(yavas):.3f} mm — "
                             + ("frekans arttıkça takip zorlaşıyor." if fark > 0.05 else "frekans takibi belirgin etkilemiyor."))
        if sicrama:
            yorum.append(f"Sıçramalı sinyallerde (kare, üçgen, testere, trapez…) ortalama RMS hata "
                         f"{np.mean([t['konum_rms'] for t in sicrama]):.3f} mm: bu, motorun hız/ivme sınırıyla "
                         f"basamağa yetişme süresidir (arıza göstergesi değildir).")
        kayipli = [t for t in tepkiler if t["kayip"] > 10]
        if kayipli:
            yorum.append("Adım kaçırma görülen sinyaller: " + ", ".join(f"{t['tur']} ({t['frekans']:g} Hz, "
                                                                      f"{t['kayip']:.0f} adım)" for t in kayipli) + ".")
    else:
        yorum.append("Bu dönemde sinyal uygulanmadı; yalnızca genel çalışma verileri değerlendirildi.")
    for k in karsilastirma:
        if k[5] != "NORMAL":
            yorum.append(f"{k[0]}: {k[1]:.3g} {k[3]} (sınırın %{k[4]:.0f}'i) — {k[5]}.")
    if son:
        yorum += [y for y in son["yorumlar"] if "Tüm parametreler" not in y]
    sonuc["yorumlar"] = yorum
    sonuc["genel"] = {"NORMAL": "Sistem test boyunca normal çalışma sınırları içinde kaldı; bakım gerekmiyor.",
                      "UYARI": "Bazı parametreler sınırlara yaklaştı; belirtilen bileşenler kontrol edilmeli ve test tekrarlanmalı.",
                      "KRİTİK": "Sistem kritik durumda: çalışma sınırları aşıldı veya ciddi sapma var. Bakım yapılmadan "
                                "uzun süreli çalıştırılmamalı."}[sonuc["seviye"]]
    return sonuc
