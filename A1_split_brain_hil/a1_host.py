#!/usr/bin/env python3
"""A1 sensor and model loop on the pinned reference core (master plan section A1).

The STM32 acquires and timestamps (apgi_sensor_hub 2.x); Linux runs the model
through common/apgi_adapter.py, which calls apgi_ref.core_step and nothing else.

  python3 a1_host.py capture [--minutes 10]              raw frames only, model disabled
  python3 a1_host.py replay logs/a1_capture_X.csv        capture -> model rows (offline)
  python3 a1_host.py check  logs/a1_capture_X.csv        replay twice; hashes must match
  python3 a1_host.py check  logs/a1_live_X_raw.csv --rows logs/a1_live_X_rows.csv
                                                         live rows vs offline replay, round-trip exact
  python3 a1_host.py live [--manifest CFG-CORE] [--display] [--minutes M]
  python3 a1_host.py selftest                            the five acceptance tests (a1_tests.py)

Every run names one manifest (default CFG-CORE; ENG-1-UNIT needs --allow-pending)
and one input map (default INPUT-S1). Outputs go to logs/:
  *_raw.csv     every MCU line with its host receive time (replayable)
  *_rows.csv    one row per model tick, round-trip floats, state and event hashes at the end
  *_events.csv  model events and the measured D6 edge (MCU clock)
"""
from __future__ import annotations

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
import apgi_adapter as AD          # noqa: E402
import frames as FR                # noqa: E402
import manifest as MF              # noqa: E402
import sensor_states as SS         # noqa: E402
import apgi_link as L              # noqa: E402

ROW_COLS = ["seg", "frame_seq", "t_us", "held", "raw_e", "raw_i", "state_e", "state_i"] + AD.MODEL_COLS + \
    AD.TIMING_COLS


