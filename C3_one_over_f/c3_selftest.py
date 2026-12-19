#!/usr/bin/env python3
"""C3 self-test: checks the DFA/PSD estimators and the OU-sum construction offline.

python3 c3_selftest.py          (no board needed, about 1 minute)
For the break-search controls (known breaks, no-break surrogates, shuffles, a leaky process)
run c3_controls.py.

1. white noise           -> alpha ~ 0.5
2. random walk           -> alpha ~ 1.5
3. firmware algorithm    -> alpha ~ target, for targets 0.9 and 1.0
   (same exact OU update, 1 kHz, 10 ms block means, 40 simulated minutes)
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dfa import alpha_dfa  # noqa: E402
from c3_analyze import analyse  # noqa: E402

TAU = np.array([0.01, 0.1, 1.0, 10.0, 100.0])


def ou_sum(alpha, minutes, seed):
    rng = np.random.default_rng(seed)
    dt, n = 1e-3, int(minutes * 60 * 1000)
    w = TAU ** (2 * alpha - 2); var = w / w.sum()
    a = np.exp(-dt / TAU); s = np.sqrt(var * (1 - a * a))
    from scipy.signal import lfilter
    total = np.zeros(n)
    for l in range(len(TAU)):
        e = s[l] * rng.standard_normal(n)
        total += lfilter([1.0], [1.0, -a[l]], e, zi=[a[l] * np.sqrt(var[l]) * rng.standard_normal()])[0]
    blocks = total[: n // 10 * 10].reshape(-1, 10).mean(axis=1)    # 100 Hz block means
    t = np.arange(len(blocks)) * 0.01
    return t, blocks


def main():
    rng = np.random.default_rng(0)
    wn = rng.standard_normal(100000)
    print(f"white noise:  alpha = {alpha_dfa(wn, 50, 25000)[0]:.3f}  (expect ~0.50)")
    print(f"random walk:  alpha = {alpha_dfa(np.cumsum(wn), 50, 25000)[0]:.3f}  (expect ~1.50)")
    for target in (0.9, 1.0):
        print(f"\nOU sum, target alpha {target}:")
        t, x = ou_sum(target, 40, seed=12345)
        r = analyse(x, 100.0, f"OU sum, target {target}")
        print(f"  target alpha {target}: got {r['alpha']:.3f}")


if __name__ == "__main__":
    main()
