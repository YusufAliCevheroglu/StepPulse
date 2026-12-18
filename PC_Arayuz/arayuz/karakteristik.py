"""
karakteristik.py — Sistemin uzun kullanımdaki karakteristiği (model eğitimi)
===========================================================================

Yeni sensör gerekmez: sıcaklık (DHT11), akım/gerilim (INA219), hız/konum (enkoder) ve adım kaçırma
(step − enkoder) kayıtlarından dört model öğrenilir ve birbiriyle İLİŞKİLENDİRİLİR:

1) HAREKET AKIMI    I = a0 + a1·|v| + a2·v² + a3·|a| + a4·(T − 20)
                    Hız, ivme ve SICAKLIK birlikte: motor ısınınca sargı direnci artar, akım değişir.
                    Böylece ısınmadan gelen değişim "normal" sayılır; sürtünme/yük artışı ayrılır.
2) TUTMA AKIMI      I_dur = h0 + h1·(T − 20)        (motor dururken, sürücü açık)
3) ISINMA           dT/dt = k1·P − k2·(T − T_ortam)  P = V·I (W), 30 s'lik dilimlerle en küçük kareler
                    → kararlı sıcaklık artışı  ΔT = (k1/k2)·P   ve zaman sabiti  τ = 1/k2
4) KAÇIRMA RİSKİ    her hareket bölümü (iki duruş arası) için:
                    x = [1, v_maks/v_sınır, a_maks/a_sınır, I_ort/I_kritik, (T − 20)/20]
                    olasılık = 1 / (1 + e^(−w·x))   (lojistik regresyon; etiket: bölümden sonra kaçırma oldu mu)
                    → hangi hız / ivme / akım / sıcaklıkta adım kaçırıldığı öğrenilir.

5) EĞİLİM (TREND)   Her eğitim oturumu ayrıca kendi başına özetlenir ve veri/model_gecmisi.json'a yazılır:
                    aynı referans koşulda (20 mm/s, 25 °C) beklenen akım, tutma akımı, 5 W'ta ısınma,
                    referans koşulda kaçırma riski, saatteki kaçırma sayısı.
                    Oturumlar karşılaştırılarak "aynı koşulda akım %12 arttı" gibi bozulma belirtileri çıkarılır.
"""
import csv
import glob
import json
import math
import os
from datetime import datetime

import numpy as np

from .saglik_modeli import S, SUTUNLAR

T0 = 20.0
REF_HIZ = 20.0           # mm/s  — eğilim karşılaştırmasında referans çalışma koşulu
REF_T = 25.0             # °C
REF_GUC = 5.0            # W


# =============================================================================== yardımcılar
def _lstsq(X, y):
    k, *_ = np.linalg.lstsq(X, y, rcond=None)
    artik = y - X @ k
    return ({"k": [float(x) for x in k], "sigma": max(float(np.std(artik)), 1e-3),
             "r2": float(1 - np.var(artik) / max(np.var(y), 1e-12))})


def _dT(v):
    T = v[:, S["sicaklik"]]
    return np.where(T > 0, T - T0, 0.0)


def egitim_kayitlari(klasor):
    """[(satırlar, [(zaman, mikroadım), ...]), ...] — her eğitim CSV'si ve yanındaki _kayma.json."""
    sonuc = []
    for yol in sorted(glob.glob(os.path.join(klasor, "*.csv"))):
        try:
            with open(yol, encoding="utf-8") as f:
                if next(csv.reader(f, delimiter=";")) != SUTUNLAR:
                    continue
            v = np.genfromtxt(yol, delimiter=";", skip_header=1)
            if v.ndim != 2 or len(v) < 10:
                continue
            olay_yolu = yol[:-4] + "_kayma.json"
            olaylar = json.load(open(olay_yolu, encoding="utf-8")) if os.path.exists(olay_yolu) else []
            sonuc.append((v, [tuple(o) for o in olaylar]))
        except Exception:
            pass
    return sonuc


