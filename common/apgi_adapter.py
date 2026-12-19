"""apgi_adapter.py - the one model path for every APGI app (master plan rules 1, 2, 4, 5, 8).

Layers, each in its own class so a recorded run replays through identical code:

    frames (common/frames.py)          parse MCU lines; no model knowledge
    sensor states (sensor_states.py)   per-channel classification; decides valid / gap
    ModelGrid (here)                   fixed model grid: rejects duplicates, backwards
                                       or non-finite frames, holds the last valid
                                       observation over short gaps, splits segments
    TickDraws (here)                   random draws indexed by model tick
    Adapter (here)                     the transition: apgi_ref.core_state / core_step,
                                       nothing else
    RowLog (here)                      round-trip (repr) CSV rows + state/event hashes

The adapter never changes the model. Sensor problems are handled before it
(rule 14): the model sees valid input or a declared gap.
"""
from __future__ import annotations

import hashlib
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import apgi_ref as R  # noqa: E402

TOL_ABS, TOL_REL = 1e-12, 1e-9          # SSOT TC-18 float64 rule: |a - ref| <= 1e-12 + 1e-9*|ref|


def close(a, ref):
    return abs(a - ref) <= TOL_ABS + TOL_REL * abs(ref)


# ----------------------------------------------------------------------------- draws
class TickDraws:
    """u(tick) for one stream: Philox4x64 keyed by (seed, stream), counter = (tick, 0, 0, 0),
    first double. Independent of how ticks are batched (rule 4)."""

    ALGORITHM = "numpy.random.Philox key=(seed,stream) counter=(tick,0,0,0), Generator.random() first value"

    def __init__(self, seed, stream=1):
        self.seed, self.stream = int(seed), int(stream)

    def __call__(self, tick):
        return float(np.random.Generator(np.random.Philox(key=[self.seed, self.stream],
                                                          counter=[int(tick), 0, 0, 0])).random())

    def header(self):
        return {"draw_algorithm": self.ALGORITHM, "draw_seed": self.seed, "draw_stream": self.stream}


class StoredDraws:
    """Parity mode: draws read from a file (one per tick) or a dict tick -> u."""

    ALGORITHM = "stored uniform draws"

    def __init__(self, draws):
        self.d = draws

    def __call__(self, tick):
        return float(self.d[tick])

    def header(self):
        return {"draw_algorithm": self.ALGORITHM}


# ----------------------------------------------------------------------------- transition
class Adapter:
    """Thin wrapper over apgi_ref: state lives here, maths lives in apgi_ref."""

    def __init__(self, params, ref=R):
        self.R = ref
        self.p = dict(params)
        self.reset()

    def reset(self):
        self.state = self.R.core_state(self.p)
        self.tick = 0

    def state_hash(self):
        s = self.state
        keys = ("S", "theta", "r", "B_prev", "xhat_e", "xhat_i", "mu_e", "s2_e", "mu_i", "s2_i")
        txt = "|".join(repr(s[k]) for k in keys) + "|" + repr(s["ref_e"]) + repr(s["ref_i"])
        return hashlib.sha256(txt.encode()).hexdigest()

    def step(self, x_e, x_i, u):
        """One model tick. Raises apgi_ref.NonFiniteInputError on NaN/Inf; the state is then unchanged."""
        pre = self.state
        t0 = time.perf_counter()
        post, log = self.R.core_step(pre, x_e, x_i, self.p, u)
        proc_us = (time.perf_counter() - t0) * 1e6
        p = self.p
        lam = R.leak_gain(p["dt"], p["tau_S"])
        haz = R.hazard_prob(p["r_max"], log["B_prop"], p["dt"])
        row = dict(
            tick=self.tick, x_e=float(x_e), x_i=float(x_i), u=float(u),
            S_pre=pre["S"], theta_pre=pre["theta"], theta_eff=log["theta_eff"],
            eps_e=log["eps_e"], eps_i=log["eps_i"], z_e=log["z_e"], z_i=log["z_i"], z_i_eff=log["z_i_eff"],
            pi_e=log["pi_e"], pi_i=log["pi_i"], pi_e_eff=log["pi_e_eff"], pi_i_eff=log["pi_i_eff"],
            pi_rel_e=log["pi_e_eff"] / p["pi_bar_e"], pi_rel_i=log["pi_i_eff"] / p["pi_bar_i"],
            drive_e=(log["pi_e_eff"] / p["pi_bar_e"]) * R.excess(log["z_e"]),
            drive_i=(log["pi_i_eff"] / p["pi_bar_i"]) * R.excess(log["z_i_eff"]),
            S_inst=log["S_inst"], C=log["C"], V=log["V"], B_prop=log["B_prop"], hazard_p=haz,
            B=log["B"], retained=int(log["B"] == 1), retention_rho=p["rho_retain"] if log["B"] else 1.0,
            leak_lambda=lam, r_post=post["r"], S_post=post["S"], theta_post=post["theta"],
            theta_floor_hit=int(post["theta"] == p["theta_floor"]),
            clamp_pi=int(log["clamp_pi"]), clamp_ne=int(log["clamp_ne"]),
            proc_us=proc_us, deadline_ok=int(proc_us < p["dt"] * 1e6))
        self.state = post
        self.tick += 1
        return row


