#!/usr/bin/env python3
"""Live DFA / spectrum dashboard for an A1 (or A5) rows log.

python3 dfa_monitor.py logs/a1_live_YYYYmmdd_HHMMSS_rows.csv [--column theta_post] [--window-s 120]
Analyse theta_post, S_post, B (events) and x_e separately (master plan C3); never pool them.
Time comes from the model tick (dt from the run header), not from host clocks.
Then open http://<boardname>.local:8080 on the Mac. Refreshes every 5 s.

Pre-registered analysis band (edit here, before you look at results):
  DFA scales 0.2 s .. window/4;  spectral band 0.05 .. 5 Hz
"""
import argparse
import http.server
import io
import os
import sys
import threading
import time

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from dfa import alpha_dfa, spectral_slope  # noqa: E402

PNG = {"data": b""}
STATUS = {"text": "waiting for data"}


def read_tail(path, column, max_rows):
    dt = 0.01
    with open(path) as f:
        lines = []
        for ln in f:
            if ln.startswith("# dt=") or ln.startswith("# effective_dt="):
                dt = float(ln.split("=", 1)[1])
            if not ln.startswith("#"):
                lines.append(ln)
    if len(lines) < 2:
        return None, None
    header = lines[0].strip().split(",")
    ci, ti, si = header.index(column), header.index("tick"), header.index("seg")
    rows = [ln.rstrip("\n").split(",") for ln in lines[-max_rows:] if ln[0].isdigit()]
    if not rows:
        return None, None
    last_seg = rows[-1][si]
    rows = [r for r in rows if r[si] == last_seg]          # never analyse across a segment split
    t = np.array([float(r[ti]) for r in rows]) * dt
    x = np.array([float(r[ci]) for r in rows])
    return t, x


def render(path, column, window_s):
    t, x = read_tail(path, column, 200000)
    if t is None or len(t) < 200:
        return
    fs = 1.0 / np.median(np.diff(t))
    keep = t >= t[-1] - window_s
    t, x = t[keep], x[keep]
    fig, ax = plt.subplots(3, 1, figsize=(8, 9))
    ax[0].plot(t - t[0], x, lw=0.6)
    ax[0].set_xlabel("time (s)"); ax[0].set_ylabel(column)
    txt = f"{column}: {len(x)} samples at {fs:.0f} Hz over {t[-1]-t[0]:.0f} s"
    try:
        a, s, F = alpha_dfa(x, smin=max(4, int(0.2 * fs)), smax=len(x) // 4)
        ax[1].loglog(s / fs, F, "o-"); ax[1].set_xlabel("scale (s)"); ax[1].set_ylabel("F(n)")
        ax[1].set_title(f"DFA alpha = {a:.3f}")
        txt += f" | alpha_DFA={a:.3f}"
    except ValueError as e:
        ax[1].set_title(f"DFA: {e}")
    try:
        b, f, P = spectral_slope(x, fs, 0.05, min(5.0, fs / 4))
        ax[2].loglog(f[1:], P[1:]); ax[2].set_xlabel("frequency (Hz)"); ax[2].set_ylabel("PSD")
        ax[2].set_title(f"spectral slope beta = {b:.3f} (0.05-5 Hz)")
        txt += f" | beta={b:.3f}"
    except ValueError as e:
        ax[2].set_title(f"spectrum: {e}")
    fig.tight_layout()
    buf = io.BytesIO(); fig.savefig(buf, format="png", dpi=90); plt.close(fig)
    PNG["data"] = buf.getvalue(); STATUS["text"] = txt
    print(time.strftime("%H:%M:%S"), txt, flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/plot.png"):
            body, ctype = PNG["data"], "image/png"
        else:
            body = (f"<html><head><meta http-equiv='refresh' content='5'><title>APGI DFA</title></head>"
                    f"<body style='font-family:sans-serif'><p>{STATUS['text']}</p>"
                    f"<img src='/plot.png?{time.time()}'></body></html>").encode()
            ctype = "text/html"
        self.send_response(200); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--column", default="theta_post")
    ap.add_argument("--window-s", type=float, default=120)
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--once", action="store_true", help="render once to dfa.png and exit")
    a = ap.parse_args()
    if a.once:
        render(a.csv, a.column, a.window_s)
        open("dfa.png", "wb").write(PNG["data"]); print("wrote dfa.png"); return
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", a.port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Dashboard on http://0.0.0.0:{a.port}  (Ctrl+C to stop)")
    try:
        while True:
            render(a.csv, a.column, a.window_s)
            time.sleep(5)
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