# =============================================================================== 1–2) akım modelleri
def akim_modeli(v):
    h = v[(v[:, S["hareket"]] > 0) & (v[:, S["surucu"]] > 0) & (v[:, S["akim"]] > 0)]
    if len(h) < 300:
        return None
    hz, ar = np.abs(h[:, S["hiz"]]), np.abs(h[:, S["ref_ivme"]])
    X = np.column_stack([np.ones(len(h)), hz, hz ** 2, ar, _dT(h)])
    return _lstsq(X, h[:, S["akim"]])


def tutma_modeli(v):
    d = v[(v[:, S["hareket"]] == 0) & (v[:, S["surucu"]] > 0) & (v[:, S["akim"]] > 0)]
    if len(d) < 50:
        return None
    return _lstsq(np.column_stack([np.ones(len(d)), _dT(d)]), d[:, S["akim"]])


def beklenen_akim(model, satirlar):
    """Satırlar için modelin beklediği ortalama akım (hareketliyse hareket, duruyorsa tutma modeli)."""
    r = np.asarray(satirlar, float)
    hareketli = np.any(r[:, S["hareket"]] > 0)
    if hareketli and model.get("akim"):
        k = model["akim"]["k"]
        hz, ar = np.abs(r[:, S["hiz"]]), np.abs(r[:, S["ref_ivme"]])
        b = k[0] + k[1] * hz + k[2] * hz ** 2 + k[3] * ar + (k[4] * _dT(r) if len(k) > 4 else 0)
        return float(np.mean(b)), model["akim"]["sigma"]
    if not hareketli and model.get("tutma"):
        k = model["tutma"]["k"]
        return float(np.mean(k[0] + k[1] * _dT(r))), model["tutma"]["sigma"]
    return None, None


# =============================================================================== 3) ısınma modeli
def isinma_modeli(kayitlar):
    X, y, T_ortamlar = [], [], []
    for v, _ in kayitlar:
        T, t = v[:, S["sicaklik"]], v[:, 0]
        if np.all(T <= 0) or t[-1] - t[0] < 300:
            continue
        T_ort = float(np.min(T[T > 0]))
        T_ortamlar.append(T_ort)
        P = v[:, S["gerilim"]] * v[:, S["akim"]]
        kenar = np.arange(t[0], t[-1], 30.0)
        orta = []
        for a, b in zip(kenar[:-1], kenar[1:]):
            m = (t >= a) & (t < b) & (T > 0)
            if m.sum() > 50:
                orta.append((float(np.mean(t[m])), float(np.mean(T[m])), float(np.mean(P[m]))))
        for (t1, T1, P1), (t2, T2, P2) in zip(orta[:-1], orta[1:]):
            X.append([(P1 + P2) / 2, -((T1 + T2) / 2 - T_ort)])
            y.append((T2 - T1) / (t2 - t1))
    if len(y) < 10:
        return None
    X, y = np.array(X), np.array(y)
    tum_T = np.concatenate([v[:, S["sicaklik"]][v[:, S["sicaklik"]] > 0] for v, _ in kayitlar])
    if np.ptp(tum_T) < 1.0:
        return {"yetersiz": True, "not": "Eğitimde sıcaklık 1 °C'den az değişti; ısınma öğrenilemedi."}
    k, *_ = np.linalg.lstsq(X, y, rcond=None)
    k1, k2 = float(k[0]), float(k[1])
    if k1 <= 0 or k2 <= 0:
        return {"yetersiz": True, "not": "Isınma verisi tutarsız (çok kısa veya sıcaklık sabit)."}
    return {"k1": k1, "k2": k2, "derece_per_W": k1 / k2, "tau_dk": 1 / k2 / 60,
            "T_ortam": float(np.median(T_ortamlar))}


def beklenen_sicaklik(model, T_ortam, guc_W):
    """Bu güçte uzun süre çalışınca ulaşılacak kararlı sıcaklık."""
    i = model.get("isinma") or {}
    if "k1" not in i:
        return None
    return T_ortam + i["derece_per_W"] * guc_W


