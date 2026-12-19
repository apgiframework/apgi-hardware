#!/usr/bin/env python3
"""A5 multichannel exteroceptive precision array (uses the apgi_sensor_hub firmware).

Each channel k is standardised against a 30 s calibration baseline, then a fast
predictor mu_k tracks it. The prediction error e_k = x_k - mu_k has a running
variance v_k; precision Pi_k = 1 / v_k. Instantaneous surprise is the
precision-weighted error  S_inst = s_scale * sum_k (Pi_k / sum Pi) * |e_k|,
which feeds the same APGI integrator as A1.

python3 a5_host.py [--calib-s 30] [--seed N]
python3 a5_host.py --synthetic light:0.2    # validation: replace a channel by noise of known sigma
"""
import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "A1_split_brain_hil"))
from apgi_core import APGIModel, APGIParams   # noqa: E402
import apgi_link as L                          # noqa: E402
from a1_host import parse_D                    # noqa: E402

CHANNELS = ["light", "ir", "vib", "touch", "dist"]
SD_FLOOR = {"light": 0.01, "ir": 0.01, "vib": 1.0, "touch": 0.5, "dist": 0.02}
A_MU, A_VAR = 0.10, 0.01      # predictor and error-variance rates per sample (placeholders)


def channel_values(s):
    d = s["dist_mm"]
    return {"light": s["light"], "ir": s["ir"], "vib": float(s["vib"]),
            "touch": float(s["touch"]), "dist": 1.0 if d < 0 else min(d / 2000.0, 1.0)}


class PrecisionArray:
    def __init__(self, calib_n):
        self.calib_n = calib_n
        self.calib = {k: [] for k in CHANNELS}
        self.m = {}; self.sd = {}
        self.mu = {k: 0.0 for k in CHANNELS}
        self.v = {k: 1.0 for k in CHANNELS}
        self.pi = {k: 1.0 for k in CHANNELS}
        self.err = {k: 0.0 for k in CHANNELS}

    @property
    def calibrated(self):
        return bool(self.m)

    def update(self, vals):
        if not self.calibrated:
            for k in CHANNELS:
                self.calib[k].append(vals[k])
            if len(self.calib["light"]) >= self.calib_n:
                for k in CHANNELS:
                    a = np.array(self.calib[k])
                    self.m[k] = float(a.mean()); self.sd[k] = max(float(a.std()), SD_FLOOR[k])
            return None
        for k in CHANNELS:
            z = (vals[k] - self.m[k]) / self.sd[k]
            e = z - self.mu[k]
            self.mu[k] += A_MU * e
            self.v[k] += A_VAR * (e * e - self.v[k])
            self.pi[k] = 1.0 / max(self.v[k], 1e-6)
            self.err[k] = e
        tot = sum(self.pi.values())
        return sum(self.pi[k] / tot * abs(self.err[k]) for k in CHANNELS)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--period-ms", type=int, default=20)
    ap.add_argument("--calib-s", type=float, default=30)
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--minutes", type=float, default=0)
    ap.add_argument("--synthetic", default=None, help="CHANNEL:SIGMA, e.g. light:0.2 (standardised units)")
    ap.add_argument("--gain", type=float, default=0.15, help="maps weighted error to the 0..1 range of theta")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    syn_ch, syn_sigma = None, None
    if a.synthetic:
        syn_ch, s = a.synthetic.split(":"); syn_sigma = float(s)
        if syn_ch not in CHANNELS:
            sys.exit(f"channel must be one of {CHANNELS}")
    syn_rng = np.random.default_rng(a.seed + 1)

    L.require_router_stopped(); L.install_stop_handler()
    link = L.Link(a.port, a.baud)
    hello = link.wait_for("H,", 3, resend="HELLO")
    if not hello:
        sys.exit("No reply from the MCU. Is apgi_sensor_hub uploaded, and is the router stopped?")
    link.send(f"RATE:{a.period_ms}")

    params = APGIParams()
    model = APGIModel(params, seed=a.seed)
    arr = PrecisionArray(int(a.calib_s * 1000 / a.period_ms))
    cols = ["mcu_ms"] + CHANNELS + [f"pi_{k}" for k in CHANNELS] + [f"w_{k}" for k in CHANNELS] + \
           ["s_inst", "S", "theta", "ign"]
    meta = model.meta(); meta.update(app="A5", firmware=hello, a_mu=A_MU, a_var=A_VAR,
                                     calib_s=a.calib_s, gain=a.gain, synthetic=a.synthetic or "none")
    out = a.out or L.timestamped("a5")
    log = L.CsvLog(out, cols, meta)
    print(f"A5 running; keep the sensors undisturbed for the {a.calib_s:.0f} s calibration. Log: {out}")
    last, n = None, 0
    pi_sum, pi_n = 0.0, 0          # running mean of the synthetic channel's precision
    t_end = time.time() + 60 * a.minutes if a.minutes else None
    while not L.stop_requested() and (t_end is None or time.time() < t_end):
        for line in link.read_lines():
            s = parse_D(line)
            if s is None:
                continue
            vals = channel_values(s)
            if syn_ch and arr.calibrated:
                vals[syn_ch] = arr.m[syn_ch] + arr.sd[syn_ch] * syn_sigma * syn_rng.standard_normal()
            s_inst = arr.update(vals)
            dt_ms = a.period_ms if last is None else (s["mcu_ms"] - last) & 0xFFFFFFFF
            last = s["mcu_ms"]
            if s_inst is None:
                continue
            ign = model.step_sample(dt_ms, 0, 0, 0, s_inst=a.gain * s_inst)
            tot = sum(arr.pi.values())
            log.row([s["mcu_ms"]] + [vals[k] for k in CHANNELS] + [arr.pi[k] for k in CHANNELS] +
                    [arr.pi[k] / tot for k in CHANNELS] + [model.s_inst, model.S, model.theta, len(ign)])
            if ign:
                link.send("IGN")
            n += 1
            if syn_ch and n > 10 * 1000 // a.period_ms:     # skip 10 s of predictor warm-up
                pi_sum += arr.pi[syn_ch]; pi_n += 1
            if n % 250 == 0:
                w = " ".join(f"{k}={arr.pi[k]/tot:.2f}" for k in CHANNELS)
                print(f"t={s['mcu_ms']/1000:7.1f}s weights: {w}  ignitions={model.n_ign}")
                if syn_ch:
                    expect = (2 - A_MU) / (2 * syn_sigma ** 2)
                    if pi_n:
                        m = pi_sum / pi_n
                        print(f"   synthetic {syn_ch}: mean Pi={m:.3f} over {pi_n} samples, "
                              f"expected {expect:.3f} ({100*(m/expect-1):+.1f}%; pass if within 5%)")
    log.close(); link.close()
    print(f"Stopped. Log flushed to {out}")


if __name__ == "__main__":
    main()
