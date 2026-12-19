#!/usr/bin/env python3
"""C3 spectral analysis, version 2 (master plan section C3).

    python3 c3_analyze.py logs/c3_X.csv                      generator recording (column x)
    python3 c3_analyze.py ../A1_split_brain_hil/logs/a1_live_X_rows.csv --column theta_post
    python3 c3_analyze.py ... --column S_post | B | x_e      analyse each separately, never pooled
    python3 c3_analyze.py --h8 run1.csv run2.csv --column theta_post     SSOT H8 verdict

Prespecified analysis (fixed before looking at data):
  legacy slope check   DFA scales 0.5 .. 50 s; PSD slope 0.01 .. 2 Hz (omits the proposed 3.2 Hz
                       crossover; kept only for continuity with version 1)
  break search         0.2 .. 15 Hz at 100 Hz sampling. Three models fitted to log PSD:
                         single   log P = a - b log f
                         broken   continuous two-slope line, break f_b on a log grid 0.4 .. 10 Hz
                         knee     log P = log A - log(1 + (f/f_k)^beta)   (a single leaky process
                                  has beta = 2)
                       compared on held-out data: the recording is cut into 4 contiguous parts;
                       each model is fitted on 3 and scored (mean squared log error) on the 4th.
                       A break is DETECTED when "broken" beats both "single" and "knee" by at
                       least 5% in mean held-out error (a single leaky process is a knee, not a break). The false-break rate of this rule is
                       measured by c3_controls.py; quote it with every result.
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from dfa import alpha_dfa, spectral_slope  # noqa: E402

DFA_S = (0.5, 50.0)
PSD_F = (0.01, 2.0)
BREAK_BAND = (0.2, 15.0)
BREAK_GRID = np.logspace(np.log10(0.4), np.log10(10.0), 40)
BETA_GRID = np.arange(0.5, 4.01, 0.1)
N_FOLDS = 4
MARGIN = 0.95
N_BINS = 40


# ----------------------------------------------------------------------------- loading
def load(path, column="x"):
    """Returns (x, fs, meta). Generator logs: N lines (seq, ms, x). A1/A5 rows logs: the longest
    segment of the chosen column on the model tick grid (never across a segment split)."""
    meta, rows, cols = {}, [], None
    with open(path) as f:
        for ln in f:
            if ln.startswith("#"):
                if "=" in ln:
                    k, v = ln[1:].strip().split("=", 1)
                    meta[k] = v
                continue
            if cols is None:
                cols = ln.strip().split(",")
                continue
            rows.append(ln.rstrip("\n").split(","))
    if "seq" in cols:                                     # c3_record.py output
        seq = np.array([int(r[cols.index("seq")]) for r in rows])
        x = np.array([float(r[cols.index(column)]) for r in rows])
        gaps = int(np.sum(np.diff(seq) != 1))
        meta["gaps"] = gaps
        return x, 100.0, meta
    dt = float(meta.get("dt", 0.01))
    ci, si = cols.index(column), cols.index("seg")
    segs = {}
    for r in rows:
        if r[ci] != "":
            segs.setdefault(r[si], []).append(float(r[ci]))
    best = max(segs.values(), key=len)
    meta["segments"] = len(segs)
    return np.array(best), 1.0 / dt, meta


# ----------------------------------------------------------------------------- spectra and models
def log_psd(x, fs, nperseg=2048):
    from scipy.signal import welch
    f, P = welch(x - np.mean(x), fs=fs, nperseg=min(nperseg, len(x)))
    band = (f >= BREAK_BAND[0]) & (f <= min(BREAK_BAND[1], fs / 2 * 0.9)) & (P > 0)
    f, P = f[band], P[band]
    edges = np.logspace(np.log10(f[0]), np.log10(f[-1]), N_BINS + 1)
    lf, lp = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (f >= lo) & (f < hi)
        if m.any():
            lf.append(np.log10(np.mean(f[m])))
            lp.append(np.mean(np.log10(P[m])))
    return np.array(lf), np.array(lp)


def fit_single(lf, lp):
    A = np.vstack([np.ones_like(lf), lf]).T
    c, *_ = np.linalg.lstsq(A, lp, rcond=None)
    return ("single", c), A @ c


def pred_single(c, lf):
    return c[0] + c[1] * lf


def fit_broken(lf, lp):
    best = None
    for fb in BREAK_GRID:
        lb = np.log10(fb)
        if not (lf[2] < lb < lf[-3]):
            continue
        A = np.vstack([np.ones_like(lf), lf, np.maximum(lf - lb, 0.0)]).T
        c, *_ = np.linalg.lstsq(A, lp, rcond=None)
        e = np.mean((A @ c - lp) ** 2)
        if best is None or e < best[0]:
            best = (e, fb, c)
    return ("broken", (best[1], best[2]))


def pred_broken(par, lf):
    fb, c = par
    return c[0] + c[1] * lf + c[2] * np.maximum(lf - np.log10(fb), 0.0)


def fit_knee(lf, lp):
    f = 10 ** lf
    best = None
    for fk in BREAK_GRID:
        for b in BETA_GRID:
            g = -np.log10(1 + (f / fk) ** b)
            la = np.mean(lp - g)
            e = np.mean((la + g - lp) ** 2)
            if best is None or e < best[0]:
                best = (e, fk, b, la)
    return ("knee", best[1:])


def pred_knee(par, lf):
    fk, b, la = par
    return la - np.log10(1 + (10 ** lf / fk) ** b)


FITS = {"single": (lambda lf, lp: fit_single(lf, lp)[0][1], pred_single),
        "broken": (lambda lf, lp: fit_broken(lf, lp)[1], pred_broken),
        "knee": (lambda lf, lp: fit_knee(lf, lp)[1], pred_knee)}


def break_search(x, fs):
    """Held-out comparison of single, broken and knee spectra. Returns a dict."""
    n = len(x) // N_FOLDS
    if n < 2048:
        raise ValueError(f"need at least {N_FOLDS * 2048 / fs:.0f} s of data for the break search")
    parts = [log_psd(x[i * n:(i + 1) * n], fs) for i in range(N_FOLDS)]
    L = min(len(p[0]) for p in parts)
    parts = [(p[0][:L], p[1][:L]) for p in parts]
    err = {m: [] for m in FITS}
    fbs = []
    for k in range(N_FOLDS):
        train_lf = parts[0][0]
        train_lp = np.mean([parts[j][1] for j in range(N_FOLDS) if j != k], axis=0)
        test_lp = parts[k][1]
        for m, (fit, pred) in FITS.items():
            par = fit(train_lf, train_lp)
            err[m].append(float(np.mean((pred(par, train_lf) - test_lp) ** 2)))
            if m == "broken":
                fbs.append(par[0])
    mean_err = {m: float(np.mean(v)) for m, v in err.items()}
    best = min(mean_err, key=mean_err.get)
    lf, lp = log_psd(x, fs)
    whole = {m: fit(lf, lp) for m, (fit, _) in FITS.items()}
    fb, c = whole["broken"]
    detected = mean_err["broken"] < MARGIN * min(mean_err["single"], mean_err["knee"])
    return dict(mean_err=mean_err, best=best, detected=detected, f_break=fb, f_break_folds=fbs,
                slope_low=-c[1], slope_high=-(c[1] + c[2]), knee=whole["knee"], single_slope=-whole["single"][1])


# ----------------------------------------------------------------------------- reports
def analyse(x, fs, label="", png=None, quiet=False):
    out = {}
    dur = len(x) / fs
    smax = min(int(DFA_S[1] * fs), len(x) // 4)
    try:
        out["alpha"], sc, F = alpha_dfa(x, smin=int(DFA_S[0] * fs), smax=smax)
    except ValueError as e:
        out["alpha"], sc, F = float("nan"), None, None
        print(f"DFA: {e}")
    try:
        out["beta_legacy"], f, P = spectral_slope(x, fs, *PSD_F)
    except ValueError:
        out["beta_legacy"], f, P = float("nan"), None, None
    try:
        out["bs"] = break_search(x, fs)
    except ValueError as e:
        out["bs"] = None
        print(f"break search: {e}")
    if not quiet:
        print(f"{label}: {dur:.0f} s at {fs:.0f} Hz")
        print(f"  legacy: alpha_DFA {out['alpha']:.3f} (0.5-50 s), PSD slope {out['beta_legacy']:.3f} (0.01-2 Hz)")
        bs = out["bs"]
        if bs:
            me = bs["mean_err"]
            print(f"  break search 0.2-15 Hz, held-out log-PSD error: single {me['single']:.4f}, "
                  f"broken {me['broken']:.4f}, knee {me['knee']:.4f} -> best {bs['best']}")
            print(f"  broken fit: f_break {bs['f_break']:.2f} Hz (folds {', '.join(f'{v:.2f}' for v in bs['f_break_folds'])}),"
                  f" slopes {bs['slope_low']:.2f} below / {bs['slope_high']:.2f} above")
            print(f"  knee fit: f_k {bs['knee'][0]:.2f} Hz, beta {bs['knee'][1]:.2f}")
            print(f"  BREAK {'DETECTED' if bs['detected'] else 'NOT DETECTED'} (rule: broken >= 5% better than single "
                  "and knee; quote the false-break rate from c3_controls.py)")
        if dur < 4 * DFA_S[1]:
            print("  WARNING: shorter than 4x the largest DFA scale; record longer.")
    if png and sc is not None:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 2, figsize=(10, 4))
        ax[0].loglog(sc / fs, F, "o-"); ax[0].set_xlabel("scale (s)"); ax[0].set_ylabel("F(n)")
        ax[0].set_title(f"DFA alpha={out['alpha']:.3f}")
        if f is not None:
            m = f > 0
            ax[1].loglog(f[m], P[m], lw=0.7, color="0.4")
            ax[1].axvspan(*BREAK_BAND, alpha=0.08)
        ax[1].set_xlabel("Hz"); ax[1].set_title(label)
        fig.tight_layout(); fig.savefig(png, dpi=100); print(f"  wrote {png}")
    return out


def h8(paths, column, empirical):
    """SSOT H8: two qualifying datasets of >= 400 s, exponent 0.85-0.95; fails on alpha < 0.70 in two
    datasets or an absent crossover. Synthetic (generator or simulator) recordings never qualify."""
    print("SSOT H8 check")
    qual, low, cross = 0, 0, 0
    for p in paths:
        x, fs, meta = load(p, column)
        synthetic = "one_over_f" in meta.get("firmware", "") or "sim" in meta.get("firmware", "") \
            or not empirical
        r = analyse(x, fs, os.path.basename(p), quiet=True)
        dur = len(x) / fs
        ok = dur >= 400 and 0.85 <= r["alpha"] <= 0.95 and not synthetic
        qual += ok
        low += r["alpha"] < 0.70
        cross += bool(r["bs"] and r["bs"]["detected"])
        print(f"  {os.path.basename(p)}: {dur:.0f} s, alpha {r['alpha']:.3f}, crossover "
              f"{'yes' if r['bs'] and r['bs']['detected'] else 'no'}"
              + ("  [synthetic: not a qualifying empirical dataset]" if synthetic else "")
              + ("  QUALIFIES" if ok else ""))
    if low >= 2:
        verdict = "FAIL (alpha < 0.70 in two datasets)"
    elif qual >= 2 and cross >= 2:
        verdict = "SUPPORTED (two qualifying datasets with a crossover)"
    elif qual >= 2:
        verdict = "FAIL (crossover absent)"
    else:
        verdict = f"NOT EVALUABLE ({qual} qualifying empirical dataset(s); need two of >= 400 s)"
    print(f"  H8 verdict: {verdict}")
    return verdict


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="*")
    ap.add_argument("--column", default="x")
    ap.add_argument("--png", default=None)
    ap.add_argument("--h8", action="store_true", help="evaluate SSOT H8 over the given files")
    ap.add_argument("--empirical", action="store_true", help="the files are empirical recordings")
    a = ap.parse_args()
    if not a.csv:
        ap.error("give at least one file")
    if a.h8:
        h8(a.csv, a.column, a.empirical)
        return
    for p in a.csv:
        x, fs, meta = load(p, a.column)
        if meta.get("gaps"):
            print(f"WARNING: {meta['gaps']} sequence gaps in {p}")
        analyse(x, fs, f"{os.path.basename(p)} [{a.column}]", a.png)


if __name__ == "__main__":
    main()
