#!/usr/bin/env python3
"""A5 precision array, fault-first rebuild (master plan section A5), wiring profile HY-1.

Two continuous channels, CFG-CORE scope (no variance floor anywhere):
    x_e = A2  <- 1 kOhm <- DAC0       controlled error stream (seeded noise, known SD)
    x_i = A3  photoresistor divider   (3.3 V -> LDR -> A3 -> 10 kOhm -> GND)
    D6 -> 330 Ohm -> red LED          event LED
Firmware: A1's apgi_sensor_hub 2.x (PROFILE:HY1, GEN, DIAG, INJ commands).
Model: common/apgi_adapter.py (pinned apgi_ref.core_step), via A1's Pipeline, so the
acquisition layer, the sensor-state classifier and the fixed grid are the same code as A1.

    python3 a5_host.py run                 the full protocol (about 16 minutes)
    python3 a5_host.py run --quick         short phases (for the simulator)
    python3 a5_host.py report logs/a5_X_rows.csv   re-analyse a finished run

Protocol (phase, DAC0 noise SD in input units where 1 unit = 200 codes):
    calibrate  10 s  SD 0     noise floor of both channels (keep the LDR undisturbed)
    sd1        60 s  SD 1.0   precision must track 1/SD^2
    sd05       60 s  SD 0.5
    sd2        60 s  SD 2.0
    switch     60 s  SD 0.1   operator waves a hand over the LDR: the noisy channel swaps
    back       60 s  SD 1.0   keep still; recovery of the LDR precision is timed
    constant   60 s  SD 0     a healthy constant channel: may reach the clamp, occupancy reported
    dead       30 s  A2 reads 0 (injected broken wire), then repair 30 s
    stuck      30 s  A2 frozen at its last value, then repair 30 s
    missing    30 s  A2 frames flagged invalid, then repair 30 s
Faults are injected in the MCU (INJ) so the host sees them only as frames; the host logs what
it injected. Touch, vibration and distance are NOT added here: CFG-CORE has two channels, and
a five-way precision-normalised sum is a separate fusion extension that needs its own manifest.
"""
from __future__ import annotations

import argparse
import csv
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
sys.path.insert(0, os.path.join(HERE, "..", "A1_split_brain_hil"))
import apgi_adapter as AD          # noqa: E402
import frames as FR                # noqa: E402
import manifest as MF              # noqa: E402
import sensor_states as SS         # noqa: E402
import apgi_link as L              # noqa: E402
import a1_host as A1               # noqa: E402

SCALE = 200.0
# name, seconds, gen SD (units), injection on channel 0, operator prompt
PHASES = [
    ("calibrate", 10, 0.0, "none", "Keep the photoresistor undisturbed (noise-floor calibration)."),
    ("sd1", 60, 1.0, "none", ""),
    ("sd05", 60, 0.5, "none", ""),
    ("sd2", 60, 2.0, "none", ""),
    ("switch", 60, 0.1, "none", "NOW wave your hand slowly over the photoresistor until told to stop."),
    ("back", 60, 1.0, "none", "STOP waving; keep the photoresistor undisturbed."),
    ("constant", 60, 0.0, "none", ""),
    ("dead", 30, 1.0, "dead", ""),
    ("repair_dead", 30, 1.0, "none", ""),
    ("stuck", 30, 1.0, "stuck", ""),
    ("repair_stuck", 30, 1.0, "none", ""),
    ("missing", 30, 1.0, "missing", ""),
    ("repair_missing", 30, 1.0, "none", ""),
]
ROW_COLS = ["phase"] + A1.ROW_COLS


