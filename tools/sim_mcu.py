#!/usr/bin/env python3
"""Simulated UNO Q MCU for testing the Linux host programs without hardware.

python3 sim_mcu.py hub|viz|response|onef|homeostat
Prints the pseudo-terminal path; pass it to a host with --port <path>.

Speaks each firmware's line protocol (hub/viz: apgi_sensor_hub / apgi_ignition_viz 2.x,
response: apgi_response_box 2.x, onef: apgi_one_over_f 2.x) with made-up but plausible
data. Simulated timing is fabricated and validates nothing about timing.
"""
import os
import random
import select
import sys
import time
import tty

import numpy as np


class Hub:
    """apgi_sensor_hub 2.x / apgi_ignition_viz 2.x."""

    def __init__(self, send, mode):
        self.send, self.mode = send, mode
        self.rng = random.Random(1)
        self.boot = f"{random.getrandbits(32):08x}"
        self.t0 = time.time()
        self.streaming, self.period_ms, self.profile = False, 10, "S1"
        self.enabled = 0x13
        self.seq = 0
        self.next = None
        self.gen_sd, self.gen, self.dac, self.diag_until = 0, False, 2048, 0.0
        self.inj = ["none", "none"]
        self.stuck = [0, 0]
        self.last = [0, 0]
        self.grng = np.random.default_rng(3)

    def us(self):
        return int((time.time() - self.t0) * 1e6) & 0xFFFFFFFF

    def hello(self):
        fw = "apgi_ignition_viz 2.0 (sim_hub)" if self.mode == "viz" else "sim_hub 2.0"
        self.send(f"H,fw={fw},build={'A3' if self.mode == 'viz' else 'A1'},boot={self.boot},"
                  f"period_ms={self.period_ms},profile={self.profile},enabled=0x{self.enabled:02x},"
                  f"streaming={int(self.streaming)},display={int(self.mode == 'viz')},outputs=D6:event_led,"
                  f"cyc_per_us=160,core=simulated,zephyr=simulated,built=simulated")

    def cmd(self, c):
        if c == "HELLO":
            return self.hello()
        if c == "START":
            self.streaming, self.seq, self.next = True, 0, time.time()
            return self.send("A,START,ok")
        if c == "STOP":
            self.streaming = False
            return self.send("A,STOP,ok")
        if c.startswith("EV:"):
            t = self.us()
            return self.send(f"E,{self.boot},{c[3:]},{t},{(t + 3) & 0xFFFFFFFF}")
        if c.startswith("X:"):
            return
        if c == "DIAG":
            self.diag_until = time.time() + 0.2
            return self.send("A,DIAG,ok")
        if c.startswith("GEN:"):
            if c[4:] == "OFF":
                self.gen = False
                self.dac = 2048
            else:
                sd, _, seed = c[4:].partition(",")
                self.gen_sd, self.gen = int(sd), True
                if seed:
                    self.grng = np.random.default_rng(int(seed))
            return self.send("A,GEN,ok")
        if c.startswith("INJ:"):
            ch, _, m = c[4:].partition(",")
            self.inj[int(ch)] = m
            self.stuck[int(ch)] = self.last[int(ch)]
            return self.send(f"A,INJ,ok,{m}")
        if self.streaming:
            return self.send(f"A,{c},err,streaming")
        if c.startswith("RATE:"):
            self.period_ms = int(c[5:])
            return self.send("A,RATE,ok")
        if c.startswith("PROFILE:"):
            self.profile = c[8:]
            self.enabled = 0x13 if self.profile == "S1" else 0x03
            return self.send(f"A,PROFILE,ok,{self.profile}")
        self.send(f"A,{c},err,unknown")

    def tick(self):
        if not self.streaming or time.time() < self.next:
            return
        self.next += self.period_ms / 1000
        t = time.time() - self.t0
        g = self.rng.gauss
        if self.diag_until and time.time() > self.diag_until:
            self.diag_until = 0.0
            self.send("A,DIAG,done")
        dac = 2448 if self.diag_until else self.dac
        if self.profile == "S1":
            a2 = int(2400 + 300 * (int(t / 4) % 2) + g(0, 3))
            a3 = int(2000 + g(0, 2))
            touch = 1 if int(t / 7) % 3 == 0 else 0
        else:
            a2 = int(dac + g(0, 2))
            a3 = int(1800 + 40 * np.sin(t / 3) + g(0, 4))
            touch = 0
        adc = [min(4095, max(0, a2)), min(4095, max(0, a3))]
        mask = self.enabled
        for ch in (0, 1):
            m = self.inj[ch]
            if m == "dead":
                adc[ch] = 0
            elif m == "stuck":
                adc[ch] = self.stuck[ch]
            elif m == "missing":
                adc[ch], mask = 0, mask & ~(1 << ch)
        self.last = list(adc)
        self.send(f"D,{self.boot},{self.seq},{self.us()},{mask:x},0,{self.period_ms},{adc[0]},{adc[1]},0,0,"
                  f"{touch},0,-1,0")
        self.seq += 1
        if self.gen and not self.diag_until:
            self.dac = int(min(4095, max(0, round(2048 + self.gen_sd * self.grng.standard_normal()))))


