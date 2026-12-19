#!/usr/bin/env python3
"""B2 response box host.

Loopback validation (jumper D5 -> D4, do not press buttons):
    python3 b2_host.py loopback --trials 1000 --delay-us 250000
Simple reaction-time task (press any button when the red LED lights):
    python3 b2_host.py rt --trials 40

Every trial is one CSV row; a summary prints at the end.
"""
import argparse
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import apgi_link as L  # noqa: E402

COLS = ["trial", "mode", "foreperiod_us", "delay_us", "button", "rt_us", "onset_late_us",
        "early_presses", "error_us"]


def summary(label, xs):
    if not xs:
        print(f"{label}: no data"); return
    sd = st.stdev(xs) if len(xs) > 1 else 0.0
    print(f"{label}: n={len(xs)} mean={st.mean(xs):.1f} median={st.median(xs):.1f} "
          f"sd={sd:.1f} min={min(xs)} max={max(xs)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["loopback", "rt"])
    ap.add_argument("--trials", type=int, default=40)
    ap.add_argument("--delay-us", type=int, default=250000, help="loopback press delay")
    ap.add_argument("--fore-min-ms", type=int, default=1000)
    ap.add_argument("--fore-max-ms", type=int, default=3000)
    ap.add_argument("--stim-ms", type=int, default=200)
    ap.add_argument("--timeout-ms", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    L.require_router_stopped(); L.install_stop_handler()
    link = L.Link(a.port, a.baud)
    hello = link.wait_for("H,", 3, resend="HELLO")
    if not hello:
        sys.exit("No reply from the MCU. Is apgi_response_box uploaded, and is the router stopped?")
    rng = random.Random(a.seed)
    out = a.out or L.timestamped(f"b2_{a.mode}")
    log = L.CsvLog(out, COLS, {"app": "B2", "firmware": hello, "seed": a.seed, **{k: v for k, v in vars(a).items()
                                                                                  if k not in ("port", "out")}})
    print(f"B2 {a.mode}: {a.trials} trials. Firmware: {hello}. Log: {out}")
    if a.mode == "rt":
        print("Press any big button as soon as the red LED lights. Do not anticipate.")
    rts, errs, lates, misses, early = [], [], [], 0, 0
    for i in range(1, a.trials + 1):
        if L.stop_requested():
            break
        fore_us = rng.randint(a.fore_min_ms, a.fore_max_ms) * 1000
        if a.mode == "loopback":
            link.send(f"LOOP {i},{fore_us},{a.delay_us}")
            wait = fore_us / 1e6 + 2.5
        else:
            link.send(f"TRIAL {i},{fore_us},{a.stim_ms},{a.timeout_ms}")
            wait = fore_us / 1e6 + a.timeout_ms / 1e3 + 1.0
        line = link.wait_for(f"R,{i},", timeout_s=wait)
        if not line:
            print(f"trial {i}: no reply"); continue
        _, _, btn, rt, late, ea = line.split(",")
        btn, rt, late, ea = int(btn), int(rt), int(late), int(ea)
        err = rt - a.delay_us if (a.mode == "loopback" and btn >= 0) else ""
        log.row([i, a.mode, fore_us, a.delay_us if a.mode == "loopback" else "", btn, rt, late, ea, err])
        lates.append(late); early += ea
        if btn < 0:
            misses += 1
        else:
            rts.append(rt)
            if err != "":
                errs.append(err)
        if a.mode == "rt":
            print(f"trial {i:3d}: " + ("miss" if btn < 0 else f"button {btn}  RT {rt/1000:7.1f} ms")
                  + (f"  ({ea} early press)" if ea else ""))
        elif i % 100 == 0:
            print(f"{i} loopback trials done")
    log.close(); link.close()
    print(f"\nLog: {out}")
    summary("onset lateness (us)", lates)
    if a.mode == "loopback":
        summary("box error = measured - programmed delay (us)", errs)
        print(f"timeouts: {misses}  (expect 0; check the D5->D4 jumper)")
    else:
        summary("reaction time (us)", rts)
        print(f"misses: {misses}  anticipations: {early}")


if __name__ == "__main__":
    main()