def run(a):
    phases = [(n, (s / 2 if a.quick and n != "calibrate" else s), sd, inj, msg) for n, s, sd, inj, msg in PHASES]
    man = MF.load(a.manifest, allow_pending=a.allow_pending)
    inp = MF.load_inputs("INPUT-HY1")
    a.period_ms = inp.inputs["frame_period_ms"]
    link, hello = A1.open_link(a, "HY1")
    stamp = time.strftime("%Y%m%d_%H%M%S")
    base = a.out or os.path.join("logs", f"a5_{stamp}")
    calib = int(phases[0][1] * 1000 / a.period_ms)

    def on_diag(c, src, stim):
        if stim:
            link.send("DIAG")
            print(f"  diagnostic: {src} suspected frozen, DAC0 step sent")
        else:
            print(f"  diagnostic: {src} suspected frozen - change its light level now (cover/uncover)")

    pipe = A1.Pipeline(man, inp, a.seed, calib, on_diag=on_diag, stim_sources={"a2"})
    raw = A1.RawLog(base + "_raw.csv", dict(MF.provenance("A5", hello), mode="A5 protocol raw frames",
                                            manifest=man.id, input_map=inp.id, seed=a.seed))
    log = None
    n_ev = 0
    starts = {}
    link.send("GEN:0," + str(a.seed))
    link.send("START")
    print(f"A5 on HY-1 with {man.id}. Log: {base}_rows.csv")
    for name, secs, sd, inj, msg in phases:
        if L.stop_requested():
            break
        link.send(f"GEN:{int(round(sd * SCALE))}")
        link.send(f"INJ:0,{inj}")
        raw.line(time.time(), f"#PHASE,{name},sd={sd},inj0={inj}")
        print(f"[{name}] {secs:.0f} s, DAC SD {sd} units, injection A2={inj}" + (f"\n  >>> {msg}" if msg else ""))
        if log:
            log.comment(f"phase={name} sd_units={sd} inj0={inj} host_s={time.time()!r}")
        t_end = time.time() + secs
        first = True
        while time.time() < t_end and not L.stop_requested():
            for line in link.read_lines():
                raw.line(time.time(), line)
                fr = FR.parse_D(line)
                if fr is None:
                    continue
                if first:
                    first = False
                    starts[name] = fr["t_us"]
                    if log:
                        log.comment(f"phase_start {name} {fr['t_us']}")
                rows, notes = pipe.process(fr)
                if rows and log is None:
                    log = AD.RowLog(base + "_rows.csv", ROW_COLS,
                                    A1.run_header(man, inp, pipe, {"mode": "A5 protocol", "firmware": hello,
                                                                    "raw_log": base + "_raw.csv"}))
                    for k, v in starts.items():
                        log.comment(f"phase_start {k} {v}")
                for n in notes:
                    print("  " + n)
                    if log:
                        log.comment(n)
                for r in rows:
                    r["phase"] = name
                    log.row(r)
                    if r["B"] and not r["held"]:
                        n_ev += 1
                        link.send(f"EV:{n_ev}")
    link.send("INJ:0,none")
    link.send("GEN:OFF")
    link.send("STOP")
    raw.close(); link.close()
    if log:
        log.close({"quick": a.quick, "grid": pipe.grid.stats, "events": n_ev,
                   "state_counts_e": pipe.chan["e"].counts, "state_counts_i": pipe.chan["i"].counts})
        print(f"Stopped. {log.n} rows. Analysing...\n")
        return report(base + "_rows.csv", pipe.noise)
    return 1


def _f(r, k):
    v = r.get(k, "")
    return float(v) if v not in ("", None) else math.nan


