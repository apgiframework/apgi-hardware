#!/usr/bin/env python3
"""B2 response box host, version 2 (master plan section B2), wiring profile RB-1.

Electrical loopback, one input at a time (disconnect that button; D5 -> 1 kOhm -> input):
    python3 b2_host.py loopback --key 0            1,000 trials, delays 50/250/750 ms in
                                                   randomised balanced order (333/334 each)
    python3 b2_host.py bounce --key 0 --trials 200 D5 chatters 5 times: exactly one response
    python3 b2_host.py simul --keys 0,1 --trials 200   D5 -> 1 kOhm to EACH of two inputs: ties
    python3 b2_host.py summary logs/b2_loopback_X.csv  re-analyse
Person at the box (needs ethics approval, consent and screening first, master plan section B):
    python3 b2_host.py rt --trials 40

Every trial is logged, including host silence, timeouts, anticipations, ties and wrong keys.
Shared-clock loopback measures internal consistency only; the box's absolute timing needs the
logic analyser (D6 and the input recorded independently) and an optical onset sensor.
"""
from __future__ import annotations

import argparse
import csv
import math
import os
import random
import statistics as st
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import apgi_link as L   # noqa: E402
import manifest as MF   # noqa: E402

COLS = ["trial", "mode", "key_expected", "foreperiod_us", "delay_us", "status", "key", "rt_us", "onset_late_us",
        "early", "n_keys", "t_on_us", "t_off_us", "t_loop_us", "edges", "error_us", "host_send_s", "host_recv_s"]
DELAYS_US = (50000, 250000, 750000)