class Pipeline:
    """frames -> sensor states -> fixed grid -> adapter. Identical for live and replay."""

    def __init__(self, man, inp, seed, calib_frames, noise_override=None, on_diag=None, stim_sources=()):
        self.man, self.inp = man, inp
        self.params = dict(man.params)
        self.cfg = inp.inputs
        self.src_e, self.src_i = self.cfg["x_e"]["source"], self.cfg["x_i"]["source"]
        self.draws = AD.TickDraws(seed, stream=1)
        self.calib_frames = calib_frames
        self.calib = []
        self.noise = dict(noise_override or {})
        self.on_diag = on_diag
        self.chan = None
        self.adapter = None
        self.grid = None
        self.seg = 0
        self.notes = []
        self.dial_theta0 = None
        self.stim_sources = set(stim_sources)  # channels with an electrical diagnostic stimulus (DIAG)
        self.watch = {"e": None, "i": None}

    def _kind(self, src):
        return "digital" if src in ("touch", "vib") else "analog"

    def _start_model(self):
        role = self.cfg.get("dial_role", "logged_only")
        if role == "theta0_at_start":
            dial = sum(FR.raw_value(f, "dial") for f in self.calib) / len(self.calib)
            self.dial_theta0 = 0.30 + 0.60 * dial / 4095.0
            self.params["theta0"] = self.dial_theta0
            self.notes.append(f"dial_role=theta0_at_start theta0={self.dial_theta0!r} (locked for the session)")
        elif role not in ("logged_only", "none"):
            raise MF.ManifestError(f"dial_role {role!r} has no slot in apgi_ref.core_step")
        for src in (self.src_e, self.src_i):
            if self._kind(src) == "analog" and src not in self.noise:
                codes = [FR.raw_value(f, src) for f in self.calib if FR.is_valid(f, src)]
                self.noise[src] = SS.calibrate_noise(codes)
        run = self.cfg.get("frozen_run_samples", 50)
        sat = self.cfg.get("saturation_codes", [0, 4095])
        ch = self.cfg.get("constant_handling", "model")
        self.constant_handling = {c: ch.get(f"x_{c}", "model") if isinstance(ch, dict) else ch for c in ("e", "i")}
        self.chan = {c: SS.ChannelState(src, self._kind(src), self.noise.get(src), run, sat,
                                        constant_handling=self.constant_handling[c])
                     for c, src in (("e", self.src_e), ("i", self.src_i))}
        self.adapter = AD.Adapter(self.params)
        self.grid = AD.ModelGrid(self.params["dt"], self.cfg.get("gap_limit_s", 0.25))

    def header(self):
        h = {"effective_params_sha256": MF.canonical_sha256(self.params),
             "noise_floor_codes_var": {k: round(v, 6) for k, v in self.noise.items()},
             "calibration_frames": self.calib_frames, "dt": self.params["dt"],
             "constant_handling": getattr(self, "constant_handling", self.cfg.get("constant_handling", "model"))}
        h.update(self.draws.header())
        return h

    def x_of(self, frame, src, cfg):
        raw = FR.raw_value(frame, src)
        return raw, (raw - cfg["offset"]) / cfg["scale"]

    def process(self, frame):
        """Returns (rows, notes). rows are dicts with ROW_COLS keys."""
        if self.adapter is None:
            self.calib.append(frame)
            if len(self.calib) >= self.calib_frames:
                self._start_model()
                return [], [f"calibration done: noise floor {self.noise}"]
            return [], []
        raw_e, x_e = self.x_of(frame, self.src_e, self.cfg["x_e"])
        raw_i, x_i = self.x_of(frame, self.src_i, self.cfg["x_i"])
        st_e = self.chan["e"].update(raw_e, FR.is_valid(frame, self.src_e))
        st_i = self.chan["i"].update(raw_i, FR.is_valid(frame, self.src_i))
        for c, raw in (("e", raw_e), ("i", raw_i)):
            self._diagnose(c, raw)
        obs = dict(boot=frame["boot"], seq=frame["seq"], t_us=frame["t_us"],
                   x_e=x_e, x_i=x_i, ok_e=self.chan["e"].usable, ok_i=self.chan["i"].usable)
        rows, notes = [], []
        for kind, info in self.grid.feed(obs):
            if kind == "split":
                self.seg += 1
                self.adapter.reset()
                notes.append(f"segment {self.seg}: {info}")
            elif kind == "step":
                u = self.draws(self._global_tick(info["k"]))
                row = self.adapter.step(info["x_e"], info["x_i"], u)
                row.update(seg=self.seg, frame_seq=frame["seq"] if not info["held"] else "",
                           t_us=frame["t_us"] if info["t_us"] is not None else "",
                           held=info["held"], raw_e=raw_e if not info["held_e"] else "",
                           raw_i=raw_i if not info["held_i"] else "", state_e=st_e, state_i=st_i)
                rows.append(row)
            else:
                notes.append(f"{kind}: {info}")
        return rows, notes

    def _diagnose(self, c, raw):
        """Diagnostic of a suspected-frozen channel, decided from frames only (so a replay
        reaches the same verdict). With an electrical stimulus (DIAG: DAC0 +400 codes for
        200 ms) the window is 40 frames; otherwise the operator is asked to change the input
        and the window is 300 frames. Pass = the reading moved by more than max(6 sd, 20) codes."""
        ch, src = self.chan[c], (self.src_e if c == "e" else self.src_i)
        w = self.watch[c]
        if w is None and ch.diag_requested:
            ch.diag_requested = False
            n = 40 if src in self.stim_sources else 300
            thr = max(6.0 * (self.noise.get(src, 1.0) ** 0.5), 20.0)
            self.watch[c] = dict(ref=raw, left=n, moved=False, thr=thr)
            if self.on_diag:
                self.on_diag(c, src, src in self.stim_sources)
            return
        if w is not None:
            if raw is not None and w["ref"] is not None and abs(raw - w["ref"]) > w["thr"]:
                w["moved"] = True
            w["left"] -= 1
            if w["left"] <= 0:
                ch.diagnostic_done(w["moved"])
                self.watch[c] = None

    def _global_tick(self, k):
        # draws are indexed by (segment, tick) so a split never reuses a draw
        return (self.seg << 40) + k


