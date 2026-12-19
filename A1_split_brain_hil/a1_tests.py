#!/usr/bin/env python3
"""A1 acceptance tests for the adapter (master plan A1, "five numerical acceptance tests"),
plus the independent checks of rule 13. Run on the Mac before any live run:

    python3 a1_tests.py                         all tests (about 1 minute)
    python3 a1_tests.py --golden PATH.json      also run the SSOT golden vectors
    python3 a1_tests.py --mutations             also run the mutation suite (about 2 minutes)

Float64 comparisons use the SSOT rule |x - ref| <= 1e-12 + 1e-9*|ref|; event bits must
match exactly with supplied draws.
"""
from __future__ import annotations

import json
import math
import os
import platform
import sys
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
sys.path.insert(0, os.path.join(HERE, "..", "A0_verification_bench"))
import apgi_adapter as AD  # noqa: E402
import manifest as MF      # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    return ok


def cl(a, ref):
    return AD.close(a, ref)


# ----------------------------------------------------------------------------- test 1
def test_step_bound(R):
    print("1. Step bound and equality")
    p = MF.load("OP-V12").params
    check("EQ-STEP-1 holds for dt 10 ms, tau_S 300 ms, tau_theta 20 s", R.step_rule(0.01, 0.3, 20.0))
    prop = R.ignition_prob(p["gamma_sig"], 0.4, 0.4)
    check("propensity at S = theta_eff is 0.5", prop == 0.5, repr(prop))
    hp = R.hazard_prob(10.0, prop, 0.01)
    check("10 ms event probability at r_max 10 is 1 - e^-0.05 = 0.0487706", cl(hp, -math.expm1(-0.05))
          and abs(hp - 0.0487706) < 5e-8, repr(hp))
    check("strict hard access is false at equality", R.ignites(0.4, 0.4) is False)


# ----------------------------------------------------------------------------- test 2
def test_fixed_margin(R, null_seconds=600):
    print("2. Fixed-margin null (OP-V12)")
    p = MF.load("OP-V12").params
    prop = R.ignition_prob(p["gamma_sig"], 0.0, p["theta0"])
    check("propensity at S=0, theta_eff=0.62 is 0.009471", abs(prop - 0.009471) < 5e-7, repr(prop))
    check("hazard 0.094710 /s", abs(p["r_max"] * prop - 0.094710) < 5e-7, repr(p["r_max"] * prop))
    probs = []
    for dt in (0.01, 0.005, 0.001):
        n = int(round(0.5 / dt))
        surv = 1.0
        for _ in range(n):
            surv *= 1.0 - R.hazard_prob(p["r_max"], prop, dt)
        probs.append(1.0 - surv)
    ok = all(abs(x - 0.046251) < 5e-7 for x in probs) and all(cl(x, probs[0]) for x in probs)
    check("P(>=1 event in 500 ms) = 0.046251 at dt 10, 5 and 1 ms", ok, ", ".join(f"{x:.9f}" for x in probs))
    # the measured null rate is a separate quantity: Gaussian input, evolving state
    rng = np.random.default_rng(7)
    n = int(null_seconds / p["dt"])
    draws = AD.TickDraws(99)
    ad = AD.Adapter(p)
    xe, xi = rng.standard_normal(n), rng.standard_normal(n)
    ev = sum(ad.step(xe[k], xi[k], draws(k))["B"] for k in range(n))
    print(f"     informational: measured null rate with Gaussian input = {ev / null_seconds:.4f} /s "
          f"over {null_seconds} s (not the fixed-margin figure)")


