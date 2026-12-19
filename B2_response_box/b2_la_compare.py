#!/usr/bin/env python3
"""b2_la_compare.py - check B2's own timing against an external logic analyser.

The loopback shares one clock with the measurement, so it can only show internal
consistency. A logic analyser has its own clock: comparing the two gives the absolute error
of every reaction time the box reports.

    python3 b2_la_compare.py logs/b2_loopback_X.csv capture.csv --stim D6 --resp D4
                             [--resp-edge falling] [--samplerate 24e6] [--max-us 500]

capture.csv is a CSV export from PulseView or sigrok-cli (`-O csv`): comment lines starting
with ';' or '#' are skipped; the header names the channels; a first column whose name
contains "time" is read in seconds, otherwise rows are samples at --samplerate.
Each stimulus onset (rising edge on --stim) is paired, in order, with the next response
edge on --resp, and with the B2 trials whose status is ok, in order. Reports the error
rt_us (box) - interval (analyser) per trial: median, p99, max |error| and drift.
Exit code 0 only if p99 |error| <= --max-us and the trial counts match.
"""
from __future__ import annotations

import argparse
import csv
import sys


def read_capture(path, stim, resp, samplerate):
    t, s, r = [], [], []
    with open(path, newline="") as f:
        rows = (ln for ln in f if ln.strip() and not ln.lstrip().startswith((";", "#")))
        rd = csv.reader(rows)
        head = [h.strip() for h in next(rd)]

        def col(name):
            for i, h in enumerate(head):
                if h == name or h.split()[0] == name or h.endswith(":" + name):
                    return i
            raise SystemExit(f"channel {name!r} not in capture header {head}")
        timed = "time" in head[0].lower()
        if not timed and not samplerate:
            raise SystemExit("capture has no time column: pass --samplerate")
        ci, ri = col(stim), col(resp)
        for k, row in enumerate(rd):
            t.append(float(row[0]) if timed else k / samplerate)
            s.append(int(float(row[ci])))
            r.append(int(float(row[ri])))
    return t, s, r


def edges(t, v, kind):
    out = []
    for k in range(1, len(v)):
        if kind == "rising" and v[k - 1] == 0 and v[k] == 1 or kind == "falling" and v[k - 1] == 1 and v[k] == 0:
            out.append(t[k])
    return out


def pair(onsets, responses):
    """Each onset with the first response edge after it and before the next onset."""
    out, j = [], 0
    for i, on in enumerate(onsets):
        nxt = onsets[i + 1] if i + 1 < len(onsets) else float("inf")
        while j < len(responses) and responses[j] < on:
            j += 1
        out.append((responses[j] - on) if j < len(responses) and responses[j] < nxt else None)
    return out


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def compare(box_rt_us, la_us, max_us):
    n = min(len(box_rt_us), len(la_us))
    errs = [box_rt_us[k] - la_us[k] for k in range(n) if la_us[k] is not None]
    if not errs:
        return False, "no paired trials"
    a = [abs(e) for e in errs]
    half = len(errs) // 2 or 1
    drift = sum(errs[-half:]) / half - sum(errs[:half]) / half
    ok = len(box_rt_us) == len(la_us) and None not in la_us and pct(a, 0.99) <= max_us
    msg = (f"{len(errs)} trials paired (box {len(box_rt_us)}, analyser {len(la_us)}, "
           f"{sum(1 for x in la_us if x is None)} onsets without a response); error box - analyser: "
           f"median {pct(errs, 0.5):+.1f} us, p99 |e| {pct(a, 0.99):.1f} us, max |e| {max(a):.1f} us, "
           f"drift first->second half {drift:+.1f} us")
    return ok, msg


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("b2_log")
    ap.add_argument("capture")
    ap.add_argument("--stim", default="D6")
    ap.add_argument("--resp", required=True, help="analyser channel wired to the key input under test")
    ap.add_argument("--resp-edge", choices=["falling", "rising"], default="falling",
                    help="keys pull to GND, so a press is a falling edge (default)")
    ap.add_argument("--samplerate", type=float, default=None)
    ap.add_argument("--max-us", type=float, default=500.0, help="p99 |error| target (master plan: 0.5 ms)")
    a = ap.parse_args()
    with open(a.b2_log, newline="") as f:
        rows = [r for r in csv.DictReader(ln for ln in f if not ln.startswith("#")) if r.get("status") == "ok"]
    box = [int(r["rt_us"]) for r in rows]
    t, s, r = read_capture(a.capture, a.stim, a.resp, a.samplerate)
    la = [None if x is None else x * 1e6 for x in pair(edges(t, s, "rising"), edges(t, r, a.resp_edge))]
    ok, msg = compare(box, la, a.max_us)
    print(("PASS " if ok else "FAIL ") + msg)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