# =============================================================================== 4) kaçırma riski
def _bolumler(v):
    """Hareket bölümleri: (başlangıç, bitiş) indeksleri (iki duruş arası)."""
    h = v[:, S["hareket"]] > 0
    b, sonuc = None, []
    for i, x in enumerate(h):
        if x and b is None:
            b = i
        elif not x and b is not None:
            sonuc.append((b, i))
            b = None
    if b is not None:
        sonuc.append((b, len(v)))
    return sonuc


def ozellik(r, ref):
    """Bir hareket bölümünün özellikleri (risk modeli girdisi)."""
    T = r[:, S["sicaklik"]]
    T = float(np.mean(T[T > 0])) if np.any(T > 0) else T0
    return [1.0, float(np.max(np.abs(r[:, S["hiz"]]))) / ref["v"], float(np.max(np.abs(r[:, S["ref_ivme"]]))) / ref["a"],
            float(np.mean(r[:, S["akim"]])) / ref["I"], (T - T0) / 20.0]


def referanslar(ayarlar):
    from .saglik_modeli import esikler
    return {"v": max(ayarlar.calisma_maks_hiz, 1.0), "a": max(ayarlar["maks_ivme"], 1.0),
            "I": max(esikler(ayarlar)[0]["akim"][1], 0.05)}


def risk_modeli(kayitlar, ayarlar):
    ref = referanslar(ayarlar)
    X, y = [], []
    for v, olaylar in kayitlar:
        zaman = [z for z, _ in olaylar]
        for b, e in _bolumler(v):
            if e - b < 3:
                continue
            X.append(ozellik(v[b:e], ref))
            t1 = v[e - 1, 0]
            y.append(1.0 if any(t1 - 1 <= z <= t1 + 4 for z in zaman) else 0.0)   # bölüm sonundaki duruşta kaçırma
    if len(y) < 10:
        return None
    X, y = np.array(X), np.array(y)
    pozitif = int(y.sum())
    if pozitif == 0:
        return {"bolum": len(y), "olay": 0, "taban": 1.0 / (len(y) + 2), "ref": ref,
                "not": "Eğitimde hiç adım kaçırılmadı; risk yalnız tabandan tahmin edilir."}
    w = np.zeros(X.shape[1])
    for _ in range(3000):                                             # L2 düzenlemeli lojistik regresyon
        p = 1 / (1 + np.exp(-(X @ w)))
        w -= 0.5 * (X.T @ (p - y) / len(y) + 0.02 * np.r_[0, w[1:]])
    return {"w": [float(x) for x in w], "bolum": len(y), "olay": pozitif, "ref": ref}


def kayma_riski(model, satirlar):
    """Son hareket koşulunda adım kaçırma olasılığı (0..1); model yoksa None."""
    r = model.get("risk") if model else None
    if not r:
        return None
    if "w" not in r:
        return r["taban"]
    v = np.asarray(satirlar, float)
    hareket = v[v[:, S["hareket"]] > 0]
    if len(hareket) < 3:
        return None
    x = np.array(ozellik(hareket, r["ref"]))
    return float(1 / (1 + math.exp(-float(np.dot(r["w"], x)))))


# =============================================================================== tüm modeller
def genislet(kayitlar, ayarlar):
    """Birleşik eğitim verisinden akım, tutma, ısınma ve risk modelleri."""
    v = np.vstack([k[0] for k in kayitlar])
    m = {}
    for ad, sonuc in (("akim", akim_modeli(v)), ("tutma", tutma_modeli(v)), ("isinma", isinma_modeli(kayitlar)),
                      ("risk", risk_modeli(kayitlar, ayarlar))):
        if sonuc is not None:
            m[ad] = sonuc
    sure_s = sum(float(k[0][-1, 0] - k[0][0, 0]) for k in kayitlar)
    m["olay_saat"] = sum(len(k[1]) for k in kayitlar) / max(sure_s / 3600, 1e-6)
    return m