# ----------------------------------------------------------------------------- test 3
def test_retention(R):
    print("3. Retention and reset")
    p = dict(MF.load("OP-V12").params, delta_reset=0.2)     # delta_reset 0.2: test value, not adopted
    s = R.core_state(p)
    s["S"] = 1.0
    x0 = R.M0 * (1.0 + p["eps_stab"])                      # |z| = m0 on both channels: zero drive
    s1, log = R.core_step(s, x0, x0, p, 0.0)               # u = 0 forces the event
    expect = 0.3 * math.exp(-0.01 / 0.3)
    check("forced event: B = 1", log["B"] == 1)
    check("zero drive (|S_inst| < 1e-12)", abs(log["S_inst"]) < 1e-12, repr(log["S_inst"]))
    check("next S = 0.3*e^(-0.01/0.3) = 0.290165", cl(s1["S"], expect) and abs(expect - 0.290165) < 5e-7,
          repr(s1["S"]))
    s2, log2 = R.core_step(s, x0, x0, p, 1.0)              # u = 1 blocks it
    diff = s1["theta"] - s2["theta"]
    want = p["delta_reset"] * math.exp(-p["dt"] / p["tau_theta"])
    check("threshold difference = delta_reset * e^(-dt/tau_theta)", cl(diff, want), f"{diff!r} vs {want!r}")
    check("without the event S keeps decaying (no retention)", cl(s2["S"], math.exp(-0.01 / 0.3)), repr(s2["S"]))


# ----------------------------------------------------------------------------- test 4
def test_symmetry(R):
    print("4. Sign symmetry and timing")
    p = MF.load("OP-V12").params
    s = R.core_state(p)
    _, lp = R.core_step(s, 0.7, -0.3, p, 1.0)
    _, ln = R.core_step(s, -0.7, 0.3, p, 1.0)
    check("equal positive and negative errors give equal drive", lp["S_inst"] == ln["S_inst"],
          f"{lp['S_inst']!r} vs {ln['S_inst']!r}")
    s = dict(R.core_state(p), S=0.5)
    a1, la = R.core_step(s, 0.1, 0.0, p, 1.0)
    a2, lb = R.core_step(s, 2.5, 0.0, p, 1.0)
    check("changing only the current input leaves the same-step propensity unchanged",
          la["B_prop"] == lb["B_prop"], repr(la["B_prop"]))
    check("... but changes the next accumulated S", a1["S"] != a2["S"])
    ad = AD.Adapter(p, ref=R)
    ad.step(0.2, 0.1, 0.5)
    h0 = ad.state_hash()
    rejected = 0
    for bad in (float("nan"), float("inf"), -float("inf")):
        try:
            ad.step(bad, 0.0, 0.5)
        except R.NonFiniteInputError:
            rejected += 1
    check("NaN and Inf rejected before any state change", rejected == 3 and ad.state_hash() == h0)
    g = AD.ModelGrid(0.01, 0.25)
    ev = g.feed(dict(boot="a", seq=0, t_us=0, x_e=float("nan"), x_i=0.0, ok_e=True, ok_i=True))
    check("the grid rejects a non-finite frame", ev[0][0] == "reject")


# ----------------------------------------------------------------------------- grid (TC-13 frame rules)
def test_grid():
    print("   Fixed grid: duplicates, backwards frames, gaps")
    g = AD.ModelGrid(0.01, 0.25)
    mk = lambda seq, t, boot="b": dict(boot=boot, seq=seq, t_us=t, x_e=0.1, x_i=0.2, ok_e=True, ok_i=True)
    e0 = g.feed(mk(0, 1000))
    e1 = g.feed(mk(1, 11000))
    e_dup = g.feed(mk(1, 11000))
    e_back = g.feed(mk(2, 5000))
    e_gap = g.feed(mk(3, 61000))                 # 4 missing ticks: held forward
    steps = [x for x in e_gap if x[0] == "step"]
    check("duplicate seq rejected", e_dup[0][0] == "reject")
    check("backwards timestamp rejected", e_back[-1][0] == "reject")
    check("a 40 ms gap is held forward (4 held ticks + 1 fresh)", len(steps) == 5
          and all(s[1]["held"] for s in steps[:4]) and not steps[4][1]["held"])
    e_long = g.feed(mk(4, 61000 + 1_500_000))    # 1.5 s gap > 0.25 s limit
    check("a 1.5 s gap splits the segment instead of advancing 1,000 ms", e_long[0][0] == "split")
    e_boot = g.feed(mk(0, 9, boot="c"))
    check("a new boot ID starts a new segment", e_boot[0][0] == "split")
    # timestamp wrap: 2^32 - 5000 -> 5000 is +10 ms
    g2 = AD.ModelGrid(0.01, 0.25)
    g2.feed(mk(0, (1 << 32) - 5000))
    w = g2.feed(mk(1, 5000))
    check("32-bit microsecond wrap handled", w[-1][0] == "step" and w[-1][1]["k"] == 1)


