"""
sirali_islem.py — Adım adım yürüyen işlemler (veri toplama, enkoder kontrolü).

İşlem bir Python üreteci (generator) olarak yazılır ve beklemek istediği yerde 'yield' eder:
    yield ("bekle", 2.0)                    -> 2 saniye bekle
    yield ("olay", ("DONE",), 10.0)         -> DONE olayını en fazla 10 s bekle
Arayüz donmaz; bekleme sırasında telemetri akmaya devam eder.
"""
import time

from PySide6 import QtCore


class SiraliIslem(QtCore.QObject):
    bitti = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.uretec = None
        self.bekleme = None
        self.zamanlayici = QtCore.QTimer(self)
        self.zamanlayici.timeout.connect(self._kontrol)
        self.zamanlayici.start(20)

    @property
    def calisiyor(self):
        return self.uretec is not None

    def baslat(self, uretec):
        self.durdur()
        self.uretec = uretec
        self._ilerlet(None)

    def durdur(self):
        if self.uretec:
            try:
                self.uretec.close()
            except Exception:
                pass
        self.uretec, self.bekleme = None, None

    def olay_geldi(self, ad, sayi):
        if self.bekleme and self.bekleme[0] == "olay" and ad in self.bekleme[1]:
            self._ilerlet((ad, sayi))

    def _kontrol(self):
        if self.bekleme and time.monotonic() >= self.bekleme[2]:
            self._ilerlet(None if self.bekleme[0] == "olay" else True)

    def _ilerlet(self, deger):
        try:
            istek = self.uretec.send(deger)
        except StopIteration:
            self.uretec, self.bekleme = None, None
            self.bitti.emit()
            return
        except Exception as hata:
            print("Sıralı işlem hatası:", hata)
            self.uretec, self.bekleme = None, None
            self.bitti.emit()
            return
        if istek[0] == "bekle":
            self.bekleme = ("bekle", (), time.monotonic() + istek[1])
        else:
            self.bekleme = ("olay", tuple(istek[1]), time.monotonic() + istek[2])
