"""
simulator.py — Sanal kızak (kart yokken arayüzü denemek için).

STM32 firmware'inin (kontrol.c) Python karşılığıdır ve aynı seri protokolü konuşur.
Fiziksel model:
  - Motor gönderilen step'leri takip eder; hız veya ivme sınırı aşılırsa kayar (adım kaçırır).
  - Geri uçta limit anahtarı var, ileri uçta yalnızca mekanik durdurucu.
  - Akım (INA219) ve sıcaklık (DHT11) gerçekçi şekilde üretilir.
"""
import math
import random

from .sinyaller import Sinyal, HEDEF_KONUM

M_IDLE, M_JOG, M_MOVE, M_SIGNAL, M_HOME = range(5)
HS_SEEK, HS_BACKOFF, HS_CAL_SEEK, HS_CAL_RETURN = range(4)
FL_EN, FL_CLOSED, FL_HOMED, FL_LMIN, FL_LMAX, FL_ESTOP, FL_STALL, FL_MOVING, FL_SLIM = (1 << i for i in range(9))
DT = 0.001
STEP_RATE_MAX = 96000.0


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def roundi(x):
    return int(x + 0.5) if x >= 0 else int(x - 0.5)


class SanalKizak:
    PARAMS = ["spr", "cpr", "encdir", "motdir", "vmax", "amax", "kp", "ki", "ff", "dband", "ferr",
              "stallstop", "homev", "homedir", "homem", "hstall", "backoff", "slim", "smin", "smax",
              "tele", "wdog", "rshunt"]
    INT_PARAMS = {"encdir", "motdir", "stallstop", "homedir", "homem", "slim", "tele", "wdog"}

    def __init__(self):
        self.cfg = dict(spr=3200.0, cpr=2400.0, encdir=1, motdir=1, vmax=4000.0, amax=20000.0,
                        kp=40.0, ki=0.0, ff=1.0, dband=2.0, ferr=200.0, stallstop=0, homev=800.0,
                        homedir=-1, homem=0, hstall=64.0, backoff=400.0, slim=0, smin=-1e9, smax=1e9,
                        tele=100, wdog=1500, rshunt=100.0)
        # fizik (gerçek motor konumu step cinsinden, mekanik sıfır = sol durdurucu + 1500 step)
        self.real = 6000.0 * 1.0
        self.hard_lo, self.hard_hi = 0.0, 3200 * 25.0            # 200 mm (8 mm hatve)
        self.sw_lo, self.sw_hi = 300.0, 1e12      # yalnız geri uçta limit anahtarı var (D7)
        self.fiziksel_enkoder_yonu = -1           # gerçek kurulumdaki gibi enkoder ters takılı
        self.v_pullout = 21000.0      # step/s üstünde moment yetmez (~52 mm/s, 8 mm hatve)
        self.a_pullout = 260000.0     # step/s^2 üstünde kayma (~650 mm/s^2)
        self.load = 0.0               # 0..0.9 ek yük (kayma sınırlarını düşürür)
        self.slipping = False
        self.real_v = 0.0
        self.enc_raw_offset = random.randint(-5000, 5000)

        self.ms = 0
        self.out = []
        self.step_pos = 0
        self.phase_acc = 0.0
        self.mode = M_IDLE
        self.enabled = self.estop = self.closed = self.homed = self.stall_flag = self.moving = 0
        self.lim_min = self.lim_max = 0
        self.v_cmd = self.ref_p = self.ref_v = self.integ = 0.0
        self.vscale = 1.0
        self.son_akim = 0.0
        self.ic_sicaklik = 24.0
        self.sicaklik = 24.0
        self.nem = 45.0
        self.enc_zero = 0
        self.enc_counts = 0
        self.enc_steps = 0.0
        self.venc_hist = [0] * 10
        self.venc_i = 0
        self.venc = 0
        self.last_rx = 0
        self.move_target = self.move_vmax = 0.0
        self.prof_done = 0
        self.settle_ms = self.done_ms = 0
        self.jog_v = 0.0
        self.sig = Sinyal(2, 0, 1)
        self.sig_hedef, self.sig_ofset, self.sig_t = 0, 0.0, 0.0
        self.hs = HS_SEEK
        self.hs_calib = 0
        self.hs_t0 = 0
        self.seek_sp0 = self.seek_ep0 = 0.0
        self.tele_cnt = 0
        self.idx = 0
        self.zero_here()
        self.out.append("READY SLIDE-FW 1.0 (SIM)")
        self.out.append("INFO INA219 bulundu (SIM)")

    # ------------------------------------------------------------ yardımcılar
    def raw_count(self):
        sayim = int(math.floor(self.real * self.cfg["cpr"] / self.cfg["spr"]))
        return self.fiziksel_enkoder_yonu * sayim + self.enc_raw_offset

    def read_encoder(self):
        self.enc_counts = self.raw_count() * self.cfg["encdir"] - self.enc_zero
        self.enc_steps = self.enc_counts * (self.cfg["spr"] / self.cfg["cpr"])

    def sync(self):
        self.read_encoder()
        self.step_pos = roundi(self.enc_steps)

    def zero_here(self):
        self.step_pos = 0
        self.enc_zero = self.raw_count() * self.cfg["encdir"]
        self.read_encoder()
        self.venc_hist = [self.enc_counts] * 10
        self.ref_p = self.ref_v = 0.0

    def fb(self):
        return self.enc_steps if self.closed else float(self.step_pos)

    def track(self, rp, rv, holding):
        c = self.cfg
        e = rp - self.fb()
        if self.closed:
            if holding and abs(e) < c["dband"]:
                e = 0.0
            self.integ = clamp(self.integ + c["ki"] * e * DT, -0.5 * c["vmax"], 0.5 * c["vmax"])
        else:
            self.integ = 0.0
        return c["ff"] * rv + c["kp"] * e + self.integ

    def profile_step(self, vmax):
        a = self.cfg["amax"]
        d = self.move_target - self.ref_p
        if abs(d) < 1e-3 and abs(self.ref_v) < a * DT:
            self.ref_p, self.ref_v = self.move_target, 0.0
            return 1
        vdes = min(math.sqrt(2 * a * abs(d)), vmax)
        if d < 0:
            vdes = -vdes
        self.ref_v += clamp(vdes - self.ref_v, -a * DT, a * DT)
        np_ = self.ref_p + self.ref_v * DT
        if (d > 0 and np_ >= self.move_target) or (d < 0 and np_ <= self.move_target):
            self.ref_p, self.ref_v = self.move_target, 0.0
            return 1
        self.ref_p = np_
        return 0

    def start_profile(self, target, vmax):
        self.move_target = float(roundi(target))
        self.move_vmax = vmax
        self.ref_p = float(roundi(self.enc_steps)) if self.closed else float(self.step_pos)
        self.ref_v = 0.0
        self.prof_done = 0
        self.settle_ms = self.done_ms = 0
        self.integ = 0.0

    def hard_stop(self):
        self.v_cmd = 0.0
        self.ref_v = 0.0

    def go_idle(self):
        self.mode = M_IDLE
        self.jog_v = 0.0

    def ev(self, name, arg=0):
        self.out.append(f"EV {name} {int(arg)}")


    # ------------------------------------------------------------ fizik
    def physics(self, steps_this_ms):
        """Gönderilen step'lere göre gerçek motoru ilerlet (kayma modeli)."""
        v = self.v_cmd
        acc = (v - self.real_v) / DT
        self.real_v = v
        vpo = self.v_pullout * (1 - self.load)
        apo = self.a_pullout * (1 - self.load)
        if not self.slipping and (abs(v) > vpo or abs(acc) > apo):
            self.slipping = True
        if self.slipping:
            # rotor senkronu kaybetti: titreşir, net hareket yok
            if abs(v) < 0.3 * vpo:
                self.slipping = False
        elif self.enabled:
            self.real += steps_this_ms
        # mekanik durdurucu: step'ler gitse de kızak ilerleyemez
        self.real = clamp(self.real, self.hard_lo, self.hard_hi)

    def stepgen(self):
        """1 ms içinde DDA'nın üreteceği step sayısı."""
        lim_hi = self.real >= self.sw_hi
        lim_lo = self.real <= self.sw_lo
        self.phase_acc += abs(self.v_cmd) * DT
        n = int(self.phase_acc)
        self.phase_acc -= n
        if n == 0 or self.v_cmd == 0:
            return 0
        d = 1 if self.v_cmd > 0 else -1
        if (d > 0 and lim_hi) or (d < 0 and lim_lo):
            return 0
        self.step_pos += d * n
        return d * n

    # ------------------------------------------------------------ 1 ms kontrol
    def tick(self):
        c = self.cfg
        self.ms += 1
        self.read_encoder()
        old = self.venc_hist[self.venc_i]
        self.venc_hist[self.venc_i] = self.enc_counts
        self.venc_i = (self.venc_i + 1) % 10
        self.venc = (self.enc_counts - old) * 100
        self.lim_min = int(self.real <= self.sw_lo)
        self.lim_max = int(self.real >= self.sw_hi)

        if c["wdog"] > 0 and self.mode != M_IDLE and self.ms - self.last_rx > c["wdog"]:
            self.go_idle()
            self.ev("WDOG")

        vt, hard = 0.0, False
        pos_now = float(self.step_pos)
        m = self.mode
        if m == M_JOG:
            vt = clamp(self.jog_v, -c["vmax"], c["vmax"])
        elif m == M_MOVE:
            if not self.prof_done:
                self.prof_done = self.profile_step(self.move_vmax * self.vscale)
            vt = self.track(self.ref_p, self.ref_v, self.prof_done)
            if self.prof_done:
                e = self.move_target - self.fb()
                tol = max(c["dband"], 1.0) if self.closed else 0.5
                self.settle_ms = self.settle_ms + 1 if abs(e) <= tol else 0
                self.done_ms += 1
                if self.settle_ms >= 20 or self.done_ms > 3000:
                    self.go_idle()
                    vt = 0.0
                    self.ev("DONE", roundi(self.move_target - self.enc_steps))
        elif m == M_SIGNAL:
            self.sig_t += DT
            bitis = self.sig.suresi()
            if bitis > 0 and self.sig_t >= bitis:
                self.go_idle()
                self.ev("SIGEND")
            else:
                deger = self.sig.deger(self.sig_t)
                if self.sig_hedef == HEDEF_KONUM:                # konum: ofset + sinyal
                    yeni = self.sig_ofset + deger
                    self.ref_v = (yeni - self.ref_p) / DT
                    self.ref_p = yeni
                else:                                           # hız: ofset + sinyal
                    self.ref_v = self.sig_ofset + deger
                    self.ref_p += self.ref_v * DT
                disarida = c["slim"] and not (c["smin"] <= self.ref_p <= c["smax"])
                if disarida and self.sig_hedef != HEDEF_KONUM:
                    self.go_idle()
                    self.ev("SIGEND", 2)
                else:
                    if disarida:
                        self.ref_p, self.ref_v = clamp(self.ref_p, c["smin"], c["smax"]), 0.0
                    vt = self.track(self.ref_p, self.ref_v, 0)
        elif m == M_HOME:
            el = self.ms - self.hs_t0
            if self.hs in (HS_SEEK, HS_CAL_SEEK):
                d = c["homedir"] if self.hs == HS_SEEK else -c["homedir"]
                sv = min(3 * c["homev"], c["vmax"]) if (self.hs == HS_CAL_SEEK and c["homem"] == 0) else c["homev"]
                vt = d * sv
                trig = False
                fail = False
                if c["homem"] == 0:
                    hit = self.lim_min if d < 0 else self.lim_max
                    wrong = self.lim_max if d < 0 else self.lim_min
                    if wrong and self.hs == HS_SEEK:
                        self.go_idle(); hard = True; vt = 0.0; self.ev("HOMEFAIL", 1); fail = True
                    trig = bool(hit)
                else:
                    fe = (pos_now - self.seek_sp0) - (self.enc_steps - self.seek_ep0)
                    trig = (el > 300 and abs(fe) > c["hstall"]) or bool(self.lim_min if d < 0 else self.lim_max)
                if not fail and el > 300000:
                    self.go_idle(); hard = True; vt = 0.0; self.ev("HOMEFAIL", 2); fail = True
                if not fail and trig:
                    self.hard_stop(); hard = True; vt = 0.0
                    self.sync()
                    pos_now = float(self.step_pos)
                    if self.hs == HS_SEEK:
                        self.start_profile(pos_now - c["homedir"] * c["backoff"], c["homev"])
                        self.hs = HS_BACKOFF
                    else:
                        self.ev("TRAVEL", roundi(abs(pos_now)))
                        if c["homedir"] < 0:
                            c["smin"], c["smax"] = 0.0, pos_now - c["backoff"]
                        else:
                            c["smax"], c["smin"] = 0.0, pos_now + c["backoff"]
                        c["slim"] = 1
                        self.start_profile(0, c["vmax"])
                        self.hs = HS_CAL_RETURN
                    self.hs_t0 = self.ms
            else:
                was = self.closed
                self.closed = 0
                if not self.prof_done:
                    self.prof_done = self.profile_step(self.move_vmax)
                vt = self.track(self.ref_p, self.ref_v, self.prof_done)
                self.closed = was
                if self.prof_done and abs(self.move_target - pos_now) < 0.5:
                    hard = True; vt = 0.0
                    if self.hs == HS_BACKOFF:
                        self.zero_here()
                        self.homed = 1
                        self.ev("HOMED")
                        if self.hs_calib:
                            self.hs = HS_CAL_SEEK
                            self.hs_t0 = self.ms
                            self.seek_sp0 = self.seek_ep0 = 0.0
                        else:
                            self.go_idle()
                    else:
                        self.go_idle()
                        self.ev("CALDONE", roundi(c["smax"] - c["smin"]))

        if c["slim"] and self.mode != M_HOME:
            vhi = math.sqrt(2 * c["amax"] * max(c["smax"] - pos_now, 0))
            vlo = -math.sqrt(2 * c["amax"] * max(pos_now - c["smin"], 0))
            vt = clamp(vt, vlo, vhi)

        vlim = max(c["homev"] * 3, c["vmax"]) if self.mode == M_HOME else c["vmax"] * self.vscale
        vlim = min(vlim, STEP_RATE_MAX)
        vt = clamp(vt, -vlim, vlim)
        if hard:
            self.v_cmd = vt
        else:
            self.v_cmd += clamp(vt - self.v_cmd, -c["amax"] * DT, c["amax"] * DT)
        if self.mode == M_IDLE and abs(self.v_cmd) < c["amax"] * DT:
            self.v_cmd = 0.0

        if self.mode != M_HOME:
            if self.lim_min and self.v_cmd < 0:
                self.hard_stop(); self.go_idle(); self.ev("LIMIT", -1)
            if self.lim_max and self.v_cmd > 0:
                self.hard_stop(); self.go_idle(); self.ev("LIMIT", 1)
        if self.estop or not self.enabled:
            self.hard_stop()
            if self.mode != M_IDLE:
                self.go_idle()

        n = self.stepgen()
        self.physics(n)

        ferr = self.step_pos - self.enc_steps
        if abs(ferr) > c["ferr"]:
            if not self.stall_flag:
                self.stall_flag = 1
                self.ev("STALL", roundi(ferr))
                if self.closed and self.mode in (M_MOVE, M_SIGNAL, M_JOG):
                    self.hard_stop()
                    self.sync()
                    self.vscale = max(0.2, self.vscale * 0.8)
                    if self.mode == M_MOVE:
                        self.ref_p, self.ref_v = self.enc_steps, 0.0
                        self.prof_done = self.settle_ms = self.done_ms = 0
                    self.stall_flag = 0
                    self.ev("RECOVER", roundi(self.vscale * 100))
                elif c["stallstop"] and self.mode != M_HOME:
                    self.hard_stop(); self.go_idle()
        elif abs(ferr) < 0.5 * c["ferr"]:
            self.stall_flag = 0

        mv = self.v_cmd != 0.0
        if mv and not self.moving:
            self.ev("START", self.ms)
        if not mv and self.moving and self.mode == M_IDLE:
            self.ev("STOP", self.ms)
        if mv:
            self.moving = 1
        elif self.mode == M_IDLE:
            self.moving = 0

        div = int(1000 / c["tele"]) if c["tele"] > 0 else 0
        if div > 0:
            self.tele_cnt += 1
            if self.tele_cnt >= div:
                self.tele_cnt = 0
                flags = ((FL_EN if self.enabled else 0) | (FL_CLOSED if self.closed else 0) |
                         (FL_HOMED if self.homed else 0) | (FL_LMIN if self.lim_min else 0) |
                         (FL_LMAX if self.lim_max else 0) | (FL_ESTOP if self.estop else 0) |
                         (FL_STALL if self.stall_flag else 0) | (FL_MOVING if self.moving else 0) |
                         (FL_SLIM if c["slim"] else 0) | (1 << 10) | (1 << 11))   # INA219 + DHT11 var
                ref = self.step_pos if self.mode in (M_IDLE, M_JOG) else roundi(self.ref_p)
                akim, gerilim = self.akim_modeli()
                self.out.append(f"T,{self.ms},{self.mode},{flags},{ref},{self.step_pos},{self.enc_counts},"
                                f"{roundi(self.v_cmd)},{self.venc},{self.idx},{akim},{gerilim},"
                                f"{int(round(self.sicaklik * 10))},{int(round(self.nem * 10))}")

        # DHT11 benzetimi: motor gücüyle yavaş ısınma (zaman sabiti ~3 dk), 1 °C çözünürlük
        hedef = 24.0 + 9.0 * self.son_akim
        self.ic_sicaklik += (hedef - self.ic_sicaklik) * DT / 180.0
        if self.ms % 2000 == 0:
            self.sicaklik = min(50.0, float(round(self.ic_sicaklik)))
            self.nem = 45.0

    def akim_modeli(self):
        """INA219 benzetimi: sürücünün 9 V hattan çektiği akım (mA) ve gerilim (mV).
        Tutma akımı + hızla artan kısım + yük; kayma anında dalgalı artış."""
        if not self.enabled:
            i = 0.015
        else:
            i = 0.32 + 0.000018 * abs(self.v_cmd) + 0.45 * self.load
            if self.slipping:
                i += 0.12 + random.uniform(-0.08, 0.08)
        i += random.uniform(-0.012, 0.012)                 # PWM dalgalanması
        v = 9.0 - 0.25 * i + random.uniform(-0.01, 0.01)   # kaynak iç direnci
        self.son_akim = i
        return int(i * 1000), int(v * 1000)

    # ------------------------------------------------------------ komutlar
    def can_move(self):
        return self.enabled and not self.estop

    def busy(self):
        return self.mode != M_IDLE or self.v_cmd != 0.0

    def komut(self, line):
        tok = line.replace(",", " ").split()
        if not tok:
            return
        cmd = tok[0].upper()
        a = []
        for t in tok[1:]:
            try:
                a.append(float(t))
            except ValueError:
                a.append(t)
        f = lambda i: float(a[i]) if len(a) > i and not isinstance(a[i], str) else 0.0
        c = self.cfg
        self.last_rx = self.ms
        rc = 0
        if cmd == "ESTOP":
            self.estop = 1; self.hard_stop(); self.mode = M_IDLE; self.jog_v = 0; self.enabled = 0
            self.ev("ESTOP")
        elif cmd == "PING":
            self.out.append("PONG"); return
        elif cmd == "VER":
            self.out.append("VER SLIDE-FW 1.0 (SIM)"); return
        elif cmd == "EN":
            en = int(f(0))
            if en and self.estop:
                pass
            else:
                if en and not self.enabled:
                    self.sync()
                self.enabled = 1 if en else 0
                if not self.enabled:
                    self.hard_stop(); self.go_idle()
        elif cmd == "RESET":
            self.estop = 0; self.stall_flag = 0
        elif cmd == "STOP":
            self.go_idle()
        elif cmd == "JOG":
            if not self.can_move():
                rc = -1
            elif self.mode not in (M_JOG, M_IDLE):
                rc = -2
            else:
                if self.mode != M_JOG:
                    self.vscale = 1.0
                self.jog_v = f(0); self.mode = M_JOG
        elif cmd in ("MOVE", "MOVR"):
            if not self.can_move():
                rc = -1
            elif self.mode == M_HOME:
                rc = -2
            else:
                base = self.enc_steps if self.closed else float(self.step_pos)
                tgt = base + f(0) if cmd == "MOVR" else f(0)
                if c["slim"]:
                    tgt = clamp(tgt, c["smin"], c["smax"])
                self.start_profile(tgt, c["vmax"])
                self.vscale = 1.0
                if self.mode in (M_JOG, M_SIGNAL) or self.v_cmd != 0:
                    self.ref_v = self.v_cmd
                self.mode = M_MOVE
        elif cmd == "LOOP":
            cl = int(f(0))
            if cl and not self.closed:
                self.sync()
            self.closed = 1 if cl else 0
            self.integ = 0.0
            if self.mode == M_MOVE:
                self.ref_p = self.fb()
        elif cmd == "SIG":   # SIG tür hedef genlik ofset frekans duty faz tekrar frekans2
            if len(a) < 9:
                rc = -3
            elif not self.can_move():
                rc = -1
            elif self.mode == M_HOME:
                rc = -2
            elif not (1 <= int(f(0)) <= 11) or f(4) <= 0:
                rc = -3
            else:
                self.sig = Sinyal(int(f(0)), f(2), f(4), f(5), f(6), f(7), f(8))
                self.sig_hedef, self.sig_ofset, self.sig_t = int(f(1)), f(3), 0.0
                self.ref_p, self.ref_v = self.fb(), 0.0
                self.integ = 0.0
                self.vscale = 1.0
                self.mode = M_SIGNAL
        elif cmd in ("HOME", "CALIB"):
            if not self.can_move():
                rc = -1
            elif self.busy():
                rc = -2
            else:
                self.hs_calib = 1 if cmd == "CALIB" else 0
                self.hs = HS_SEEK
                self.hs_t0 = self.ms
                self.homed = 0
                if self.hs_calib:
                    c["slim"] = 0
                self.sync()
                self.seek_sp0, self.seek_ep0 = float(self.step_pos), self.enc_steps
                if c["homem"] == 0 and ((c["homedir"] < 0 and self.lim_min) or (c["homedir"] > 0 and self.lim_max)):
                    self.start_profile(self.seek_sp0 - c["homedir"] * c["backoff"], c["homev"])
                    self.hs = HS_BACKOFF
                self.mode = M_HOME
        elif cmd == "ZERO":
            if self.busy():
                rc = -2
            else:
                self.zero_here(); self.stall_flag = 0
        elif cmd == "SYNC":
            if self.busy():
                rc = -2
            else:
                self.sync(); self.stall_flag = 0
        elif cmd == "GET":
            parts = []
            for k in self.PARAMS:
                v = c[k]
                parts.append(f"{k}={int(v)}" if k in self.INT_PARAMS else f"{k}={v:.3f}")
            self.out.append("CFG " + " ".join(parts))
            return
        elif cmd == "SET":
            rc = -3
            if len(tok) >= 3 and tok[1] in c:
                k = tok[1]
                v = float(tok[2])
                c[k] = int(v) if k in self.INT_PARAMS else v
                c["cpr"] = max(c["cpr"], 1); c["spr"] = max(c["spr"], 1); c["amax"] = max(c["amax"], 1)
                c["vmax"] = min(c["vmax"], STEP_RATE_MAX)
                c["encdir"] = -1 if c["encdir"] < 0 else 1
                c["motdir"] = -1 if c["motdir"] < 0 else 1
                if k in ("spr", "cpr", "encdir"):
                    self.enc_zero = self.raw_count() * c["encdir"] - roundi(self.step_pos * c["cpr"] / c["spr"])
                    self.read_encoder()
                    self.venc_hist = [self.enc_counts] * 10
                rc = 0
        elif cmd == "SIMLOAD":           # yalnız simülatör: yük (0..0.9)
            self.load = clamp(f(0), 0.0, 0.9)
        else:
            self.out.append("ERR UNKNOWN")
            return
        msg = {0: "OK", -1: "ERR", -2: "ERR", -3: "ERR"}[rc]
        tail = {0: "", -1: " DISABLED_OR_ESTOP", -2: " BUSY", -3: " ARG"}[rc]
        self.out.append(f"{msg} {cmd}{tail}")

    def ilerlet(self, n_ms):
        for _ in range(n_ms):
            self.tick()
        o, self.out = self.out, []
        return o

