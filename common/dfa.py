"""dfa.py - detrended fluctuation analysis and spectral slope, NumPy/SciPy only.

alpha_dfa(x, smin, smax)  -> (alpha, scales, F)
spectral_slope(x, fs, fmin, fmax) -> (beta, f, Pxx)   where P ~ 1/f^beta

Pre-register smin/smax and fmin/fmax: the estimate depends on them.
For fractional Gaussian noise-like signals, beta ~ 2*alpha - 1.
"""
import numpy as np


def alpha_dfa(x, smin=16, smax=None, n_scales=20):
    x = np.asarray(x, dtype=float)
    n = len(x)
    if smax is None:
        smax = n // 4
    if n < 4 * smin or smax <= smin:
        raise ValueError("series too short for the requested scales")
    y = np.cumsum(x - x.mean())
    scales = np.unique(np.floor(np.logspace(np.log10(smin), np.log10(smax), n_scales)).astype(int))
    F = []
    for s in scales:
        m = n // s
        seg = y[: m * s].reshape(m, s)
        t = np.arange(s, dtype=float)
        t_c = t - t.mean()
        # least-squares line per segment, vectorised
        slope = (seg - seg.mean(axis=1, keepdims=True)) @ t_c / (t_c @ t_c)
        fit = seg.mean(axis=1, keepdims=True) + slope[:, None] * t_c[None, :]
        F.append(np.sqrt(np.mean((seg - fit) ** 2)))
    F = np.asarray(F)
    alpha = np.polyfit(np.log(scales), np.log(F), 1)[0]
    return float(alpha), scales, F


def spectral_slope(x, fs, fmin, fmax, nperseg=None):
    from scipy.signal import welch
    x = np.asarray(x, dtype=float)
    if nperseg is None:
        nperseg = min(len(x), int(8 * fs / max(fmin, 1e-6)))
    f, P = welch(x - x.mean(), fs=fs, nperseg=nperseg)
    band = (f >= fmin) & (f <= fmax) & (P > 0)
    if band.sum() < 3:
        raise ValueError("not enough frequency bins in band")
    beta = -np.polyfit(np.log(f[band]), np.log(P[band]), 1)[0]
    return float(beta), f, P


def read_log(path):
    """Read an app CSV (skipping '# key=value' lines) into a dict of float arrays."""
    with open(path) as f:
        lines = [ln for ln in f if ln.strip() and not ln.startswith("#")]
    header = lines[0].strip().split(",")
    cols = {h: [] for h in header}
    for ln in lines[1:]:
        parts = ln.strip().split(",")
        if len(parts) != len(header):
            continue
        for h, v in zip(header, parts):
            try:
                cols[h].append(float(v))
            except ValueError:
                cols[h].append(float("nan"))
    return {h: np.asarray(v) for h, v in cols.items()}
