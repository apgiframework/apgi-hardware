#!/usr/bin/env python3
"""golden.py - run the SSOT golden vectors (apgi-lean) against apgi_ref and, optionally, an
implementation under test. Comparisons use the SSOT TC-18 rule in ssot_tol.py.

    python3 common/golden.py [PATH]            # default: golden/golden_vectors.json
    python3 common/golden.py --impl            # also step A0's apgi_impl through the trajectories

The file must match common/golden_pin.json (sha256), so a run always names the vectors it used.
Fetch it with tools/fetch_golden.sh.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ssot_tol as T  # noqa: E402

PIN = json.load(open(os.path.join(HERE, "golden_pin.json"), encoding="utf-8"))
DEFAULT_PATH = os.path.join(ROOT, "golden", "golden_vectors.json")


def load(path=DEFAULT_PATH):
    raw = open(path, "rb").read()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != PIN["sha256"]:
        raise ValueError(f"{path}: sha256 {digest} is not the pinned {PIN['sha256']} "
                         f"({PIN['repo']}@{PIN['commit'][:12]})")
    return json.loads(raw)


def _families(R):
    c = T.close
    f = float
    return {
        "ignition_prob": lambda v: [c(R.ignition_prob(v["k"], v["S"], v["theta"]), f(v["expected"]))],
        "cusp_V": lambda v: [c(R.cusp_V(v["a"], v["theta"], v["x"]), f(v["expected"]))],
        "cusp_equilibria": lambda v: (lambda got: [len(got) == len(v["expected"])]
                                      + [c(g, f(w)) for g, w in zip(got, v["expected"])])(
                                          R.cusp_equilibria(v["a"], v["theta"])),
        # landauer values are ~1e-21 J: relative rule only, as in apgi-lean
        "landauer": lambda v: [abs(R.landauer(v["T"]) - f(v["expected"])) <= T.TOL_REL * abs(f(v["expected"]))],
        "euler_step": lambda v: [c(R.euler_step(v["x"], v["u"], v["dt"], v["tau"]), f(v["expected"]))],
        "decay_step": lambda v: [c(R.decay_step(v["theta"], v["theta0"], v["dt"], v["tau"]), f(v["expected"]))],
        "hazard_prob": lambda v: [c(R.hazard_prob(v["r_max"], v["B"], v["dt"]), f(v["expected"]))],
        "leak_step": lambda v: [c(R.leak_step(v["S"], v["S_inst"], R.leak_gain(v["dt"], v["tau"])), f(v["expected"]))],
        "ne_clamp": lambda v: [c(R.ne_clamp(v["gamma_ne"], v["g_ne"]), f(v["expected"])),
                               c(R.ne_factor(v["gamma_ne"], v["g_ne"]), f(v["factor"]))],
        "threshold_step": lambda v: [c(R.threshold_step(v["theta"], v["theta0"], v["eta"], v["C"], v["V"],
                                                        v["delta"], v["B"], v["dt"], v["tau"]), f(v["expected"]))],
        "psi": lambda v: [c(R.psi(v["a_plus"], v["a_minus"], v["g_plus"], v["g_minus"], v["z"]), f(v["expected"]))],
        "prec_eff": lambda v: (lambda raw: [c(raw, f(v["expected"])),
                                            c(R.prec_clamp(0.1, 10.0, raw), f(v["clamped"]))])(
                                                R.prec_eff(v["g_ne"], v["pi_base"], v["beta_sm"], v["m_hat"])),
        "ema_update": lambda v: (lambda a: [c(a, f(v["alpha"]))] + (lambda ms: [c(ms[0], f(v["mu_next"])),
                                                                              c(ms[1], f(v["sigma2_next"]))])(
            R.ema_update(v["mu"], v["sigma2"], v["eps"], a)))(R.ema_alpha(v["dt"], v["T_window"])),
    }


def _trajectory(v, stepper):
    """stepper(x_e, x_i, u) -> dict with B, B_prop, S, theta, r. Returns list of failure strings."""
    rows = v["steps"]
    if hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() != v["sha256"]:
        return ["trajectory rows do not match their sha256"]
    bad = []
    for k, row in enumerate(rows):
        out = stepper(v["x_e"][k], v["x_i"][k], v["u"][k])
        if out["B"] != row["B"]:
            bad.append(f"step {k}: B {out['B']} != {row['B']}")
        for key in ("B_prop", "S", "theta", "r"):
            if not T.close(out[key], float(row[key])):
                bad.append(f"step {k}: {key} {out[key]!r} vs {row[key]}")
    return bad


def run(R, data, impl_cls=None):
    """Returns (results, ok): results is a list of (name, passed, detail)."""
    fams = _families(R)
    results = []
    for fam, fn in fams.items():
        vecs = data.get(fam, [])
        fails = [i for i, v in enumerate(vecs) if not all(fn(v))]
        results.append((f"apgi_ref {fam}", bool(vecs) and not fails,
                        f"{len(vecs) - len(fails)}/{len(vecs)}" + (f", failing #{fails}" if fails else "")))
    unknown = sorted(set(data) - set(fams) - {"_meta", "trajectory"})
    if unknown:
        results.append(("families known to this runner", False, f"unhandled: {unknown}"))
    for v in data.get("trajectory", []):
        p = dict(v["params"])
        state = {"s": R.core_state(p)}

        def ref_step(xe, xi, u, state=state, p=p):
            state["s"], log = R.core_step(state["s"], xe, xi, p, u=u)
            return {"B": log["B"], "B_prop": log["B_prop"], "S": state["s"]["S"],
                    "theta": state["s"]["theta"], "r": state["s"]["r"]}

        bad = _trajectory(v, ref_step)
        results.append((f"apgi_ref trajectory {v['config']} ({len(v['steps'])} steps)", not bad,
                        "all steps within TC-18" if not bad else f"{len(bad)} mismatches, e.g. {bad[0]}"))
        if impl_cls is not None:
            core = impl_cls(p)

            def impl_step(xe, xi, u, core=core):
                lg = core.step(xe, xi, u)
                return {"B": lg["B"], "B_prop": lg["B_prop"], "S": core.S, "theta": core.theta, "r": core.r}

            bad = _trajectory(v, impl_step)
            results.append((f"implementation trajectory {v['config']}", not bad,
                            "all steps within TC-18" if not bad else f"{len(bad)} mismatches, e.g. {bad[0]}"))
    return results, all(ok for _, ok, _ in results)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?", default=DEFAULT_PATH)
    ap.add_argument("--impl", action="store_true", help="also run A0's apgi_impl.ApgiCore through the trajectories")
    a = ap.parse_args()
    if not os.path.exists(a.path):
        sys.exit(f"{a.path} not found: run sh tools/fetch_golden.sh first")
    import apgi_ref as R
    impl_cls = None
    if a.impl:
        sys.path.insert(0, os.path.join(ROOT, "A0_verification_bench"))
        import apgi_impl
        impl_cls = apgi_impl.ApgiCore
    results, ok = run(R, load(a.path), impl_cls)
    for name, passed, detail in results:
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")
    print(f"golden vectors {PIN['repo']}@{PIN['commit'][:12]}: {'all pass' if ok else 'FAILURES'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