def report(path, noise=None):
    hdr, rows = AD.read_rows(path)
    quick = hdr.get("quick") == "True"
    starts = {}
    with open(path) as f:
        for ln in f:
            if ln.startswith("# phase_start "):
                _, _, name, t = ln.split()
                starts[name] = int(t)
    settle_ticks = 1500                     # skip 3 x T_e = 15 s after each change (EMA settling)
    if noise is None:
        noise = eval(hdr.get("noise_floor_codes_var", "{}"), {})        # written by this program
    nv_e = noise.get("a2", 1.0) / SCALE ** 2
    by = {}
    for r in rows:
        by.setdefault(r["phase"], []).append(r)
    checks = []

    def chk(name, ok, detail):
        checks.append((name, ok, detail))
        print(f"  [{'PASS' if ok else 'FAIL' if ok is False else 'INFO'}] {name}  ({detail})")

    def tail(ph):
        rs = by.get(ph, [])
        return rs[settle_ticks:] if len(rs) > settle_ticks + 100 else rs[len(rs) // 2:]

    def mean(rs, k):
        xs = [_f(r, k) for r in rs if r.get(k) not in ("", None)]
        return sum(xs) / len(xs) if xs else math.nan

    def share(rs):
        de = mean([{"d": abs(_f(r, "drive_e"))} for r in rs], "d")
        di = mean([{"d": abs(_f(r, "drive_i"))} for r in rs], "d")
        return de / (de + di) if de + di > 0 else math.nan

    def weight(rs):
        return mean([{"w": _f(r, "pi_rel_e") / (_f(r, "pi_rel_e") + _f(r, "pi_rel_i"))} for r in rs], "w")

    print("Phase summary (after the first 15 s of each phase, or its second half if shorter):")
    print(f"{'phase':16s}{'rows':>6s}{'pi_e':>9s}{'pi_i':>9s}{'w_e':>7s}{'share_e':>9s}{'clamp':>7s}  states(e)")
    for ph in [p[0] for p in PHASES]:
        rs = tail(ph)
        if not by.get(ph):
            print(f"{ph:16s}{0:6d}   (no model rows: channel excluded or model paused)")
            continue
        st = {}
        for r in by[ph]:
            st[r["state_e"]] = st.get(r["state_e"], 0) + 1
        print(f"{ph:16s}{len(by[ph]):6d}{mean(rs, 'pi_e'):9.3f}{mean(rs, 'pi_i'):9.3f}{weight(rs):7.3f}"
              f"{share(rs):9.3f}{mean(rs, 'clamp_pi'):7.2f}  {st}")
    print("\nChecks:")
    tol = 0.10 if not quick else 0.25
    pis = {}
    for ph, sd in (("sd05", 0.5), ("sd1", 1.0), ("sd2", 2.0)):
        exp = 1.0 / (sd * sd + nv_e)
        got = mean(tail(ph), "pi_e")
        pis[ph] = got
        chk(f"precision tracks 1/SD^2 at SD {sd}", abs(got / exp - 1) <= tol,
            f"mean Pi_e {got:.4f}, expected {exp:.4f} ({100 * (got / exp - 1):+.1f}%, tolerance {tol:.0%})")
    chk("precision ordering SD 0.5 > 1 > 2", pis["sd05"] > pis["sd1"] > pis["sd2"],
        ", ".join(f"{k} {v:.3f}" for k, v in pis.items()))
    w1, w4 = weight(tail("sd1")), weight(tail("switch"))
    pi_i1, pi_i4 = mean(tail("sd1"), "pi_i"), mean(tail("switch"), "pi_i")
    chk("switching the noisy channel moves precision and drive share together",
        w4 > w1 and pi_i4 < pi_i1 and share(tail("switch")) > share(tail("sd1")),
        f"w_e {w1:.3f} -> {w4:.3f}, Pi_i {pi_i1:.3f} -> {pi_i4:.3f}, share_e {share(tail('sd1')):.3f} -> "
        f"{share(tail('switch')):.3f} (needs the operator's hand on the LDR)")
    rec = recovery(by.get("back", []), "pi_i", pi_i1)
    chk("LDR precision recovery time after the switch", None, rec)
    cst = by.get("constant", [])
    chk("constant channel: processed, clamp occupancy reported", bool(cst),
        f"rows {len(cst)}, Pi clamp occupancy {mean(cst, 'clamp_pi'):.2f}, states "
        f"{sorted(set(r['state_e'] for r in cst))}")
    gap_ticks = 25
    for fault in ("dead", "stuck", "missing"):
        rs = by.get(fault, [])
        unflagged = [r for r in rs if r["raw_e"] not in ("", None) and r["state_e"] not in SS.USABLE]
        chk(f"{fault}: a flagged reading never reaches the model", not unflagged,
            f"{len(unflagged)} rows used a fresh value from an unusable channel")
        flag = next((i for i, r in enumerate(rs) if r["state_e"] not in SS.USABLE), None)
        if flag is None:
            chk(f"{fault}: classified", False, "the fault was never classified")
            continue
        t_flag = next((int(r["t_us"]) for r in rs[flag:] if r["t_us"]), None)
        det = (t_flag - starts[fault]) / 1000 if t_flag and fault in starts else math.nan
        after = rs[flag:]
        chk(f"{fault}: classified as {sorted(set(r['state_e'] for r in after))}", True,
            f"detected {det:.0f} ms after injection (declared frozen run length 50 frames); "
            f"before that the fault is indistinguishable from a valid reading")
        chk(f"{fault}: loses influence once flagged (model paused within the gap limit)",
            len(after) <= gap_ticks + 1, f"{len(after)} model ticks after flagging, all held-forward")
        rep = by.get("repair_" + fault, [])
        t_res = next((int(r["t_us"]) for r in rep if r["t_us"]), None)
        rl = (t_res - starts.get("repair_" + fault, t_res)) / 1000 if t_res else math.nan
        chk(f"{fault}: recovery after repair", None,
            f"model resumed in a new segment {rl:.0f} ms after repair; " + recovery(rep, "pi_e", pis["sd1"]))
    bad = [c for c in checks if c[1] is False]
    print(f"\n{sum(1 for c in checks if c[1])} passed, {len(bad)} failed, "
          f"{sum(1 for c in checks if c[1] is None)} informational")
    return 1 if bad else 0


def recovery(rs, key, target):
    if not rs:
        return "no model rows after repair"
    t0 = int(rs[0]["tick"])
    seg0 = rs[0]["seg"]
    for r in rs:
        v = _f(r, key)
        if not math.isnan(v) and abs(v / target - 1) <= 0.10:
            return (f"{key} within 10% of its earlier level {(int(r['tick']) - t0) * 0.01:.1f} s after "
                    "resuming (the new segment restarts the estimators at Sigma = 1)")
    return f"{key} not back within 10% during the phase"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--manifest", default="CFG-CORE")
    ap.add_argument("--allow-pending", action="store_true")
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--quick", action="store_true", help="phases one sixth as long (simulator only)")
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.cmd == "report":
        if not a.file:
            sys.exit("report needs a rows file")
        sys.exit(report(a.file))
    L.install_stop_handler()
    sys.exit(run(a))


if __name__ == "__main__":
    main()
