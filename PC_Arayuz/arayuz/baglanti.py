"""
baglanti.py — Kart ile seri haberleşme.

Kart 100 Hz'de şu satırı gönderir (telemetri):
    T,zaman,mod,bayrak,referans,komut,enkoder,v_komut,v_enkoder,z,akim_mA,gerilim_mV,sicaklik,nem
Olaylar:   EV DONE 0,  EV STALL 201, ...
Cevaplar:  OK EN,  ERR JOG BUSY, ...
"""
import time
from dataclasses import dataclass

import serial
import serial.tools.list_ports

SIMULATOR = "SİMÜLATÖR"
MODLAR = {0: "Boşta", 1: "Elle sürme", 2: "Konuma gidiyor", 3: "Sinyal", 4: "Home"}
BAYRAKLAR = ["SURUCU", "KAPALI", "HOMED", "LMIN", "LMAX", "ESTOP", "KAYMA", "HAREKET", "KILIT", "-", "INA", "DHT"]


@dataclass
class Telemetri:
    zaman: float          # s
    mod: int
    bayrak: int
    referans: int         # step
    komut: int            # step (gönderilen)
    enkoder: int          # sayım (ölçülen)
    v_komut: int          # step/s
    v_enkoder: int        # sayım/s
    z: int
    akim_mA: int = 0
    gerilim_mV: int = 0
    sicaklik: float = 0.0  # °C
    nem: float = 0.0       # %

    def var(self, ad):
        return bool(self.bayrak & (1 << BAYRAKLAR.index(ad)))


def satir_coz(satir):
    """Bir satırı ('T', Telemetri) | ('EV', (ad, sayı)) | ('CFG', dict) | ('METIN', str) olarak döndür."""
    if satir.startswith("T,"):
        p = satir.split(",")
        if len(p) >= 10:
            try:
                t = Telemetri(int(p[1]) / 1000.0, *[int(x) for x in p[2:10]])
                if len(p) >= 12:
                    t.akim_mA, t.gerilim_mV = int(p[10]), int(p[11])
                if len(p) >= 14:
                    t.sicaklik, t.nem = int(p[12]) / 10.0, int(p[13]) / 10.0
                return "T", t
            except ValueError:
                pass
    elif satir.startswith("EV "):
        p = satir.split()
        sayi = int(p[2]) if len(p) > 2 and p[2].lstrip("-").isdigit() else 0
        return "EV", (p[1], sayi)
    elif satir.startswith("CFG "):
        d = {}
        for kv in satir[4:].split():
            if "=" in kv:
                k, v = kv.split("=", 1)
                try:
                    d[k] = float(v)
                except ValueError:
                    pass
        return "CFG", d
    return "METIN", satir


def port_listesi():
    portlar = [SIMULATOR]
    for p in serial.tools.list_ports.comports():
        portlar.append(f"{p.device} — {p.description}")
    return portlar


class SeriBaglanti:
    def __init__(self, port):
        self.ad = port.split(" ")[0]
        self.ser = serial.Serial(self.ad, 230400, timeout=0, write_timeout=0.2)
        self.tampon = b""

    def gonder(self, komut):
        self.ser.write((komut + "\n").encode("ascii", "ignore"))

    def satirlari_oku(self):
        n = self.ser.in_waiting
        if n:
            self.tampon += self.ser.read(n)
        if b"\n" not in self.tampon:
            return []
        *satirlar, self.tampon = self.tampon.split(b"\n")
        return [s.decode("ascii", "ignore").strip() for s in satirlar if s.strip()]

    def kapat(self):
        try:
            self.ser.close()
        except Exception:
            pass


class SimBaglanti:
    """Kart yokken: aynı protokolü konuşan sanal kızak (simulator.py)."""
    def __init__(self):
        from .simulator import SanalKizak
        self.ad = SIMULATOR
        self.kizak = SanalKizak()
        self.son = time.perf_counter()
        self.birikim = 0.0

    def gonder(self, komut):
        self.kizak.komut(komut)

    def satirlari_oku(self):
        simdi = time.perf_counter()
        self.birikim += (simdi - self.son) * 1000.0
        self.son = simdi
        n = int(self.birikim)
        self.birikim -= n
        return self.kizak.ilerlet(min(n, 200))

    def kapat(self):
        pass