MODEL_COLS = ["tick", "x_e", "x_i", "u", "S_pre", "theta_pre", "theta_eff", "eps_e", "eps_i", "z_e", "z_i",
              "z_i_eff", "pi_e", "pi_i", "pi_e_eff", "pi_i_eff", "pi_rel_e", "pi_rel_i", "drive_e", "drive_i",
              "S_inst", "C", "V", "B_prop", "hazard_p", "B", "retained", "retention_rho", "leak_lambda", "r_post",
              "S_post", "theta_post", "theta_floor_hit", "clamp_pi", "clamp_ne"]
TIMING_COLS = ["proc_us", "deadline_ok"]          # excluded from replay hashes


# ----------------------------------------------------------------------------- fixed grid
class ModelGrid:
    """Maps timestamped, per-channel-validated observations onto the fixed model grid (rule 5).

    feed(obs) with obs = dict(boot, seq, t_us, x_e, x_i, ok_e, ok_i, key) returns a list of
    events: ("step", tick_info) for each model tick to run, ("reject", reason), ("gap", n_ticks),
    ("split", reason), ("pause", reason), ("resume", reason).

    * a new boot ID, or a gap beyond gap_limit_s, starts a new segment (state restarted);
    * a repeated or backwards timestamp or sequence, or a non-finite value, is rejected
      before any state changes;
    * missing ticks up to the gap limit are filled by holding the last valid observation
      forward (flag held=1); never back-filled from a later reading;
    * a channel that stays invalid beyond the gap limit pauses the model (CFG-CORE needs
      both channels); it resumes in a new segment when both channels are valid again.
    """

    def __init__(self, dt, gap_limit_s):
        self.dt_us = dt * 1e6
        self.gap_ticks = max(0, int(round(gap_limit_s / dt)))
        self.segment = 0
        self.boot = None
        self._reset_segment()
        self.stats = dict(rejected=0, gaps=0, gap_ticks=0, splits=0, pauses=0)

    def _reset_segment(self):
        self.t0 = None
        self.last_k = -1
        self.last_seq = None
        self.last_t = None
        self.hold = {"e": None, "i": None}
        self.bad_run = {"e": 0, "i": 0}
        self.paused = False
        self.new_segment = True

    def _split(self, reason):
        self.segment += 1
        self.stats["splits"] += 1
        self._reset_segment()
        return ("split", reason)

    def feed(self, o):
        ev = []
        vals = (o["x_e"], o["x_i"])
        if any(v is not None and not math.isfinite(v) for v in vals):
            self.stats["rejected"] += 1
            return [("reject", "non-finite value")]
        if self.boot is not None and o["boot"] != self.boot:
            ev.append(self._split(f"new boot id {o['boot']}"))
        self.boot = o["boot"]
        if self.last_seq is not None:
            if o["seq"] == self.last_seq or (o["seq"] - self.last_seq) % (1 << 32) > (1 << 31):
                self.stats["rejected"] += 1
                return ev + [("reject", f"duplicate or backwards seq {o['seq']}")]
        # unwrap the 32-bit microsecond timestamp
        t = o["t_us"]
        if self.last_t is not None:
            d = (t - self.last_t[0]) % (1 << 32)
            if d == 0 or d > (1 << 31):
                self.stats["rejected"] += 1
                return ev + [("reject", f"repeated or backwards timestamp {t}")]
            tu = self.last_t[1] + d
        else:
            tu = float(t)
        if self.t0 is None:
            self.t0 = tu
        k = int(round((tu - self.t0) / self.dt_us))
        if k <= self.last_k:
            self.stats["rejected"] += 1
            return ev + [("reject", f"frame maps to tick {k} <= last tick {self.last_k}")]
        missing = k - self.last_k - 1
        if self.last_k >= 0 and missing > self.gap_ticks:
            ev.append(self._split(f"gap of {missing} ticks > limit {self.gap_ticks}"))
            self.t0, k, missing = tu, 0, 0
        self.last_seq, self.last_t = o["seq"], (t, tu)
        # per-channel validity: hold forward up to the gap limit, otherwise pause
        cur = {}
        for ch, v, ok in (("e", o["x_e"], o["ok_e"]), ("i", o["x_i"], o["ok_i"])):
            if ok and v is not None:
                self.bad_run[ch] = 0
                cur[ch] = (v, 0)
            else:
                self.bad_run[ch] += 1 + missing
                cur[ch] = (self.hold[ch], 1) if self.hold[ch] is not None else (None, 1)
        need_pause = any(self.bad_run[c] > self.gap_ticks or cur[c][0] is None for c in "ei")
        if need_pause:
            if not self.paused:
                self.paused = True
                self.stats["pauses"] += 1
                ev.append(("pause", "channel " + ",".join(c for c in "ei" if self.bad_run[c] > self.gap_ticks
                                                           or cur[c][0] is None) + " invalid beyond gap limit"))
            self.last_k = k
            return ev
        if self.paused:
            ev.append(self._split("channels valid again"))
            ev.append(("resume", "new segment"))
            self.t0, k, missing = tu, 0, 0
            self.last_seq, self.last_t = o["seq"], (t, tu)
        if missing > 0 and self.hold["e"] is not None and self.hold["i"] is not None:
            self.stats["gaps"] += 1
            self.stats["gap_ticks"] += missing
            ev.append(("gap", missing))
            for j in range(missing):
                ev.append(("step", dict(k=self.last_k + 1 + j, x_e=self.hold["e"], x_i=self.hold["i"], held=1,
                                        held_e=1, held_i=1, t_us=None, key="held")))
        for ch in "ei":
            if cur[ch][1] == 0:
                self.hold[ch] = cur[ch][0]
        ev.append(("step", dict(k=k, x_e=cur["e"][0], x_i=cur["i"][0], held=int(cur["e"][1] or cur["i"][1]),
                                held_e=cur["e"][1], held_i=cur["i"][1], t_us=tu, key=o.get("key", ""))))
        self.last_k = k
        return ev


