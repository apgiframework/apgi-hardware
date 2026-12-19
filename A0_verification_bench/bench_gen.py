"""bench_gen.py - Python twin of apgi_bench/bench_gen.h (bit-exact).

Generates, for a plan, the DAC codes the MCU will play, which samples it will
deliberately drop, which ADC readings it will freeze and the nominal period of
every sample. tests/test_gen.py compiles bench_gen.h with g++ and checks that
both produce identical sequences.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

K_CONST, K_GAUSS, K_PULSE, K_RPULSE, K_STAIR = 0, 1, 2, 3, 4
F_FREEZE0, F_FREEZE1 = 1, 2
MASK = 0xFFFFFFFF
MAX_SEG = 16


@dataclass
class Chan:
    kind: int = K_CONST
    a: int = 2048
    b: int = 0
    c: int = 0
    d: int = 0
    e: int = 0
    f: int = 0

    def ints(self):
        return [self.kind, self.a, self.b, self.c, self.d, self.e, self.f]


def const(level=2048):
    return Chan(K_CONST, level)


def gauss(mean=2048, sd=200):
    return Chan(K_GAUSS, mean, sd)


def pulse(mean=2048, sd=200, amp=800, period=100, width=10, alternate=False):
    return Chan(K_PULSE, mean, sd, amp, period, width, int(alternate))


def stair(first=128, step=124, per_level=25, levels=32):
    return Chan(K_STAIR, first, step, per_level, levels)


def rpulse(mean=2048, sd=200, amp=800, gap_min=30, gap_max=300, width=8):
    return Chan(K_RPULSE, mean, sd, amp, gap_min, gap_max, width)


@dataclass
class Seg:
    n: int
    ch0: Chan
    ch1: Chan
    period_us: int = 10000
    jitter_us: int = 0
    flags: int = 0
    drop_every: int = 0
    drop_len: int = 0
    label: str = ""

    def ints(self):
        return [self.n, self.period_us, self.jitter_us, self.flags, self.drop_every, self.drop_len,
                *self.ch0.ints(), *self.ch1.ints()]

    def command(self):
        return "SEG," + ",".join(str(v) for v in self.ints())


class XorShift32:
    def __init__(self, seed):
        self.s = (seed & MASK) or 0x9E3779B9

    def next(self):
        x = self.s
        x ^= (x << 13) & MASK
        x ^= x >> 17
        x ^= (x << 5) & MASK
        self.s = x
        return x


def gauss12(r):
    return sum(r.next() >> 20 for _ in range(12)) - 24570


class ChanGen:
    def __init__(self, seed):
        self.rng = XorShift32(seed)
        self.j = self.gap = self.left = 0

    def draw_gap(self, c):
        span = (c.e - c.d + 1) & MASK
        return c.d + (self.rng.next() % span if span else 0)

    def begin(self, c):
        self.j = self.left = self.gap = 0
        if c.kind == K_RPULSE:
            self.gap = self.draw_gap(c)

    def next(self, c):
        v = c.a
        self.pulse = 0                      # Python-only bookkeeping: sign of the pulse in this sample
        if c.kind == K_STAIR:
            if c.c > 0 and c.d > 0:
                v += c.b * ((self.j // c.c) % c.d)
        elif c.kind != K_CONST:
            v += (gauss12(self.rng) * c.b + 2048) >> 12      # Python >> floors, like the ARM arithmetic shift
        if c.kind == K_PULSE and c.d > 0:
            if self.j % c.d >= c.d - c.e:
                self.pulse = -1 if (c.f and (self.j // c.d) & 1) else 1
                v += self.pulse * c.c
        elif c.kind == K_RPULSE:
            if self.left > 0:
                v += c.c
                self.pulse = 1
                self.left -= 1
            elif self.gap <= 0:
                v += c.c
                self.pulse = 1
                self.left = c.f - 1
                self.gap = self.draw_gap(c)
            else:
                self.gap -= 1
        self.j += 1
        return min(4095, max(0, v))


def chan_seed(seed, c):
    return (seed + 0x9E3779B9 * (c + 1)) & MASK


def timing_seed(seed):
    return (seed ^ 0x5BD1E995) & MASK


def seg_period(s, trng):
    if not s.jitter_us:
        return s.period_us
    span = 2 * s.jitter_us + 1
    return s.period_us + (trng.next() % span) - s.jitter_us


@dataclass
class Expected:
    d0: np.ndarray
    d1: np.ndarray
    dropped: np.ndarray        # bool, sample generated and measured but not sent
    freeze0: np.ndarray        # bool, reported A2 value latched
    freeze1: np.ndarray
    seg: np.ndarray            # segment index of each sample
    period_us: np.ndarray      # interval before this sample (nominal incl. jitter)
    pulse0: np.ndarray         # sign of the deterministic pulse on each channel (0 = none)
    pulse1: np.ndarray
    seg_start: list = field(default_factory=list)


def expand(seed, segs):
    """Replay the plan exactly as the firmware will."""
    if len(segs) > MAX_SEG:
        raise ValueError(f"at most {MAX_SEG} segments per plan")
    g = [ChanGen(chan_seed(seed, 0)), ChanGen(chan_seed(seed, 1))]
    t = XorShift32(timing_seed(seed))
    d0, d1, dr, f0, f1, sg, per, starts, p0, p1 = [], [], [], [], [], [], [], [], [], []
    for si, s in enumerate(segs):
        starts.append(len(d0))
        g[0].begin(s.ch0)
        g[1].begin(s.ch1)
        p = seg_period(s, t)
        for j in range(s.n):
            d0.append(g[0].next(s.ch0))
            d1.append(g[1].next(s.ch1))
            p0.append(g[0].pulse)
            p1.append(g[1].pulse)
            dr.append(s.drop_every > 0 and j % s.drop_every >= s.drop_every - s.drop_len)
            f0.append(bool(s.flags & F_FREEZE0))
            f1.append(bool(s.flags & F_FREEZE1))
            sg.append(si)
            per.append(p)
            if j + 1 < s.n:
                p = seg_period(s, t)
    a = np.asarray
    return Expected(a(d0, np.int32), a(d1, np.int32), a(dr, bool), a(f0, bool), a(f1, bool),
                    a(sg, np.int16), a(per, np.int64), a(p0, np.int8), a(p1, np.int8), starts)