def referans_ozet(m, ayarlar):
    """Modelin referans koşuldaki tahminleri (oturumları karşılaştırmak için)."""
    o = {}
    if m.get("akim"):
        k = m["akim"]["k"]
        o["akim_20mms"] = k[0] + k[1] * REF_HIZ + k[2] * REF_HIZ ** 2 + (k[4] * (REF_T - T0) if len(k) > 4 else 0)
    if m.get("tutma"):
        o["tutma_akimi"] = m["tutma"]["k"][0] + m["tutma"]["k"][1] * (REF_T - T0)
    if m.get("isinma") and "k1" in m["isinma"]:
        o["isinma_5W"] = m["isinma"]["derece_per_W"] * REF_GUC
        o["tau_dk"] = m["isinma"]["tau_dk"]
    if m.get("risk"):
        r = m["risk"]
        if "w" in r:
            x = np.array([1.0, 1.0, 1.0, 0.8, (REF_T - T0) / 20])     # sınır hız ve ivmede, normal akımda
            o["risk_sinirda"] = float(1 / (1 + math.exp(-float(np.dot(r["w"], x)))))
        else:
            o["risk_sinirda"] = r["taban"]
    o["olay_saat"] = m.get("olay_saat", 0.0)
    return {a: round(float(b), 4) for a, b in o.items()}


def gecmis_yolu(klasor):
    return os.path.join(klasor, "model_gecmisi.json")


def gecmis_oku(klasor):
    try:
        return json.load(open(gecmis_yolu(klasor), encoding="utf-8"))
    except Exception:
        return []


def gecmise_ekle(klasor, kayit, ayarlar):
    """Bu eğitim oturumunu kendi başına özetleyip geçmişe ekler."""
    m = genislet([kayit], ayarlar)
    g = gecmis_oku(klasor)
    g.append({"tarih": datetime.now().strftime("%d.%m.%Y %H:%M"),
              "sure_dk": round(float(kayit[0][-1, 0] - kayit[0][0, 0]) / 60, 1),
              "ozet": referans_ozet(m, ayarlar)})
    with open(gecmis_yolu(klasor), "w", encoding="utf-8") as f:
        json.dump(g, f, indent=2, ensure_ascii=False)
    return g


ADLAR = {"akim_20mms": ("Akım (20 mm/s, 25 °C)", "A"), "tutma_akimi": ("Tutma akımı (25 °C)", "A"),
         "isinma_5W": ("Isınma (5 W'ta)", "°C"), "tau_dk": ("Isınma zaman sabiti", "dk"),
         "risk_sinirda": ("Kaçırma riski (sınır hız/ivmede)", ""), "olay_saat": ("Kaçırma (olay/saat)", "")}


def egilim_yorumlari(g):
    """İlk oturuma göre belirgin değişimler."""
    if len(g) < 2:
        return ["Eğilim için en az iki eğitim oturumu gerekli."]
    ilk, son = g[0]["ozet"], g[-1]["ozet"]
    y = []
    for a, esik, yazi in (("akim_20mms", 0.10, "Aynı hızda çekilen akım"), ("tutma_akimi", 0.10, "Tutma akımı")):
        if a in ilk and a in son and ilk[a] > 0:
            d = (son[a] - ilk[a]) / ilk[a]
            if abs(d) >= esik:
                y.append(f"{yazi} ilk eğitime göre %{100 * d:+.0f} değişti"
                         + (" — sürtünme/yük artışı veya yağlama ihtiyacı." if d > 0 else " — Vref/kablo kontrolü."))
    if "isinma_5W" in ilk and "isinma_5W" in son and son["isinma_5W"] - ilk["isinma_5W"] >= 3:
        y.append(f"Aynı güçte ısınma {son['isinma_5W'] - ilk['isinma_5W']:+.1f} °C arttı — soğutma/sürtünme kontrolü.")
    if "risk_sinirda" in ilk and "risk_sinirda" in son and son["risk_sinirda"] - ilk["risk_sinirda"] >= 0.10:
        y.append(f"Sınır koşulda kaçırma riski %{100 * ilk['risk_sinirda']:.0f} → %{100 * son['risk_sinirda']:.0f} yükseldi.")
    if son.get("olay_saat", 0) > ilk.get("olay_saat", 0) + 2:
        y.append(f"Saatteki kaçırma sayısı {ilk.get('olay_saat', 0):.1f} → {son['olay_saat']:.1f} arttı.")
    return y or ["İlk eğitime göre belirgin değişim yok: sistem karakteristiği kararlı."]