def balanced_delays(n, rng):
    """n trials, the three delays as equal as possible (333/334 for 1,000), random order."""
    seq = [DELAYS_US[i % 3] for i in range(n)]
    rng.shuffle(seq)
    return seq


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return math.nan
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summary(path):
    with open(path) as f:
        rows = list(csv.DictReader(ln for ln in f if not ln.startswith("#")))
    if not rows:
        print("no trials"); return 1
    mode = rows[0]["mode"]
    n = len(rows)
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    print(f"{path}: {n} trials, mode {mode}; status counts {by}")
    lates = [int(r["onset_late_us"]) for r in rows if r["onset_late_us"] not in ("", None)]
    if lates:
        print(f"onset lateness (us): median {st.median(lates):.1f}  p99 {pct(lates, .99):.1f}  max {max(lates)}")
    pulse = [int(r["t_off_us"]) - int(r["t_on_us"]) for r in rows if r["t_off_us"] not in ("", "0", None)]
    if pulse:
        print(f"D6 pulse width (us): median {st.median(pulse):.0f}  min {min(pulse)}  max {max(pulse)} "
              f"(scheduled 200,000 in loopback; finishes regardless of the response)")
    ok = True
    if mode == "loopback":
        missing = sum(1 for r in rows if r["status"] != "ok")
        errs = [(int(r["trial"]), int(r["delay_us"]), float(r["error_us"])) for r in rows if r["error_us"] != ""]
        for d in DELAYS_US:
            e = [abs(x[2]) for x in errs if x[1] == d]
            if e:
                print(f"delay {d // 1000:4d} ms: n={len(e)}  p99 |error| {pct(e, .99):.1f} us  max {max(e):.1f} us")
        allabs = [abs(x[2]) for x in errs]
        if len(errs) > 2:
            xs, ys = [x[0] for x in errs], [x[2] for x in errs]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            slope = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / max(1e-12, sum((a - mx) ** 2 for a in xs))
            print(f"drift: {slope:+.4f} us per trial (linear fit of error against trial index)")
        p99 = pct(allabs, .99)
        ok = missing == 0 and p99 < 500
        print(f"overall p99 |error| {p99:.1f} us, max {max(allabs) if allabs else math.nan:.1f} us, "
              f"missing or non-ok events {missing}")
        print(f"proposed target (p99 < 500 us, zero missing): {'MET' if ok else 'NOT MET'} "
              "- internal consistency on a shared clock only")
    elif mode == "bounce":
        one = sum(1 for r in rows if r["status"] == "ok" and int(r["n_keys"]) == 1)
        print(f"exactly one accepted response in {one}/{n} chattering trials; raw edges per trial median "
              f"{st.median([int(r['edges']) for r in rows]):.0f}")
        ok = one == n
    elif mode == "simul":
        ties = sum(1 for r in rows if r["status"] == "tie")
        print(f"ties flagged in {ties}/{n} simultaneous-edge trials")
        ok = ties == n
    elif mode == "rt":
        rts = [int(r["rt_us"]) / 1000 for r in rows if r["status"] == "ok"]
        if rts:
            print(f"reaction time (ms): n={len(rts)} median {st.median(rts):.1f} mean {st.mean(rts):.1f}")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["loopback", "bounce", "simul", "rt", "summary"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--key", type=int, default=0, help="input under test: 0=D4 1=D7 2=D11 3=D12")
    ap.add_argument("--keys", default="0,1", help="simul: the two inputs wired to D5")
    ap.add_argument("--trials", type=int, default=None)
    ap.add_argument("--bounces", type=int, default=5)
    ap.add_argument("--fore-min-ms", type=int, default=500)
    ap.add_argument("--fore-max-ms", type=int, default=1500)
    ap.add_argument("--stim-ms", type=int, default=200)
    ap.add_argument("--timeout-ms", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.mode == "summary":
        sys.exit(summary(a.file))
    n = a.trials or {"loopback": 1000, "bounce": 200, "simul": 200, "rt": 40}[a.mode]

    L.require_router_stopped(); L.install_stop_handler()
    link = L.Link(a.port, a.baud)
    hello = link.wait_for("H,", 3, resend="HELLO")
    if not hello or "apgi_response_box 2" not in hello and "sim_response 2" not in hello:
        sys.exit(f"Need apgi_response_box 2.x; got {hello!r}")
    rng = random.Random(a.seed)
    delays = balanced_delays(n, rng) if a.mode == "loopback" else [250000] * n
    mask = sum(1 << int(k) for k in a.keys.split(","))
    out = a.out or L.timestamped(f"b2_{a.mode}")
    meta = MF.provenance("B2", hello, {"mode": a.mode, "seed": a.seed, "trials": n, "key": a.key, "keys": a.keys,
                                       "delays_us": DELAYS_US if a.mode == "loopback" else 250000,
                                       "wiring": "RB-1"})
    log = L.CsvLog(out, COLS, meta)
    print(f"B2 {a.mode}: {n} trials. Firmware: {hello}\nLog: {out}")
    if a.mode == "rt":
        print("Press any big button as soon as the red LED lights. Do not anticipate.")
    for i in range(1, n + 1):
        if L.stop_requested():
            break
        fore = rng.randint(a.fore_min_ms, a.fore_max_ms) * 1000
        d = delays[i - 1]
        if a.mode == "loopback":
            cmd, keyx, wait = f"LOOP {i},{fore},{d},{a.key},{a.stim_ms}", a.key, fore / 1e6 + d / 1e6 + 1.5
        elif a.mode == "bounce":
            cmd, keyx, wait = f"BOUNCE {i},{fore},{d},{a.key},{a.bounces}", a.key, fore / 1e6 + d / 1e6 + 1.5
        elif a.mode == "simul":
            cmd, keyx, wait = f"SIMUL {i},{fore},{d},{mask}", "", fore / 1e6 + d / 1e6 + 1.5
        else:
            cmd, keyx, d = f"TRIAL {i},{fore},{a.stim_ms},{a.timeout_ms}", "", ""
            wait = fore / 1e6 + max(a.timeout_ms, a.stim_ms) / 1e3 + 1.5
        t_send = time.time()
        link.send(cmd)
        line = link.wait_for(f"R,{i},", timeout_s=wait)
        t_recv = time.time()
        if not line:
            log.row([i, a.mode, keyx, fore, d, "host_silence", "", "", "", "", "", "", "", "", "", "", t_send, t_recv])
            print(f"trial {i}: no reply from the box (logged as host_silence)")
            time.sleep(0.1)
            continue
        p = line.split(",")
        if len(p) != 12:
            log.row([i, a.mode, keyx, fore, d, "bad_reply:" + line.replace(",", ";"), "", "", "", "", "", "", "", "",
                     "", "", t_send, t_recv])
            continue
        _, _, status, key, rt, late, early, nk, ton, toff, tl, edges = p
        err = int(rt) - d if a.mode == "loopback" and status == "ok" else ""
        log.row([i, a.mode, keyx, fore, d, status, key, rt, late, early, nk, ton, toff, tl, edges, err, t_send,
                 t_recv])
        if a.mode == "rt":
            print(f"trial {i:3d}: {status:9s}" + (f" key {key}  RT {int(rt) / 1000:7.1f} ms" if status == "ok" else "")
                  + (f"  ({early} early)" if early != "0" else ""))
        elif i % 100 == 0:
            print(f"{i} trials done")
    log.close(); link.close()
    print()
    sys.exit(summary(out))


if __name__ == "__main__":
    main()