def load_config(a):
    man = MF.load(a.manifest, allow_pending=a.allow_pending)
    inp = MF.load_inputs(a.inputs)
    if a.dial_role:
        inp.inputs = dict(inp.inputs, dial_role=a.dial_role)
    if getattr(a, "constant_handling", None):
        inp.inputs = dict(inp.inputs, constant_handling=a.constant_handling)
    return man, inp


def run_header(man, inp, pipe, extra):
    h = MF.provenance("A1", extra.pop("firmware", None))
    h.update(man.header())
    h.update(inp.header())
    if pipe.cfg.get("dial_role") != inp.meta["inputs"].get("dial_role"):
        h["dial_role_override"] = pipe.cfg.get("dial_role")
    if pipe.cfg.get("constant_handling") != inp.meta["inputs"].get("constant_handling"):
        h["constant_handling_override"] = pipe.cfg.get("constant_handling")
    h.update(pipe.header())
    h.update(extra)
    return h


# ----------------------------------------------------------------------------- replay
def read_raw(path):
    """Yields (host_time, line) from a *_raw.csv capture."""
    with open(path) as f:
        for ln in f:
            if ln.startswith("#") or ln.startswith("host_s,"):
                continue
            t, _, line = ln.rstrip("\n").partition(",")
            yield float(t), line


def replay(a, raw_path, out_path, quiet=False):
    man, inp = load_config(a)
    pipe = Pipeline(man, inp, a.seed, a.calib_frames)
    first = True
    log = None
    for _, line in read_raw(raw_path):
        fr = FR.parse_D(line)
        if fr is None:
            continue
        rows, notes = pipe.process(fr)
        if rows and first:
            log = AD.RowLog(out_path, ROW_COLS, run_header(man, inp, pipe, {"mode": "replay", "source": raw_path}))
            first = False
        for n in notes:
            if log:
                log.comment(n)
        for r in rows:
            log.row(r)
    if log is None:
        sys.exit("replay: no model rows (capture shorter than the calibration window?)")
    log.close({"grid": pipe.grid.stats})
    if not quiet:
        s, e = log.hashes()
        print(f"replayed {raw_path} -> {out_path}: {log.n} rows, state_hash {s[:16]}, event_hash {e[:16]}")
    return log.hashes(), out_path


def check(a):
    h1, p1 = replay(a, a.file, a.file.replace(".csv", "") + "_replay1.csv", quiet=True)
    h2, p2 = replay(a, a.file, a.file.replace(".csv", "") + "_replay2.csv", quiet=True)
    ok = h1 == h2
    print(f"replay 1: state {h1[0][:16]} event {h1[1][:16]}\nreplay 2: state {h2[0][:16]} event {h2[1][:16]}")
    print("PASS replay twice: identical" if ok else "FAIL replay twice: hashes differ")
    if a.rows:
        hdr, live = AD.read_rows(a.rows)
        _, off = AD.read_rows(p1)
        cols = [c for c in ROW_COLS if c not in AD.TIMING_COLS]
        bad = [(i, c) for i, (x, y) in enumerate(zip(live, off)) for c in cols if x.get(c) != y.get(c)]
        same_len = len(live) == len(off)
        ok2 = same_len and not bad
        print(f"live rows {len(live)}, offline rows {len(off)}; mismatching cells: {len(bad)}"
              + (f" (first: row {bad[0][0]} column {bad[0][1]})" if bad else ""))
        print("PASS live vs offline: every row matches at round-trip precision" if ok2
              else "FAIL live vs offline")
        ok = ok and ok2
    sys.exit(0 if ok else 1)


