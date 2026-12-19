"""bench_sim.py - software stand-in for the UNO Q running apgi_bench.ino.

SimLink has the interface of common/apgi_link.Link (send, read_lines, close)
and speaks the sketch's protocol, using bench_gen.py for the codes. The
analogue path DAC -> 1 kOhm -> ADC is modelled with a gain and offset error,
a small bow (INL), crosstalk, Gaussian noise, rail compression and timing
jitter, so every analysis path of a0_bench.py can be exercised without a board.
The numbers are plausible guesses, not measurements of a real UNO Q.
"""
from __future__ import annotations

import numpy as np

import bench_gen as G


class AnalogModel:
    def __init__(self, seed=7, noise_lsb=1.3, gain=(0.996, 1.003), offset=(4.0, -3.0), inl_lsb=2.5,
                 crosstalk=0.0015, rail_lo=55, rail_hi=4040, jitter_us=12.0, loss_prob=0.0):
        self.rng = np.random.default_rng(seed)
        self.noise, self.gain, self.offset = noise_lsb, gain, offset
        self.inl, self.xt, self.lo, self.hi = inl_lsb, crosstalk, rail_lo, rail_hi
        self.jitter, self.loss = jitter_us, loss_prob

    def read(self, d0, d1):
        out = []
        for c, (d, other) in enumerate(((d0, d1), (d1, d0))):
            v = min(max(d, self.lo), self.hi)                     # DAC output buffer cannot reach the rails
            v = self.gain[c] * v + self.offset[c] + self.inl * np.sin(np.pi * v / 4095.0)
            v += self.xt * (other - 2048) + self.noise * self.rng.standard_normal()
            out.append(int(min(4095, max(0, round(v)))))
        return out


class SimLink:
    """In-process MCU. Each read_lines() call releases up to `burst` sample lines."""

    def __init__(self, analog=None, burst=250):
        self.a = analog or AnalogModel()
        self.burst = burst
        self.out = ["H,apgi_bench 1.0 (simulated),dac_bits=12,adc_bits=12,settle_us=50,max_seg=16,cyc_per_us=160.00,core=simulated,zephyr=simulated,built=simulated"]
        self.seed, self.segs, self.play = 1, [], None
        self.t_us = 123456

    def send(self, cmd):
        if cmd == "HELLO":
            self.out.append(self.out[0] if self.out and self.out[0].startswith("H,") else "H,apgi_bench 1.0 (simulated)")
        elif cmd.startswith("PLAN,"):
            self.seed, self.segs, self.play = int(cmd[5:]) & G.MASK, [], None
            self.out.append("A,-1")
        elif cmd.startswith("SEG,"):
            v = [int(x) for x in cmd[4:].split(",")]
            if len(v) != 20:
                self.out.append("X,bad_seg")
                return
            ch = [G.Chan(*v[6:13]), G.Chan(*v[13:20])]
            self.segs.append(G.Seg(v[0], ch[0], ch[1], v[1], v[2], v[3], v[4], v[5]))
            self.out.append(f"A,{len(self.segs) - 1}")
        elif cmd == "GO":
            e = G.expand(self.seed, self.segs)
            self.play = dict(e=e, k=0, sent=0, frozen=[None, None], seg=-1)
            self.out.append(f"G,{len(e.d0)}")
            self.t_us += 20000
        elif cmd == "ABORT" and self.play:
            self._finish()

    def _finish(self):
        p = self.play
        n = len(p["e"].d0)
        self.out.append(f"E,{n},{p['sent']},{int(p['e'].dropped[:p['k']].sum())},0")
        self.play = None

    def _step(self):
        p, e = self.play, self.play["e"]
        k = p["k"]
        if e.seg[k] != p["seg"]:
            p["seg"], p["frozen"] = e.seg[k], [None, None]
        if k:
            self.t_us += int(e.period_us[k] + self.a.jitter * self.a.rng.standard_normal())
        a0, a1 = self.a.read(int(e.d0[k]), int(e.d1[k]))
        if e.freeze0[k]:
            p["frozen"][0] = a0 if p["frozen"][0] is None else p["frozen"][0]
            a0 = p["frozen"][0]
        if e.freeze1[k]:
            p["frozen"][1] = a1 if p["frozen"][1] is None else p["frozen"][1]
            a1 = p["frozen"][1]
        if not e.dropped[k]:
            p["sent"] += 1
            if not (self.a.loss and self.a.rng.random() < self.a.loss):      # line lost on the link
                self.out.append(f"S,{k},{self.t_us & G.MASK},{e.d0[k]},{e.d1[k]},{a0},{a1}")
        p["k"] += 1
        if p["k"] >= len(e.d0):
            self._finish()

    def read_lines(self):
        for _ in range(self.burst):
            if not self.play:
                break
            self._step()
        out, self.out = self.out, []
        return out

    def close(self):
        pass
