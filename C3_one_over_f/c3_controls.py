#!/usr/bin/env python3
"""C3 negative and positive controls for the break search (master plan section C3).

    python3 c3_controls.py [--seeds 20] [--seconds 400]

Synthetic traces at 100 Hz, each analysed with exactly the rule in c3_analyze.py:
  known_break   power law with slope 0.8 below 3.2 Hz and 2.0 above   (should detect, f_b ~ 3.2)
  no_break      single power law, slope 0.8                            (false-break rate)
  shuffled      a known_break trace with its samples shuffled (white)  (false-break rate)
  leaky         one Ornstein-Uhlenbeck process, tau = 1/(2 pi 3.2 Hz)  (a knee, not a break:
                                                                         'broken' should not win)
  ou_sum        the C3 firmware's generator (alpha 0.9)                (legacy positive control)
Synthetic repeats are controls; they are never qualifying empirical datasets for SSOT H8.
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c3_analyze import analyse  # noqa: E402

FS = 100.0


def spectral(n, rng, slope_lo, slope_hi=None, fb=3.2):
    f = np.fft.rfftfreq(n, 1 / FS)
    f[0] = f[1]
    amp = f ** (-slope_lo / 2)
    if slope_hi is not None:
        hi = f > fb
        amp[hi] = (fb ** (-slope_lo / 2)) * (f[hi] / fb) ** (-slope_hi / 2)
    ph = np.exp(2j * np.pi * rng.random(len(f)))
    x = np.fft.irfft(amp * ph * rng.rayleigh(1.0, len(f)), n)
    return (x - x.mean()) / x.std()


def leaky(n, rng, fk=3.2):
    tau = 1 / (2 * np.pi * fk)
    a = np.exp(-1 / FS / tau)
    from scipy.signal import lfilter
    return lfilter([1.0], [1.0, -a], rng.standard_normal(n))


def ou_sum(n, rng, alpha=0.9):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from c3_selftest import ou_sum as gen
    return gen(alpha, n / FS / 60, int(rng.integers(1 << 31)))[1][:n]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--seconds", type=float, default=400)
    a = ap.parse_args()
    n = int(a.seconds * FS)
    kinds = {"known_break": lambda r: spectral(n, r, 0.8, 2.0),
             "no_break": lambda r: spectral(n, r, 0.8),
             "shuffled": lambda r: r.permutation(spectral(n, r, 0.8, 2.0)),
             "leaky": lambda r: leaky(n, r),
             "ou_sum": lambda r: ou_sum(n, r)}
    print(f"{a.seeds} seeds x {a.seconds:.0f} s at {FS:.0f} Hz per control\n")
    print(f"{'control':13s}{'detected':>10s}{'best: single/broken/knee':>28s}{'f_break median':>16s}{'alpha':>8s}")
    rates = {}
    for name, gen in kinds.items():
        det, best, fbs, al = 0, {"single": 0, "broken": 0, "knee": 0}, [], []
        for s in range(a.seeds):
            r = analyse(gen(np.random.default_rng(1000 * hash(name) % 99991 + s)), FS, name, quiet=True)
            bs = r["bs"]
            det += bs["detected"]
            best[bs["best"]] += 1
            fbs.append(bs["f_break"])
            al.append(r["alpha"])
        rates[name] = det / a.seeds
        print(f"{name:13s}{det:>5d}/{a.seeds:<4d}{best['single']:>14d}/{best['broken']}/{best['knee']:<10d}"
              f"{np.median(fbs):>12.2f} Hz{np.median(al):>8.3f}")
    fbr = (rates["no_break"] + rates["shuffled"]) / 2
    print(f"\nfalse-break rate (no_break + shuffled): {fbr:.1%}   "
          f"detection rate on known_break: {rates['known_break']:.1%}   "
          f"single leaky process called a break: {rates['leaky']:.1%}")
    print("Quote these with any break reported from real data.")


if __name__ == "__main__":
    main()
