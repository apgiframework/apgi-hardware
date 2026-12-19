"""bench_core.py - acquisition, the two model runs and state-by-state comparison.

For each experiment:
  1. send the plan, play it on the MCU (or SimLink), receive S lines;
  2. run the implementation under test (apgi_impl.ApgiCore) live on the measured
     ADC values, timing every step;
  3. afterwards run the independent reference (apgi_ref.core_step) twice:
     on the same measured values (math layer) and on the commanded DAC codes
     (analogue layer);
  4. compare implementation and reference at every sample (TC-04).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))

import apgi_impl as I  # noqa: E402
import apgi_ref as R  # noqa: E402
import bench_gen as G  # noqa: E402
import ssot_tol as T  # noqa: E402

MID, X_SCALE = 2048, 200.0          # x = (code - 2048) / 200: SD-200 noise gives x ~ unit variance
# TC-04 compares implementation and reference with the SSOT rule in common/ssot_tol.py (TC-18).
COMPARE = ("S", "theta", "r", "mu_e", "s2_e", "mu_i", "s2_i", "z_e", "z_i", "pi_e", "pi_i",
           "S_inst", "theta_eff", "B_prop")
LOGKEYS = COMPARE + ("B", "S_decided", "theta_decided")


def code_to_x(code):
    return (np.asarray(code, dtype=float) - MID) / X_SCALE


@dataclass
class Experiment:
    id: str
    name: str
    objective: str
    segs: list
    params: dict
    evaluate: object                      # f(ctx) -> list of checks
    seed: int = 1
    force: list = field(default_factory=list)    # sample indices with u = 0 (forced ignition)
    block: list = field(default_factory=list)    # sample indices with u = 1 (ignition blocked)
    dt_mode: str = "nominal"              # "nominal" (planned period) or "measured" (MCU timestamps)
    warmup: int = 1000                    # samples excluded from statistics (windows filling)
    run_models: bool = True


@dataclass
class Check:
    layer: str          # math | analog | timing | behaviour
    name: str
    ok: bool | None     # None = informational
    value: str
    criterion: str

    def __post_init__(self):
        if self.ok is not None:
            self.ok = bool(self.ok)          # numpy booleans would slip past "is True"/"is False"


class LinkError(RuntimeError):
    pass


def _wait(link, prefix, timeout=3.0):
    """Wait for a reply line; return it and any lines that arrived after it in the same read."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        lines = link.read_lines()
        for i, line in enumerate(lines):
            if line.startswith(prefix):
                return line, lines[i + 1:]
            if line.startswith("X,"):
                raise LinkError(f"MCU refused: {line}")
    raise LinkError(f"no '{prefix}' reply within {timeout} s")


def acquire(link, exp, on_sample, idle_timeout=3.0):
    """Play exp on the MCU. on_sample(k, line_fields) is called live for each S line, in order."""
    link.send(f"PLAN,{exp.seed}")
    _wait(link, "A,-1")
    for s in exp.segs:
        link.send(s.command())
        _wait(link, "A,")
    link.send("GO")
    g, pending = _wait(link, "G,")
    total = int(g.split(",")[1])
    last, end = time.time(), None
    while end is None:
        lines, pending = pending + link.read_lines(), []
        if lines:
            last = time.time()
        for line in lines:
            if line.startswith("S,"):
                f = line.split(",")
                if len(f) == 7:
                    try:
                        on_sample(int(f[1]), [int(v) for v in f[2:]])
                    except ValueError:
                        pass                     # corrupted line: counted as missing
            elif line.startswith("E,"):
                end = [int(v) for v in line.split(",")[1:5]]
                break
        if end is None and time.time() - last > idle_timeout:
            link.send("ABORT")
            raise LinkError(f"MCU went silent for {idle_timeout} s during {exp.id}")
    return total, dict(zip(("total", "sent", "dropped", "overruns"), end))


@dataclass
class Run:
    exp: Experiment
    expected: G.Expected
    n: int
    got: np.ndarray                 # bool, sample received
    t_us: np.ndarray                # unwrapped MCU time (float, NaN if missing)
    d: np.ndarray                   # echoed DAC codes (n, 2)
    a: np.ndarray                   # ADC codes (n, 2), NaN if missing
    end: dict
    u: np.ndarray
    dt: np.ndarray
    impl: dict                      # key -> array
    impl_rejected: np.ndarray
    impl_rejected_unchanged: bool
    step_us: np.ndarray             # host compute time of each impl step
    ref: dict = None
    ref_rejected: np.ndarray = None
    cmd: dict = None                # reference on commanded inputs
    tc04: dict = None
    wall_s: float = 0.0


def draws(exp, n):
    u = np.random.default_rng([exp.seed, 0xA0]).random(n)
    u[np.asarray(exp.force, dtype=int)] = 0.0
    u[np.asarray(exp.block, dtype=int)] = 1.0
    return u


