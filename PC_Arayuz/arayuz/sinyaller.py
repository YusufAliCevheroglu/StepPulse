"""
sinyaller.py — Test sinyallerinin formülleri.

STM32 tarafındaki sinyal_uretec.c dosyasının birebir Python karşılığıdır.
Arayüzdeki ön izleme ve simülatör bu fonksiyonu kullanır.
"""
import math
import random

# (görünen ad, kart kodu, duty kullanır mı)
TURLER = [
    ("Kare", 1, True),
    ("Sinüs", 2, False),
    ("Üçgen", 3, True),
    ("Testere dişi", 4, False),
    ("Ters testere", 5, False),
    ("Basamak", 6, False),
    ("Rampa", 7, False),
    ("Trapez", 8, False),
    ("Darbe", 9, True),
    ("Chirp (frekans tarama)", 10, False),
    ("Rastgele", 11, False),
]
KARE, SINUS, UCGEN, TESTERE, TERS_TESTERE, BASAMAK, RAMPA, TRAPEZ, DARBE, CHIRP, RASTGELE = range(1, 12)
HEDEF_KONUM, HEDEF_HIZ = 0, 1


class Sinyal:
    def __init__(self, tur, genlik, frekans, duty=0.5, faz=0.0, tekrar=0, frekans2=0.0):
        self.tur, self.genlik, self.frekans = tur, genlik, frekans
        self.duty, self.faz, self.tekrar, self.frekans2 = duty, faz, tekrar, frekans2
        self._periyot, self._seviye = None, 0.0
        self._rnd = random.Random(12345)

    def suresi(self):
        """Toplam süre (s); 0 = durdurulana kadar."""
        return self.tekrar / self.frekans if self.tekrar > 0 and self.frekans > 0 else 0.0

    def deger(self, t):
        A, f = self.genlik, self.frekans
        d = min(max(self.duty, 0.01), 0.99)
        x = t * f + self.faz
        p = x - math.floor(x)                     # periyot içindeki yer 0..1
        tur = self.tur
        if tur == KARE:
            return A if p < d else -A
        if tur == SINUS:
            return A * math.sin(2 * math.pi * p)
        if tur == UCGEN:
            return -A + 2 * A * p / d if p < d else A - 2 * A * (p - d) / (1 - d)
        if tur == TESTERE:
            return A * (2 * p - 1)
        if tur == TERS_TESTERE:
            return A * (1 - 2 * p)
        if tur == BASAMAK:
            return A
        if tur == RAMPA:
            return A * min(t * f, 1.0)
        if tur == TRAPEZ:
            if p < 0.25:
                return -A + 2 * A * p / 0.25
            if p < 0.5:
                return A
            if p < 0.75:
                return A - 2 * A * (p - 0.5) / 0.25
            return -A
        if tur == DARBE:
            return A if p < d else 0.0
        if tur == CHIRP:
            T = self.suresi() or 10.0
            faz = f * t + (self.frekans2 - f) * t * t / (2 * T)
            return A * math.sin(2 * math.pi * faz)
        if tur == RASTGELE:
            periyot = math.floor(x)
            if periyot != self._periyot:
                self._periyot = periyot
                self._seviye = A * self._rnd.uniform(-1, 1)
            return self._seviye
        return 0.0