# ----------------------------------------------------------------------------- logging
def fmt(v):
    """Round-trip formatting (rule 8): repr for floats, str for the rest."""
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, (np.floating,)):
        return repr(float(v))
    return "" if v is None else str(v)


class RowLog:
    """CSV with '# key=value' header lines and round-trip values. Keeps running sha256 hashes of
    the model columns (state hash) and of the event bits (event hash) for replay comparison."""

    def __init__(self, path, columns, header):
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        self.path, self.columns = path, list(columns)
        self.f = open(path, "w", buffering=1 << 16)
        self.f.write(f"# created={time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n")
        for k, v in header.items():
            self.f.write(f"# {k}={v}\n")
        self.f.write(",".join(self.columns) + "\n")
        self.h_state = hashlib.sha256()
        self.h_event = hashlib.sha256()
        self.n = 0
        self._model = [c for c in self.columns if c in MODEL_COLS or c in ("seg",)]
        self._last_flush = time.time()

    def row(self, d):
        self.f.write(",".join(fmt(d.get(c)) for c in self.columns) + "\n")
        self.h_state.update(("|".join(fmt(d.get(c)) for c in self._model) + "\n").encode())
        self.h_event.update(f"{d.get('seg')}:{d.get('tick')}:{d.get('B')}\n".encode())
        self.n += 1
        if time.time() - self._last_flush > 1.0:
            self.f.flush()
            self._last_flush = time.time()

    def comment(self, text):
        self.f.write(f"# {text}\n")

    def hashes(self):
        return self.h_state.hexdigest(), self.h_event.hexdigest()

    def close(self, footer=None):
        s, e = self.hashes()
        self.f.write(f"# rows={self.n}\n# state_hash={s}\n# event_hash={e}\n")
        for k, v in (footer or {}).items():
            self.f.write(f"# {k}={v}\n")
        self.f.flush()
        try:
            os.fsync(self.f.fileno())
        except OSError:
            pass
        self.f.close()


def read_rows(path):
    """Read a RowLog/capture CSV: returns (header dict, list of row dicts as strings)."""
    header, rows, cols = {}, [], None
    with open(path) as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("#"):
                if "=" in line:
                    k, v = line[1:].strip().split("=", 1)
                    header[k] = v
                continue
            if cols is None:
                cols = line.split(",")
                continue
            rows.append(dict(zip(cols, line.split(","))))
    return header, rows
