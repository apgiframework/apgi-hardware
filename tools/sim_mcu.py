#!/usr/bin/env python3
"""Simulated UNO Q MCU for testing the Linux host programs without hardware.

python3 sim_mcu.py hub|response|onef|homeostat|viz
Prints the pseudo-terminal path; pass it to a host with --port <path>.
The simulator speaks each firmware's line protocol with made-up but plausible data.
"""
import os
import random
import select
import sys
import time
import tty

import numpy as np


def main():
    mode = sys.argv[1]
    master, slave = os.openpty()
    tty.setraw(slave)
    print(os.ttyname(slave), flush=True)
    rng = random.Random(1)
    t0 = time.time()
    buf = b""
    period = {"hub": 0.01, "onef": 0.01, "homeostat": 0.1, "viz": 0.02, "response": None}[mode]
    nxt = time.time()
    temp, fan, heat, last_cmd = 22.0, 0, 0, time.time()
    x_ou = np.zeros(5); tau = np.array([0.01, 0.1, 1, 10, 100]); a = np.exp(-0.001 / tau)
    w = tau ** (-0.2); var = w / w.sum(); s = np.sqrt(var * (1 - a * a)); nrng = np.random.default_rng(2)
    pending = []

    def send(line):
        os.write(master, (line + "\n").encode())

    def ms():
        return int((time.time() - t0) * 1000) & 0xFFFFFFFF

    while True:
        r, _, _ = select.select([master], [], [], 0.002)
        if r:
            try:
                buf += os.read(master, 1024)
            except OSError:
                return
            *lines, buf = buf.split(b"\n")
            for raw in lines:
                cmd = raw.decode().strip()
                last_cmd = time.time()
                if cmd == "HELLO":
                    send(f"H,sim_{mode},period_ms=10,cyc_per_us=160.00")
                elif cmd.startswith(("FAN:", "HEAT:")):
                    k, v = cmd.split(":")
                    if k == "FAN": fan = int(v)
                    else: heat = int(v)
                elif cmd.startswith(("TRIAL ", "LOOP ")):
                    parts = cmd.split(" ", 1)[1].split(",")
                    i, fore = int(parts[0]), int(parts[1])
                    if cmd.startswith("LOOP"):
                        rt = int(parts[2]) + rng.randint(2, 6)
                    else:
                        rt = int(rng.gauss(260000, 30000))
                    pending.append((time.time() + fore / 1e6 + rt / 1e6, f"R,{i},0,{rt},{rng.randint(1,4)},0"))
        now = time.time()
        for p in list(pending):
            if now >= p[0]:
                send(p[1]); pending.remove(p)
        if period and now >= nxt:
            nxt += period
            t = now - t0
            if mode == "hub":
                light = 0.5 + 0.3 * (int(t / 4) % 2) + rng.gauss(0, 0.003)
                touch = 1 if int(t / 7) % 3 == 0 else 0
                send(f"D,{ms()},{light:.4f},0.5000,{touch},0.4800,{0.2+rng.gauss(0,0.005):.4f},"
                     f"{rng.choice([0,0,0,1]) if t>40 else 0},{int(800+rng.gauss(0,5))}")
            elif mode == "onef":
                blk = 0.0
                for _ in range(10):
                    x_ou = a * x_ou + s * nrng.standard_normal(5); blk += x_ou.sum()
                send(f"N,{ms()},{blk/10:.5f}")
            elif mode == "viz":
                send(f"V,{ms()},0.5,0.4,0,0.1,0.12,0.55,0.54,{int(t/3)}")
            elif mode == "homeostat":
                fault = 3 if now - last_cmd > 5 else 0
                h = 0 if fault else heat
                temp += 0.1 * ((22.0 + 8.0 * h / 255 - 3.0 * fan / 255 - temp) / 20.0)
                send(f"T,{ms()},2000,{temp+rng.gauss(0,0.02):.2f},{fan},{h},{fault}")


if __name__ == "__main__":
    main()