class Response:
    """apgi_response_box 2.x: timer-driven trials; reply format of common to b2_host.py."""

    def __init__(self, send):
        self.send = send
        self.rng = random.Random(1)
        self.pending = []

    def cmd(self, c):
        if c == "HELLO":
            return self.send("H,fw=sim_response 2.0,cyc_per_us=160,keys=D4;D7;D11;D12,stim=D6,loop=D5,tie_us=500,core=simulated,zephyr=simulated,built=simulated")
        kind, _, rest = c.partition(" ")
        v = [int(x) for x in rest.split(",")] if rest else []
        now = time.time()
        if kind == "LOOP" and len(v) in (4, 5):
            tid, fore, delay, key = v[:4]
            rt = delay + self.rng.randint(2, 6)
            when = now + fore / 1e6 + rt / 1e6 + 0.05
            self.pending.append((when, f"R,{tid},ok,{key},{rt},{self.rng.randint(1, 4)},0,1,"
                                       f"{fore},{fore + 200000},{fore + delay},1"))
        elif kind == "TRIAL" and len(v) == 4:
            tid, fore, stim, timeout = v
            rt = int(self.rng.gauss(260000, 30000))
            self.pending.append((now + fore / 1e6 + max(rt, stim * 1000) / 1e6 + 0.05,
                                 f"R,{tid},ok,0,{rt},{self.rng.randint(1, 4)},0,1,{fore},{fore + stim * 1000},0,1"))
        elif kind in ("LOOP", "TRIAL", "BOUNCE", "SIMUL"):
            if kind == "BOUNCE" and len(v) == 5:
                tid, fore, delay, key, n = v
                self.pending.append((now + fore / 1e6 + delay / 1e6 + 0.05,
                                     f"R,{tid},ok,{key},{delay + 3},1,0,1,{fore},{fore + 200000},{fore + delay},{n}"))
            elif kind == "SIMUL" and len(v) == 4:
                tid, fore, delay, mask = v
                self.pending.append((now + fore / 1e6 + delay / 1e6 + 0.05,
                                     f"R,{tid},tie,0,{delay + 3},1,0,2,{fore},{fore + 200000},{fore + delay},2"))
            else:
                self.send(f"R,{v[0] if v else -1},err_args,-1,0,0,0,0,0,0,0,0")

    def tick(self):
        now = time.time()
        for p in list(self.pending):
            if now >= p[0]:
                self.send(p[1])
                self.pending.remove(p)