# ----------------------------------------------------------------------------- draws by tick
def test_draws():
    print("   Draws indexed by tick")
    d = AD.TickDraws(5)
    a = [d(k) for k in range(10)]
    b = [d(k) for k in (3, 1, 7)]
    check("u(tick) does not depend on batching or order", b == [a[3], a[1], a[7]])
    p = MF.load("OP-V12").params
    one, two = AD.Adapter(p), AD.Adapter(p)
    rng = np.random.default_rng(3)
    xs = rng.standard_normal((400, 2))
    r1 = [one.step(x[0], x[1], d(k)) for k, x in enumerate(xs)]
    r2 = []
    for chunk in np.array_split(np.arange(400), 37):
        r2 += [two.step(xs[k][0], xs[k][1], d(int(k))) for k in chunk]
    check("one call per tick vs uneven batches: identical final state", one.state_hash() == two.state_hash())


# ----------------------------------------------------------------------------- test 5 (+ rule 13)
def long_run_vs_independent(R, seconds=30, label="OP-V12, learning and feedback on"):
    """Adapter (apgi_ref) against apgi_impl (written without importing apgi_ref)."""
    import apgi_impl as I
    p = dict(MF.load("OP-V12").params, eta_pred_e=0.02, eta_pred_i=0.01, eta_theta=0.0005,
             c1=0.3, c2=0.1, v1=0.05, v2=0.05, delta_reset=0.1)    # test values, not adopted
    n = int(seconds / p["dt"])
    rng = np.random.default_rng(11)
    xe = np.cumsum(rng.standard_normal(n)) * 0.05 + rng.standard_normal(n)
    xi = 0.5 * rng.standard_normal(n) + np.sin(np.arange(n) * 0.01)
    d = AD.TickDraws(21)
    ad = AD.Adapter(p, ref=R)
    imp = I.ApgiCore(p)
    worst, worst_k, ev_bad, n_ev = 0.0, "", 0, 0
    keys = (("S_post", "S"), ("theta_post", "theta"), ("r_post", "r"), ("z_e", "z_e"), ("z_i", "z_i"),
            ("pi_e", "pi_e"), ("pi_i", "pi_i"), ("S_inst", "S_inst"), ("theta_eff", "theta_eff"),
            ("B_prop", "B_prop"))
    fails = 0
    for k in range(n):
        u = d(k)
        row = ad.step(float(xe[k]), float(xi[k]), u)
        out = imp.step(float(xe[k]), float(xi[k]), u)
        ev_bad += row["B"] != out["B"]
        n_ev += row["B"]
        for a, b in keys:
            ref, act = row[a], out[b]
            err = abs(act - ref) / (1e-12 + 1e-9 * abs(ref))
            if err > worst:
                worst, worst_k = err, a
            fails += err > 1.0
    check(f"{seconds} s run, {label}: event bits identical ({n_ev} events)", ev_bad == 0, f"{ev_bad} differ")
    check(f"{seconds} s run: every compared variable within the SSOT rule", fails == 0,
          f"worst {worst:.3g} x tolerance on {worst_k}")
    return fails == 0 and ev_bad == 0


def test_full_suite(R, golden):
    print("5. Full reference suite")
    print(f"     Python {platform.python_version()} (SSOT environments are 3.11 and 3.12; "
          "run there too before release)")
    if golden:
        run_golden(R, golden)
    else:
        print("     [NOT RUN] SSOT golden vectors: pass --golden verification/python/golden_vectors.json "
              "(57 vectors, 14 families; the file is not in this package)")
        RESULTS.append(("golden vectors", None, "not run: file not supplied"))
    long_run_vs_independent(R, 30)
    p = MF.load("CFG-CORE").params
    import apgi_impl as I
    ad, imp = AD.Adapter(p, ref=R), I.ApgiCore(p)
    rng = np.random.default_rng(5)
    d = AD.TickDraws(8)
    ok = True
    for k in range(1500):
        x = rng.standard_normal(2)
        r, o = ad.step(x[0], x[1], d(k)), imp.step(x[0], x[1], d(k))
        ok &= r["B"] == o["B"] and cl(o["S"], r["S_post"]) and cl(o["theta"], r["theta_post"])
    check("15 s run under CFG-CORE matches the independent evaluator", ok)