# ----------------------------------------------------------------------------- live link
def open_link(a, profile):
    L.require_router_stopped()
    L.install_stop_handler()
    link = L.Link(a.port, a.baud)
    link.send("STOP")
    hello = link.wait_for("H,", timeout_s=3, resend="HELLO")
    if not hello:
        sys.exit("No HELLO from the MCU. Is apgi_sensor_hub 2.x uploaded, and is the UART free (link.sh take)?")
    h = FR.parse_H(hello) or {}
    if not h.get("fw", "").startswith(("apgi_sensor_hub 2", "apgi_ignition_viz 2", "sim_hub")):
        sys.exit(f"Wrong firmware: {hello}\nUpload apgi_sensor_hub 2.x (A1/A5) or apgi_ignition_viz 2.x (A3).")
    for cmd in (f"PROFILE:{profile}", f"RATE:{a.period_ms}"):
        link.send(cmd)
        r = link.wait_for("A,", timeout_s=2)
        if not r or ",ok" not in r:
            sys.exit(f"MCU refused {cmd}: {r}")
    hello = link.wait_for("H,", timeout_s=3, resend="HELLO")       # log the metadata actually in force
    return link, hello


class RawLog:
    def __init__(self, path, header):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.f = open(path, "w", buffering=1 << 16)
        for k, v in header.items():
            self.f.write(f"# {k}={v}\n")
        self.f.write("host_s,line\n")
        self.n = 0

    def line(self, t, line):
        self.f.write(f"{t!r},{line}\n")
        self.n += 1

    def close(self):
        self.f.flush()
        os.fsync(self.f.fileno())
        self.f.close()


def capture(a):
    link, hello = open_link(a, "S1")
    out = a.out or L.timestamped("a1_capture")
    raw = RawLog(out, dict(MF.provenance("A1", hello), mode="capture (model disabled)",
                           period_ms=a.period_ms, profile="S-1"))
    link.send("START")
    t_end = time.time() + 60 * a.minutes
    n = 0
    print(f"Capturing raw frames for {a.minutes} min to {out} (model disabled). Ctrl+C stops early.")
    while not L.stop_requested() and time.time() < t_end:
        for line in link.read_lines():
            raw.line(time.time(), line)
            n += line.startswith("D,")
            if n and n % 3000 == 0 and line.startswith("D,"):
                print(f"{n} frames")
    link.send("STOP")
    raw.close(); link.close()
    print(f"Stopped. {n} frames in {out}\nNext: python3 a1_host.py check {out}")