def run_experiment(link, exp, log=print):
    e = G.expand(exp.seed, exp.segs)
    n = len(e.d0)
    got = np.zeros(n, bool)
    t_us = np.full(n, np.nan)
    d = np.full((n, 2), -1, np.int64)
    a = np.full((n, 2), np.nan)
    u = draws(exp, n)
    dt = np.full(n, np.nan)
    impl = {k: np.full(n, np.nan) for k in LOGKEYS}
    rejected = np.zeros(n, bool)
    step_us = np.full(n, np.nan)
    core = I.ApgiCore(exp.params)
    st = dict(next=0, prev_t=None, wrap=0, last_raw=None, unchanged=True)

    def feed_missing(k):
        snap = core.snapshot()
        try:
            core.step(float("nan"), float("nan"), u[k])
        except I.RejectedInput:
            rejected[k] = True
        st["unchanged"] &= core.snapshot() == snap

    def on_sample(k, f):
        if k < st["next"] or k >= n:
            return                                   # duplicate or out of range
        for m in range(st["next"], k):
            feed_missing(m)
        raw = f[0]
        if st["last_raw"] is not None and raw < st["last_raw"]:
            st["wrap"] += 1 << 32
        st["last_raw"] = raw
        t = raw + st["wrap"]
        got[k], t_us[k] = True, t
        d[k] = f[1:3]
        a[k] = f[3:5]
        if exp.dt_mode == "measured" and st["prev_t"] is not None:
            dt[k] = (t - st["prev_t"]) * 1e-6
        else:
            dt[k] = e.period_us[k] * 1e-6
        st["prev_t"] = t
        x_e, x_i = (f[3] - MID) / X_SCALE, (f[4] - MID) / X_SCALE
        t0 = time.perf_counter()
        lg = core.step(x_e, x_i, u[k], dt[k])
        step_us[k] = (time.perf_counter() - t0) * 1e6
        for key in LOGKEYS:
            impl[key][k] = lg[key]
        st["next"] = k + 1

    w0 = time.time()
    total, end = acquire(link, exp, on_sample)
    for m in range(st["next"], n):
        feed_missing(m)
    if total != n:
        raise LinkError(f"MCU planned {total} samples, host expected {n}")
    run = Run(exp, e, n, got, t_us, d, a, end, u, dt, impl, rejected, st["unchanged"], step_us,
              wall_s=time.time() - w0)
    if exp.run_models:
        log(f"   reference model on measured inputs ({n} steps)...")
        run.ref, run.ref_rejected = reference(exp, run, code_to_x(a[:, 0]), code_to_x(a[:, 1]))
        log("   reference model on commanded DAC codes...")
        xe_c = np.where(got, code_to_x(e.d0), np.nan)
        xi_c = np.where(got, code_to_x(e.d1), np.nan)
        run.cmd, _ = reference(exp, run, xe_c, xi_c)
        run.tc04 = compare(run.impl, run.ref, got)
    return run


def reference(exp, run, x_e, x_i):
    out = {k: np.full(run.n, np.nan) for k in LOGKEYS}
    rej = np.zeros(run.n, bool)
    s = R.core_state(exp.params)
    p = {**R.CORE_DEFAULTS, **exp.params}
    for k in range(run.n):
        if not run.got[k] or not (math.isfinite(x_e[k]) and math.isfinite(x_i[k])):
            try:
                R.core_step(s, float("nan"), float("nan"), p, float(run.u[k]))
            except R.NonFiniteInputError:
                rej[k] = True
            continue
        s, lg = R.core_step(s, float(x_e[k]), float(x_i[k]), {**p, "dt": float(run.dt[k])}, float(run.u[k]))
        for key in LOGKEYS:
            out[key][k] = lg[key] if key in lg else s[key]
    return out, rej


def compare(a, b, mask):
    res = {}
    viol_total = 0
    for key in COMPARE:
        x, y = a[key][mask], b[key][mask]
        diff = np.abs(x - y)
        scale = np.abs(y)                       # b is the reference: SSOT scales by |ref|
        f = T.frac(x, y)
        bad = f > 1.0
        rel = diff / np.maximum(scale, 1e-300)
        i = int(np.argmax(diff)) if len(diff) else 0
        res[key] = dict(max_abs=float(diff.max()) if len(diff) else 0.0,
                        max_frac=float(np.max(f)) if len(diff) else 0.0,
                        max_rel=float(np.nanmax(np.where(scale > 1e-12, rel, 0))) if len(diff) else 0.0,
                        violations=int(bad.sum()), at=int(np.flatnonzero(mask)[i]) if len(diff) else -1)
        viol_total += int(bad.sum())
    bmis = int((a["B"][mask] != b["B"][mask]).sum())
    res["B_mismatch"] = bmis
    res["violations"] = viol_total
    res["ok"] = viol_total == 0 and bmis == 0
    return res