def run_golden(R, path):
    """Generic runner: expects a list (or {'vectors': [...]}) of entries with family, input, expected,
    tolerance. Families map to apgi_ref functions of the same name."""
    with open(path) as f:
        data = json.load(f)
    vecs = data["vectors"] if isinstance(data, dict) and "vectors" in data else data
    fam_fn = {"ignition_prob": R.ignition_prob, "cusp_V": R.cusp_V, "cusp_equilibria": R.cusp_equilibria,
              "landauer": R.landauer, "euler_step": R.euler_step, "decay_step": R.decay_step,
              "hazard_prob": R.hazard_prob, "leak_step": R.leak_step, "ne_clamp": R.ne_clamp,
              "threshold_step": R.threshold_step, "psi": R.psi, "prec_eff": R.prec_eff,
              "ema_update": R.ema_update}
    n_ok = n_run = n_skip = 0
    for v in vecs:
        fam = v.get("family")
        fn = fam_fn.get(fam)
        inp = v.get("input")
        if fn is None or inp is None:
            n_skip += 1
            continue
        got = fn(**inp) if isinstance(inp, dict) else fn(*inp)
        exp = v.get("expected")
        flat_g = list(got) if isinstance(got, (list, tuple)) else [got]
        flat_e = list(exp) if isinstance(exp, (list, tuple)) else [exp]
        n_run += 1
        n_ok += len(flat_g) == len(flat_e) and all(cl(float(g), float(e)) for g, e in zip(flat_g, flat_e))
    check(f"golden vectors: {n_ok}/{n_run} pass", n_run > 0 and n_ok == n_run,
          f"{n_skip} entries not applicable to this runner (e.g. trajectory family) - report separately")


# ----------------------------------------------------------------------------- ENG-1-UNIT
def test_eng1_unit(R):
    print("   ENG-1-UNIT threshold-response unit test (manifest PENDING approval)")
    p = MF.load("ENG-1-UNIT", allow_pending=True).params
    want = {-1: (0.398856, 0.538646, 0.608990), 0: (0.62, 0.62, 0.62), 1: (0.841144, 0.701354, 0.631010)}
    ok_all = True
    for cv, (w5, w20, w60) in want.items():
        th = p["theta0"]
        for _ in range(500):                              # events suppressed, C - V imposed
            th = R.threshold_step(th, p["theta0"], p["eta_theta"], float(cv), 0.0, 0.0, 0, p["dt"], p["tau_theta"])
        t5 = th
        traj = []
        for k in range(6000):
            th = R.threshold_step(th, p["theta0"], p["eta_theta"], 0.0, 0.0, 0.0, 0, p["dt"], p["tau_theta"])
            traj.append(th)
        t20, t60 = traj[1999], traj[5999]
        ok = all(abs(a - b) < 5e-7 for a, b in ((t5, w5), (t20, w20), (t60, w60)))
        if cv:
            ratio = (traj[3999] - p["theta0"]) / (traj[1999] - p["theta0"])
            ok &= cl(ratio, math.exp(-1.0))
        ok_all &= ok
        check(f"C-V={cv:+d}: theta 5 s {t5:.6f}, +20 s {t20:.6f}, +60 s {t60:.6f}", ok)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden")
    ap.add_argument("--mutations", action="store_true")
    a = ap.parse_args(argv)
    R = AD.R
    print(f"reference {MF.check_reference()[:16]} (pinned)\n")
    test_step_bound(R)
    test_fixed_margin(R)
    test_retention(R)
    test_symmetry(R)
    test_grid()
    test_draws()
    test_full_suite(R, a.golden)
    test_eng1_unit(R)
    if a.mutations:
        import a1_mutations
        a1_mutations.run(check)
    failed = [r for r in RESULTS if r[1] is False]
    print(f"\n{sum(1 for r in RESULTS if r[1])} passed, {len(failed)} failed, "
          f"{sum(1 for r in RESULTS if r[1] is None)} not run")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