def live(a):
    man, inp = load_config(a)
    link, hello = open_link(a, "S1")
    stamp = time.strftime("%Y%m%d_%H%M%S")
    base = a.out or os.path.join("logs", f"a1_live_{stamp}")
    def on_diag(c, src, stim):
        print(f"  channel {src} looks frozen: change its input now (cover/uncover the sensor) for the diagnostic")

    pipe = Pipeline(man, inp, a.seed, a.calib_frames, on_diag=on_diag)
    raw = RawLog(base + "_raw.csv", dict(MF.provenance("A1", hello), mode="live raw frames",
                                         manifest=man.id, input_map=inp.id, seed=a.seed))
    ev_f = open(base + "_events.csv", "w")
    ev_f.write("n,seg,tick,frame_seq,frame_t_us,host_send_s,t_us_cmd,t_us_led,frame_to_led_us\n")
    pending = {}
    log = None
    link.send("START")
    print(f"A1 live with {man.id} ({man.status}), input map {inp.id}. Keep the sensors still for "
          f"{a.calib_frames * a.period_ms / 1000:.0f} s of noise-floor calibration. Ctrl+C stops.")
    if man.pending:
        print("WARNING: manifest is PENDING approval; this run is a test run only.")
    t_end = time.time() + 60 * a.minutes if a.minutes else None
    last_disp, n_ev, last_status = 0.0, 0, time.time()
    margin = 0.0
    while not L.stop_requested() and (t_end is None or time.time() < t_end):
        for line in link.read_lines():
            now = time.time()
            raw.line(now, line)
            e = FR.parse_E(line)
            if e and e["n"] in pending:
                p = pending.pop(e["n"])
                ev_f.write(f"{e['n']},{p[0]},{p[1]},{p[2]},{p[3]},{p[4]!r},{e['t_us_cmd']},{e['t_us_led']},"
                           f"{(e['t_us_led'] - p[3]) % (1 << 32)}\n")
                continue
            fr = FR.parse_D(line)
            if fr is None:
                continue
            rows, notes = pipe.process(fr)
            if rows and log is None:
                log = AD.RowLog(base + "_rows.csv", ROW_COLS,
                                run_header(man, inp, pipe, {"mode": "live", "firmware": hello,
                                                            "raw_log": base + "_raw.csv"}))
            for n in notes:
                print(n)
                if log:
                    log.comment(n)
            for r in rows:
                log.row(r)
                margin = r["S_pre"] - r["theta_eff"]
                if r["B"] and not r["held"]:
                    n_ev += 1
                    pending[n_ev] = (r["seg"], r["tick"], fr["seq"], fr["t_us"], time.time())
                    link.send(f"EV:{n_ev}")
            if a.display and now - last_disp >= 1.0 / a.display_hz:
                link.send(f"X:{int(round(margin * 1000))}")
                last_disp = now
            if now - last_status > 5 and log:
                last_status = now
                st = pipe.adapter.state
                print(f"tick {pipe.adapter.tick:7d} seg {pipe.seg}  S={st['S']:+.4f} theta={st['theta']:.4f} "
                      f"events={n_ev}  states e={pipe.chan['e'].state} i={pipe.chan['i'].state}")
    link.send("STOP")
    t_drain = time.time() + 0.3                    # frames already in flight are logged AND modelled,
    while time.time() < t_drain:                   # so the offline replay sees exactly the same input
        for line in link.read_lines():
            raw.line(time.time(), line)
            fr = FR.parse_D(line)
            if fr is not None and log is not None:
                for r in pipe.process(fr)[0]:
                    log.row(r)
    raw.close(); ev_f.close(); link.close()
    if log:
        log.close({"grid": pipe.grid.stats, "events": n_ev, "unconfirmed_led_edges": len(pending)})
        print(f"Stopped. {log.n} rows, {n_ev} events.\n  rows:   {base}_rows.csv\n  raw:    {base}_raw.csv\n"
              f"  events: {base}_events.csv\nReplay check: python3 a1_host.py check {base}_raw.csv "
              f"--rows {base}_rows.csv --manifest {man.id} --seed {a.seed} --inputs {a.inputs}"
              + (f" --dial-role {a.dial_role}" if a.dial_role else "")
              + (f" --constant-handling {a.constant_handling}" if a.constant_handling else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["capture", "replay", "check", "live", "selftest"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--rows", help="check: live rows file to compare with the offline replay")
    ap.add_argument("--manifest", default="CFG-CORE")
    ap.add_argument("--allow-pending", action="store_true", help="allow a pending manifest (ENG-1-UNIT)")
    ap.add_argument("--inputs", default="INPUT-S1")
    ap.add_argument("--dial-role", choices=["logged_only", "theta0_at_start"], default=None)
    ap.add_argument("--constant-handling", choices=list(SS.CONSTANT_HANDLING), default=None,
                    help="flat/rest readings (VALID_CONSTANT): 'model' (default) or 'gap' (pause, new segment)")
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--calib-frames", type=int, default=500, help="noise-floor calibration frames (5 s at 100 Hz)")
    ap.add_argument("--period-ms", type=int, default=10)
    ap.add_argument("--minutes", type=float, default=None)
    ap.add_argument("--display", action="store_true", help="send margin snapshots to the A3 matrix")
    ap.add_argument("--display-hz", type=float, default=15.0)
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.display_hz < 10 or a.display_hz > 20:
        sys.exit("--display-hz must be 10..20 (master plan A3)")
    if a.cmd == "selftest":
        import a1_tests
        sys.exit(a1_tests.main([]))
    if a.cmd == "capture":
        a.minutes = 10 if a.minutes is None else a.minutes
        capture(a)
    elif a.cmd == "live":
        live(a)
    else:
        if not a.file:
            sys.exit(f"{a.cmd} needs a capture file")
        if a.cmd == "replay":
            replay(a, a.file, a.out or a.file.replace(".csv", "") + "_rows.csv")
        else:
            check(a)


if __name__ == "__main__":
    main()
