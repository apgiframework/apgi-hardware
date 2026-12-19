#!/usr/bin/env python3
"""A1 split-brain HIL host: STM32 streams sensors, QRB2210 integrates APGI.

Live:    python3 a1_host.py [--extero light|dist|therm|ir] [--seed N] [--minutes M]
Replay:  python3 a1_host.py --replay logs/a1_....csv --out logs/replay.csv --seed N

The model advances on MCU time: each sample integrates (mcu_ms - last_mcu_ms)
steps of 1 ms, so Linux scheduling jitter cannot change the dynamics.
"""
import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from apgi_core import APGIModel, APGIParams          # noqa: E402
import apgi_link as L                                 # noqa: E402

RAW = ["mcu_ms", "light", "dial", "touch", "therm", "ir", "vib", "dist_mm"]
OUT = RAW + ["z_e", "z_i", "pi_i_eff", "s_inst", "S", "theta", "ign"]


def extero_value(sample, which):
    if which == "dist":
        d = sample["dist_mm"]
        return 1.0 if d < 0 else min(d / 2000.0, 1.0)   # 0..2 m mapped to 0..1
    return sample[which]


def parse_D(line):
    parts = line.split(",")
    if len(parts) != 9 or parts[0] != "D":
        return None
    try:
        v = [int(parts[1]), float(parts[2]), float(parts[3]), int(parts[4]),
             float(parts[5]), float(parts[6]), int(parts[7]), int(parts[8])]
    except ValueError:
        return None
    return dict(zip(RAW, v))


def process(model, sample, last_ms, which):
    dt_ms = 10 if last_ms is None else (sample["mcu_ms"] - last_ms) & 0xFFFFFFFF
    ign = model.step_sample(dt_ms, extero_value(sample, which), float(sample["touch"]), sample["dial"])
    row = [sample[k] for k in RAW] + [model.z_e, model.z_i, model.pi_i_eff, model.s_inst,
                                      model.S, model.theta, len(ign)]
    return row, ign


def run_replay(args):
    model = APGIModel(APGIParams(), seed=args.seed)
    meta = model.meta(); meta.update(app="A1", mode="replay", source=args.replay, extero=args.extero)
    log = L.CsvLog(args.out, OUT, meta)
    last = None
    with open(args.replay) as f:
        rows = csv.DictReader(line for line in f if not line.startswith("#"))
        for r in rows:
            s = {k: (int(float(r[k])) if k in ("mcu_ms", "touch", "vib", "dist_mm") else float(r[k])) for k in RAW}
            row, _ = process(model, s, last, args.extero)
            last = s["mcu_ms"]
            log.row(row)
    log.close()
    print(f"replayed -> {args.out}  ignitions={model.n_ign}")


def run_live(args):
    L.require_router_stopped()
    L.install_stop_handler()
    link = L.Link(args.port, args.baud)
    hello = link.wait_for("H,", timeout_s=3, resend="HELLO")
    if not hello:
        sys.exit("No reply from the MCU. Is apgi_sensor_hub uploaded, and is the router stopped?")
    link.send(f"RATE:{args.period_ms}")
    model = APGIModel(APGIParams(), seed=args.seed)
    meta = model.meta(); meta.update(app="A1", mode="live", firmware=hello, extero=args.extero,
                                     period_ms=args.period_ms)
    out = args.out or L.timestamped("a1")
    log = L.CsvLog(out, OUT, meta)
    print(f"A1 running. Firmware: {hello}\nLogging to {out}. Ctrl+C to stop.")
    last, last_led, t_end = None, 0.0, time.time() + 60 * args.minutes if args.minutes else None
    n = 0
    while not L.stop_requested() and (t_end is None or time.time() < t_end):
        for line in link.read_lines():
            s = parse_D(line)
            if s is None:
                continue
            row, ign = process(model, s, last, args.extero)
            last = s["mcu_ms"]
            log.row(row)
            n += 1
            if ign:
                link.send("IGN")
            if time.time() - last_led > 0.05:          # LED updates at 20 Hz
                link.send(f"SURP:{int(max(0.0, min(model.S, 1.0)) * 255)}")
                link.send(f"TOUCH:{s['touch']}")
                last_led = time.time()
            if n % (1000 // args.period_ms * 5) == 0:   # status every ~5 s
                print(f"t={s['mcu_ms']/1000:8.1f}s  S={model.S:5.3f}  theta={model.theta:5.3f}  "
                      f"ignitions={model.n_ign}")
    log.close()
    link.send("SURP:0"); link.send("TOUCH:0"); link.close()
    print(f"Stopped. {n} samples, {model.n_ign} ignitions. Log flushed to {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--extero", choices=["light", "dist", "therm", "ir"], default="light")
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--period-ms", type=int, default=10)
    ap.add_argument("--minutes", type=float, default=0, help="stop after M minutes (0 = until Ctrl+C)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--replay", default=None, help="replay a recorded A1 CSV instead of the live link")
    args = ap.parse_args()
    if args.replay:
        if not args.out:
            sys.exit("--replay needs --out")
        run_replay(args)
    else:
        run_live(args)


if __name__ == "__main__":
    main()
