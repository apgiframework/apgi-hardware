#!/usr/bin/env python3
"""C3 analysis: DFA exponent and spectral slope of a recorded 1/f run.

Record (30-60 min recommended):
    python3 ../common/log_lines.py --prefix N --columns mcu_ms,x --name c3
Analyse:
    python3 c3_analyze.py logs/c3_YYYYmmdd_HHMMSS.csv --alpha-target 0.9

Pre-registered analysis band (fixed before looking at data):
    DFA scales 0.5 .. 50 s;  spectral band 0.01 .. 2 Hz
Prediction for weights tau^(2a-2): alpha_DFA ~ a, beta ~ 2a - 1 (with ripple: 1 process per decade).
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from dfa import alpha_dfa, spectral_slope, read_log  # noqa: E402

DFA_S = (0.5, 50.0)
PSD_F = (0.01, 2.0)


def load(path):
    d = read_log(path)
    return d["mcu_ms"] / 1000.0, d["x"]


def analyse(t, x, alpha_target, png=None):
    fs = 1.0 / np.median(np.diff(t))
    gaps = int(np.sum(np.diff(t) > 1.5 / fs))
    dur = t[-1] - t[0]
    a, sc, F = alpha_dfa(x, smin=int(DFA_S[0] * fs), smax=min(int(DFA_S[1] * fs), len(x) // 4))
    b, f, P = spectral_slope(x, fs, *PSD_F)
    print(f"duration {dur/60:.1f} min at {fs:.1f} Hz, {gaps} gaps in the log")
    print(f"alpha_DFA = {a:.3f}   (target {alpha_target:.2f})")
    print(f"beta      = {b:.3f}   (target {2*alpha_target-1:.2f}, implied alpha {(b+1)/2:.3f})")
    if dur < 4 * DFA_S[1]:
        print("WARNING: recording shorter than 4x the largest DFA scale; record longer.")
    if png:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 2, figsize=(10, 4))
        ax[0].loglog(sc / fs, F, "o-"); ax[0].set_xlabel("scale (s)"); ax[0].set_ylabel("F(n)")
        ax[0].set_title(f"DFA alpha={a:.3f}")
        m = (f > 0)
        ax[1].loglog(f[m], P[m], lw=0.7); ax[1].axvspan(*PSD_F, alpha=0.15)
        ax[1].set_xlabel("Hz"); ax[1].set_title(f"PSD slope beta={b:.3f}")
        fig.tight_layout(); fig.savefig(png, dpi=100); print(f"wrote {png}")
    return a, b


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv")
    ap.add_argument("--alpha-target", type=float, default=0.9)
    ap.add_argument("--png", default="c3_result.png")
    a = ap.parse_args()
    t, x = load(a.csv)
    analyse(t, x, a.alpha_target, a.png)


if __name__ == "__main__":
    main()
