"""
pdf_rapor.py — Teknik sağlık raporu (PDF, matplotlib)

Sayfalar:
  1  Özet: tarih aralığı, süre, genel sağlık puanı, genel değerlendirme, uygulanan sinyaller,
     maksimum sınırlarla karşılaştırma
  2  Konum: referans / gerçek ve konum hatası
  3  Hız: referans / gerçek ve hız hatası
  4  Sıcaklık, akım, adım kaçırma (birikimli) ve sağlık puanının zamanla değişimi
  5  Sinyal tepkileri tablosu ve sistem davranışının değerlendirilmesi
"""
import textwrap
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np

from .saglik_modeli import S

RENK = {"NORMAL": "#16a34a", "UYARI": "#d97706", "KRİTİK": "#dc2626", "AŞILDI": "#dc2626"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.grid": True, "grid.alpha": 0.3})


def _sayfa(pdf, baslik):
    fig = plt.figure(figsize=(8.27, 11.69))                       # A4
    fig.text(0.06, 0.965, baslik, fontsize=15, weight="bold")
    fig.text(0.06, 0.948, "Kızaklı Step Motor — Sağlık Raporu", fontsize=8, color="#64748b")
    return fig


def _tablo(ax, basliklar, satirlar, renkler=None, boyut=8, genislik=None):
    ax.axis("off")
    t = ax.table(cellText=satirlar, colLabels=basliklar, loc="upper center", cellLoc="center", colWidths=genislik)
    t.auto_set_font_size(False)
    t.set_fontsize(boyut)
    t.scale(1, 1.35)
    for (r, c), h in t.get_celld().items():
        if r == 0:
            h.set_facecolor("#e2e8f0")
            h.set_text_props(weight="bold")
            if any("\n" in b for b in basliklar):
                h.set_height(h.get_height() * 1.8)          # iki satırlı başlıklar kırpılmasın
        elif renkler and renkler.get((r, c)):
            h.set_text_props(color=renkler[(r, c)], weight="bold")


def _metin(fig, x, y, satirlar, genislik=105, boyut=9):
    for s in satirlar:
        for parca in textwrap.wrap(s, genislik) or [""]:
            fig.text(x, y, parca, fontsize=boyut)
            y -= 0.016
        y -= 0.004
    return y


def olustur(yol, v, analiz, sinirlar, baslik="Sistem Sağlık Raporu"):
    v = np.asarray(v, float)
    t = (v[:, 0] - v[0, 0]) / 60.0                                   # dakika
    with PdfPages(yol) as pdf:
        # ---------------------------------------------------------------- 1. özet
        fig = _sayfa(pdf, baslik)
        bas, bit = analiz["baslangic"], analiz["bitis"]
        sure = analiz["sure_s"]
        y = _metin(fig, 0.06, 0.915, [
            f"Başlangıç: {bas:%d.%m.%Y %H:%M:%S}     Bitiş: {bit:%d.%m.%Y %H:%M:%S}",
            f"Toplam süre: {int(sure // 60)} dk {int(sure % 60)} s     Ölçüm sayısı: {analiz['ornek']} (10 Hz)",
            f"Rapor tarihi: {datetime.now():%d.%m.%Y %H:%M}"])
        fig.text(0.06, y - 0.02, f"GENEL SAĞLIK PUANI: {analiz['puan']:.0f} / 100 — {analiz['seviye']}",
                 fontsize=16, weight="bold", color=RENK[analiz["seviye"]])
        y = _metin(fig, 0.06, y - 0.045, [f"Dönem ortalaması {analiz['puan_ort']:.0f}, en düşük {analiz['puan_min']:.0f}. "
                                           + analiz["genel"]], boyut=10)

        fig.text(0.06, y - 0.01, "Uygulanan sinyaller (genlik: konumda mm, hızda mm/s)", fontsize=11, weight="bold")
        ax = fig.add_axes([0.06, y - 0.27, 0.88, 0.24])
        satir = [[r["tur"].split(" (")[0], r["alan"], f"{r['genlik']:.2f}", f"{r['frekans']:.2f}", f"{int(r['tekrar'])}",
                  f"{r['sure']:.1f}"] for r in analiz["tepkiler"][:12]] or [["—"] * 6]
        _tablo(ax, ["Sinyal", "Alan", "Genlik", "Frekans (Hz)", "Tekrar", "Süre (s)"], satir,
               genislik=[0.26, 0.14, 0.15, 0.17, 0.12, 0.16])
        if len(analiz["tepkiler"]) > 12:
            fig.text(0.06, 0.425, f"… ve {len(analiz['tepkiler']) - 12} uygulama daha (tümü 5. sayfada).", fontsize=8,
                     color="#64748b")

        fig.text(0.06, 0.40, "Maksimum çalışma sınırlarıyla karşılaştırma", fontsize=11, weight="bold")
        ax = fig.add_axes([0.06, 0.12, 0.88, 0.26])
        renk = {}
        satir = []
        for i, (ad, olc, sin, birim, oran, durum) in enumerate(analiz["karsilastirma"], 1):
            satir.append([ad, f"{olc:.3g} {birim}", f"{sin:g} {birim}", f"%{oran:.0f}", durum])
            renk[(i, 4)] = RENK.get(durum)
        _tablo(ax, ["Parametre", "Ölçülen (en kötü)", "Sınır", "Sınıra oran", "Durum"], satir, renk,
               genislik=[0.36, 0.18, 0.16, 0.14, 0.16])
        pdf.savefig(fig)
        plt.close(fig)

        # ---------------------------------------------------------------- 2. konum
        fig = _sayfa(pdf, "Konum yanıtı")
        a1 = fig.add_axes([0.1, 0.55, 0.85, 0.36])
        a1.plot(t, v[:, S["ref_konum"]], "--", color="#2563eb", lw=1, label="referans konum")
        a1.plot(t, v[:, S["konum"]], color="#ea580c", lw=1, label="gerçek konum")
        a1.set_ylabel("konum (mm)")
        a1.legend(loc="upper right")
        a2 = fig.add_axes([0.1, 0.1, 0.85, 0.36])
        a2.plot(t, v[:, S["konum_hata"]], color="#dc2626", lw=0.8)
        a2.axhline(sinirlar["konum_hatasi"], color="#dc2626", ls=":", lw=1, label="sınır")
        a2.axhline(-sinirlar["konum_hatasi"], color="#dc2626", ls=":", lw=1)
        a2.set_ylabel("konum hatası (mm)")
        a2.set_xlabel("zaman (dk)")
        a2.legend(loc="upper right")
        pdf.savefig(fig)
        plt.close(fig)

        # ---------------------------------------------------------------- 3. hız
        fig = _sayfa(pdf, "Hız yanıtı")
        a1 = fig.add_axes([0.1, 0.55, 0.85, 0.36])
        a1.plot(t, v[:, S["ref_hiz"]], "--", color="#2563eb", lw=1, label="referans hız")
        a1.plot(t, v[:, S["hiz"]], color="#16a34a", lw=1, label="gerçek hız")
        a1.axhline(sinirlar["hiz"], color="#dc2626", ls=":", lw=1, label="maks hız")
        a1.axhline(-sinirlar["hiz"], color="#dc2626", ls=":", lw=1)
        a1.set_ylabel("hız (mm/s)")
        a1.legend(loc="upper right")
        a2 = fig.add_axes([0.1, 0.1, 0.85, 0.36])
        a2.plot(t, v[:, S["hiz_hata"]], color="#dc2626", lw=0.8)
        a2.set_ylabel("hız hatası (mm/s)")
        a2.set_xlabel("zaman (dk)")
        pdf.savefig(fig)
        plt.close(fig)

        # ---------------------------------------------------------------- 4. sıcaklık / akım / kayma / puan
        fig = _sayfa(pdf, "Sıcaklık, akım ve adım kaçırma")
        eksenler = [fig.add_axes([0.1, y0, 0.85, 0.18]) for y0 in (0.71, 0.49, 0.27, 0.06)]
        eksenler[0].plot(t, v[:, S["sicaklik"]], color="#ea580c")
        eksenler[0].axhline(sinirlar["sicaklik"], color="#dc2626", ls=":", label="sınır")
        eksenler[0].set_ylabel("sıcaklık (°C)")
        eksenler[0].legend(loc="upper right")
        eksenler[1].plot(t, v[:, S["akim"]], color="#7c3aed", lw=0.8)
        eksenler[1].axhline(sinirlar["akim"], color="#dc2626", ls=":", label="sınır")
        eksenler[1].set_ylabel("akım (A)")
        eksenler[1].legend(loc="upper right")
        kayma = analiz["kayma_olaylari"]
        if kayma:
            kz = np.array([(z - v[0, 0]) / 60 for z, _ in kayma])
            eksenler[2].step(np.r_[0, kz, t[-1]], np.r_[0, np.cumsum([a for _, a in kayma]), sum(a for _, a in kayma)],
                             where="post", color="#d97706")
        eksenler[2].set_ylabel("kaçırılan adım\n(birikimli)")
        eksenler[2].set_title(f"{len(kayma)} adım kaçırma olayı, toplam {sum(a for _, a in kayma):.0f} adım", fontsize=9)
        if analiz["puan_zaman"]:
            pz = np.array(analiz["puan_zaman"])
            eksenler[3].plot((pz[:, 0] - v[0, 0]) / 60, pz[:, 1], color="#16a34a")
        eksenler[3].set_ylim(0, 105)
        eksenler[3].set_ylabel("sağlık puanı")
        eksenler[3].set_xlabel("zaman (dk)")
        pdf.savefig(fig)
        plt.close(fig)

        # ---------------------------------------------------------------- 5. değerlendirme
        fig = _sayfa(pdf, "Sinyal tepkileri ve değerlendirme")
        ax = fig.add_axes([0.04, 0.52, 0.92, 0.40])
        satir = [[r["tur"].split(" (")[0], r["alan"], f"{r['frekans']:.2f}", f"{r['konum_rms']:.3f}",
                  f"{r['konum_maks']:.3f}", f"{r['hiz_rms']:.2f}", f"{r['akim_ort']:.3f}", f"{r['kayip']:.0f}"]
                 for r in analiz["tepkiler"][:22]]
        _tablo(ax, ["Sinyal", "Alan", "f (Hz)", "Konum RMS\n(mm)", "Konum maks\n(mm)", "Hız RMS\n(mm/s)",
                    "Ort. akım\n(A)", "Kaçırılan\nadım"], satir or [["—"] * 8], boyut=7,
               genislik=[0.17, 0.09, 0.09, 0.13, 0.13, 0.13, 0.13, 0.13])
        fig.text(0.06, 0.48, "Sistem davranışının değerlendirilmesi", fontsize=11, weight="bold")
        y = _metin(fig, 0.06, 0.455, analiz["yorumlar"])
        fig.text(0.06, y - 0.015, "Genel sağlık değerlendirmesi", fontsize=11, weight="bold")
        fig.text(0.06, y - 0.04, f"{analiz['seviye']} ({analiz['puan']:.0f}/100)", fontsize=12, weight="bold",
                 color=RENK[analiz["seviye"]])
        _metin(fig, 0.06, y - 0.06, [analiz["genel"]], boyut=10)
        pdf.savefig(fig)
        plt.close(fig)
    return yol