class OneF:
    """apgi_one_over_f 2.x: HELLO read-only, START/STOP, ALPHA/SEED only while stopped."""

    def __init__(self, send):
        self.send = send
        self.t0 = time.time()
        self.alpha, self.seed, self.running, self.seq = 0.9, 12345, False, 0
        self.next = None
        self.tau = np.array([0.01, 0.1, 1, 10, 100])
        self.configure()

    def configure(self):
        self.nrng = np.random.default_rng(self.seed)
        w = self.tau ** (2 * self.alpha - 2)
        self.var = w / w.sum()
        self.a = np.exp(-0.001 / self.tau)
        self.s = np.sqrt(self.var * (1 - self.a ** 2))
        self.x = np.sqrt(self.var) * self.nrng.standard_normal(5)

    def cmd(self, c):
        if c == "HELLO":
            return self.send(f"H,fw=sim_one_over_f 2.0,alpha={self.alpha:.3f},seed={self.seed},K=5,"
                             f"tau_min=0.01,tau_max=100,running={int(self.running)},core=simulated,zephyr=simulated,built=simulated")
        if c == "START":
            self.configure()
            self.running, self.seq, self.next = True, 0, time.time()
            return self.send("A,START,ok")
        if c == "STOP":
            self.running = False
            return self.send("A,STOP,ok")
        if self.running:
            return self.send(f"A,{c},err,running")
        if c.startswith("ALPHA:"):
            self.alpha = float(c[6:])
            return self.send("A,ALPHA,ok")
        if c.startswith("SEED:"):
            self.seed = int(c[5:])
            return self.send("A,SEED,ok")

    def tick(self):
        if not self.running or time.time() < self.next:
            return
        self.next += 0.01
        blk = 0.0
        for _ in range(10):
            self.x = self.a * self.x + self.s * self.nrng.standard_normal(5)
            blk += self.x.sum()
        self.send(f"N,{self.seq},{int((time.time() - self.t0) * 1000)},{blk / 10:.6f}")
        self.seq += 1


class Homeostat:
    """apgi_homeostat 1.x (C5 is not yet rebuilt)."""

    def __init__(self, send):
        self.send, self.rng = send, random.Random(1)
        self.t0, self.temp, self.fan, self.heat, self.last_cmd = time.time(), 22.0, 0, 0, time.time()
        self.next = time.time()

    def cmd(self, c):
        self.last_cmd = time.time()
        if c == "HELLO":
            self.send("H,sim_homeostat,period_ms=100,cyc_per_us=160.00,core=simulated,zephyr=simulated,built=simulated")
        elif c.startswith(("FAN:", "HEAT:")):
            k, v = c.split(":")
            if k == "FAN":
                self.fan = int(v)
            else:
                self.heat = int(v)

    def tick(self):
        if time.time() < self.next:
            return
        self.next += 0.1
        fault = 3 if time.time() - self.last_cmd > 5 else 0
        h = 0 if fault else self.heat
        self.temp += 0.1 * ((22.0 + 8.0 * h / 255 - 3.0 * self.fan / 255 - self.temp) / 20.0)
        self.send(f"T,{int((time.time() - self.t0) * 1000)},2000,{self.temp + self.rng.gauss(0, 0.02):.2f},"
                  f"{self.fan},{h},{fault}")


def main():
    mode = sys.argv[1]
    master, slave = os.openpty()
    tty.setraw(slave)
    print(os.ttyname(slave), flush=True)

    def send(line):
        os.write(master, (line + "\n").encode())

    dev = {"hub": lambda: Hub(send, "hub"), "viz": lambda: Hub(send, "viz"), "response": lambda: Response(send),
           "onef": lambda: OneF(send), "homeostat": lambda: Homeostat(send)}[mode]()
    if mode in ("hub", "viz"):
        dev.hello()
    buf = b""
    while True:
        r, _, _ = select.select([master], [], [], 0.001)
        if r:
            try:
                buf += os.read(master, 1024)
            except OSError:
                return
            *lines, buf = buf.split(b"\n")
            for raw in lines:
                c = raw.decode(errors="replace").strip()
                if c:
                    dev.cmd(c)
        dev.tick()


if __name__ == "__main__":
    main()
