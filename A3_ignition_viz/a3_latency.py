#!/usr/bin/env python3
"""A3 exit-condition helpers.

1. Event-to-LED delay on the MCU clock, from an A1 live run with --display:
       python3 a3_latency.py ../A1_split_brain_hil/logs/a1_live_X_events.csv
   frame_to_led_us = D6 edge time minus the acquisition time of the frame whose model
   tick produced the event (both MCU micros()). Reported as median, p99 and maximum.
   The master plan's exit condition needs the same delay measured on a logic analyser
   (D6 against a GPIO marker); this script reports the MCU-clock view only.

2. Acquisition timing unchanged with the display on (A0 E10 style interval distribution):
       python3 a3_latency.py EVENTS.csv --raw-on RUN_ON_raw.csv --raw-off RUN_OFF_raw.csv
"""
import argparse
import csv
import sys

import numpy as np


def frame_intervals(path):
    t, last = [], None
    with open(path) as f:
        for ln in f:
            if ln.startswith("#") or ln.startswith("host_s"):
                continue
            line = ln.rstrip("\n").split(",", 1)[1]
            p = line.split(",")
            if p[0] != "D" or len(p) != 15:
                continue
            tu = int(p[3])
            if last is not None:
                t.append(((tu - last) % (1 << 32)) / 1000.0)
            last = tu
    return np.array(t)


def describe(x):
    return (f"n={len(x)} median={np.median(x):.3f} p99={np.percentile(x, 99):.3f} "
            f"max={x.max():.3f} min={x.min():.3f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("events")
    ap.add_argument("--raw-on")
    ap.add_argument("--raw-off")
    a = ap.parse_args()
    with open(a.events) as f:
        rows = list(csv.DictReader(f))
    d = np.array([float(r["frame_to_led_us"]) for r in rows if r["frame_to_led_us"]])
    if len(d) == 0:
        sys.exit("no confirmed LED edges in the events file")
    print("model event -> D6 edge, MCU clock (us):", describe(d))
    c = np.array([(int(r["t_us_led"]) - int(r["t_us_cmd"])) % (1 << 32) for r in rows])
    print("EV command parsed -> D6 driven (us):    ", describe(c))
    print("Exit condition still needs the logic-analyser measurement of the same delay.")
    if a.raw_on and a.raw_off:
        on, off = frame_intervals(a.raw_on), frame_intervals(a.raw_off)
        print("frame interval, display ON  (ms):", describe(on))
        print("frame interval, display OFF (ms):", describe(off))
        from scipy.stats import ks_2samp
        ks = ks_2samp(on, off)
        print(f"two-sample KS: D={ks.statistic:.4f} p={ks.pvalue:.3g} "
              f"({'no detectable change' if ks.pvalue > 0.01 else 'DISTRIBUTION CHANGED with the display on'})")


if __name__ == "__main__":
    main()
