"""
rutinler.py — 8. paneldeki otomatik işlemler (sıralı işlem üreteçleri)

SAĞLIK TESTİ  : seçilen süre boyunca SABİT bir sinyal listesi tekrar tekrar uygulanır.
                Her seferinde aynı sinyaller kullanıldığı için testler birbiriyle karşılaştırılabilir.
MODEL EĞİTİMİ : seçilen süre boyunca RASTGELE tür/genlik/frekanslarda sinyaller uygulanır.
                Model, sistemin farklı koşullardaki normal yanıtını öğrenir.
Sinyaller sınırların %60'ını geçmeyecek şekilde ölçeklenir (sinyal_kontrol.dogrula ile de kontrol edilir).

ADIM KAÇIRMA ÖLÇÜMÜ İÇİN DURUŞLAR
Kaçırılan adım yalnız kızak tamamen dururken ölçülür (en az 50 ms kararlı okuma, ardından SYNC).
Bu yüzden her sinyalin sonunda ve sıfır noktasına varınca kızak DURUS_S saniye bekletilir:
    sinyal → [duruş: ölçüm] → sıfıra dön → [duruş: ölçüm] → sonraki sinyal
"""
import random
import time

from .sinyaller import SINUS, KARE, UCGEN, TRAPEZ, CHIRP, RAMPA, TESTERE

DURUS_S = 1.0                  # adım kaçırma ölçümü için her duruşta bekleme (s)


def _durus():
    """Kızak durur; telemetri en az 50 ms kararlı fark ölçer, kaçırma varsa kaydedilip SYNC yapılır."""
    return ("bekle", DURUS_S)


def _olcek(pencere):
    a = pencere.ayarlar
    kal, lim = a["kalibrasyon"], a["sinirlar"]
    yari = min(a.sifir_mm, kal["maks_mm"] - a.sifir_mm, lim["mesafe"])    # sıfırdan her iki yöne güvenli yol
    return yari, 0.6 * lim["hiz"]


def _genlik_siniri(pencere, f):
    """Sinüs için hem hız (2πfA) hem ivme (A(2πf)²) sınırının %60'ını aşmayan en büyük genlik."""
    _, vmax = _olcek(pencere)
    w = 6.2832 * f
    return min(vmax / w, 0.6 * pencere.ayarlar["maks_ivme"] / (w * w))


def _sinyal(pencere, tur, alan, genlik, frekans, tekrar, taban=0.0, f2=0.0, duty=0.5):
    p = dict(tur=tur, alan=alan, genlik=genlik, frekans=frekans, tekrar=tekrar, taban=taban, duty=duty, f2=f2)
    if not pencere.sinyal_baslat(p, sessiz=True):
        return ("bekle", 0.5)
    return ("olay", ("SIGEND", "LIMIT", "ESTOP", "WDOG"), tekrar / frekans + 15)


def _merkeze(pencere):
    pencere.gonder(f"MOVE {pencere.ayarlar.mm_den_step(pencere.ayarlar.makine_mm(0.0)):.0f}")
    return ("olay", ("DONE", "LIMIT", "ESTOP", "WDOG"), 30)


def _hiz_sinyali(pencere, taban, genlik, f):
    """Kızağı bulunduğu yerden boş tarafa doğru tek yönde ilerlet."""
    yari, _ = _olcek(pencere)
    konum = pencere.konum_mm()
    yon = 1 if konum <= 0 else -1
    sure = 0.8 * (yari + abs(konum)) / taban
    return _sinyal(pencere, SINUS, 1, genlik, f, max(1, int(sure * f)), yon * taban)


def saglik_testi(pencere, dk, ilerleme):
    yari, vmax = _olcek(pencere)
    liste = [  # (tür, alan, genlik, frekans, tekrar, f2)
        (SINUS, 0, 0.4 * yari, 0.5, 3, 0), (KARE, 0, 0.3 * yari, 0.25, 2, 0), (UCGEN, 0, 0.4 * yari, 0.5, 3, 0),
        (SINUS, 0, 0.15 * yari, 1.5, 6, 0), (TRAPEZ, 0, 0.3 * yari, 0.3, 2, 0), (CHIRP, 0, 0.2 * yari, 0.2, 4, 2.0)]
    bitis = time.time() + dk * 60
    i = 0
    while time.time() < bitis:
        ilerleme(100 * (1 - (bitis - time.time()) / (dk * 60)), f"Sağlık testi — kalan {(bitis - time.time()) / 60:.1f} dk")
        yield _merkeze(pencere)
        yield _durus()                                                         # sıfırda: kaçırma ölçümü
        if i % (len(liste) + 1) == len(liste):
            yield _hiz_sinyali(pencere, 0.4 * vmax, 0.2 * vmax, 1.0)            # hız tepkisi
        else:
            tur, alan, A, f, n, f2 = liste[i % (len(liste) + 1)]
            A = min(A, _genlik_siniri(pencere, max(f, f2 or f)))               # hız ve ivme sınırı
            yield _sinyal(pencere, tur, alan, round(A, 2), f, n, 0.0, f2)
        yield _durus()                                                         # sinyal sonu: kaçırma ölçümü
        i += 1
    yield _merkeze(pencere)
    yield _durus()
    ilerleme(100, "Sağlık testi tamamlandı")


def egitim(pencere, dk, ilerleme):
    yari, vmax = _olcek(pencere)
    rnd = random.Random()
    bitis = time.time() + dk * 60
    while time.time() < bitis:
        ilerleme(100 * (1 - (bitis - time.time()) / (dk * 60)), f"Model eğitimi verisi — kalan {(bitis - time.time()) / 60:.1f} dk")
        yield _merkeze(pencere)
        yield _durus()                                                         # sıfırda: kaçırma ölçümü
        if rnd.random() < 0.25:
            taban = rnd.uniform(0.2, 0.5) * vmax
            yield _hiz_sinyali(pencere, taban, rnd.uniform(0.1, 0.4) * taban, rnd.uniform(0.3, 2.0))
            yield _durus()                                                     # sinyal sonu: kaçırma ölçümü
        else:
            tur = rnd.choice([SINUS, KARE, UCGEN, TRAPEZ, CHIRP, TESTERE, RAMPA])
            f = rnd.uniform(0.1, 2.0)
            f2 = rnd.uniform(f, 3.0) if tur == CHIRP else 0.0
            A = min(rnd.uniform(0.1, 0.5) * yari, _genlik_siniri(pencere, max(f, f2)))
            yield _sinyal(pencere, tur, 0, round(A, 2), round(f, 2), rnd.randint(2, 4), 0.0, round(f2, 2))
            yield ("bekle", rnd.uniform(DURUS_S, 2.0))                           # kaçırma ölçümü + tutma akımı verisi
    yield _merkeze(pencere)
    yield _durus()
    ilerleme(100, "Veri toplandı")
