"""a1_mutations.py - mutation suite (master plan rule 13). Each mutant is a copy of the pinned
apgi_ref.py with one SSOT-prohibited change, loaded as a separate module; the A1 checks
(acceptance tests + the independent evaluator apgi_impl) must fail on every one.
The pinned file on disk is never modified.

    python3 a1_tests.py --mutations
"""
from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import types
from contextlib import redirect_stdout

import apgi_adapter as AD
import manifest as MF

MUTANTS = {
    "reversed causal order (current input in the event decision)": (
        'b_prop = ignition_prob(p["gamma_sig"], s["S"], th_eff)',
        'b_prop = ignition_prob(p["gamma_sig"], leak_step(s["S"], s_inst, leak_gain(p["dt"], p["tau_S"])), th_eff)'),
    "retention omitted": ('s["S"] = reset(s["S"], B, p["rho_retain"])', 's["S"] = s["S"]'),
    "retention applied twice": ('s["S"] = reset(s["S"], B, p["rho_retain"])',
                                's["S"] = reset(reset(s["S"], B, p["rho_retain"]), B, p["rho_retain"])'),
    "per-step Bernoulli instead of the hazard sampler": (
        'B = int(u < hazard_prob(p["r_max"], b_prop, p["dt"]))', 'B = int(u < b_prop)'),
    "shared normalisation estimator": (
        '(me, se), (mi, si) = _ref_stats(s["ref_e"]), _ref_stats(s["ref_i"])',
        '(me, se), (mi, si) = (s["mu_e"], math.sqrt(s["s2_e"])), (s["mu_i"], math.sqrt(s["s2_i"]))'),
    "current error inside its own reference window": (
        '(me, se), (mi, si) = _ref_stats(s["ref_e"]), _ref_stats(s["ref_i"])',
        '(me, se), (mi, si) = _ref_stats(s["ref_e"] + [eps_e]), _ref_stats(s["ref_i"] + [eps_i])'),
    "uncentred drive": ('    return abs(z) - m\n', '    return abs(z)\n'),
    "allostatic feedback disabled": ('p["eta_theta"], C, V, p["delta_reset"]', '0.0, C, V, p["delta_reset"]'),
}


def _mutant_module(src, name):
    mod = types.ModuleType(f"apgi_ref_mutant_{abs(hash(name))}")
    mod.__file__ = AD.R.__file__
    exec(compile(src, mod.__name__, "exec"), mod.__dict__)
    return mod


def run(check):
    import a1_tests as T
    print("\nMutation suite (each mutant must be caught)")
    src = open(AD.R.__file__).read()
    caught_all = True
    for name, (a, b) in MUTANTS.items():
        if src.count(a) != 1:
            check(f"mutant '{name}': patch site found once", False, "reference text changed")
            caught_all = False
            continue
        R = _mutant_module(src.replace(a, b), name)
        saved = list(T.RESULTS)
        buf = io.StringIO()
        with redirect_stdout(buf):
            for fn in (lambda: T.test_step_bound(R), lambda: T.test_fixed_margin(R, null_seconds=20),
                       lambda: T.test_retention(R), lambda: T.test_symmetry(R),
                       lambda: T.long_run_vs_independent(R, 20)):
                try:
                    fn()
                except Exception as e:  # noqa: BLE001 - recorded, but never counted as a catch
                    print(f"crash (not counted): {e}")
        new = T.RESULTS[len(saved):]
        T.RESULTS[:] = saved
        fails = [r[0] for r in new if r[1] is False]
        caught_all &= bool(fails)
        check(f"CAUGHT {name}" if fails else f"MISSED {name}", bool(fails),
              f"{len(fails)} failing checks, e.g. {fails[0][:70]}" if fails else "")
    # corrupted configuration file
    tmp = tempfile.mkdtemp()
    try:
        path = os.path.join(tmp, "OP-V12.json")
        shutil.copy(os.path.join(MF.MANIFEST_DIR, "OP-V12.json"), path)
        m = json.load(open(path))
        m["params"]["r_max"] = 12.0                       # edited without re-hashing
        json.dump(m, open(path, "w"))
        try:
            MF.load(path)
            ok = False
        except MF.ManifestError:
            ok = True
        check("CAUGHT corrupted configuration file" if ok else "MISSED corrupted configuration file", ok)
    finally:
        shutil.rmtree(tmp)
    return caught_all
