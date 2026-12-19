"""Quick host-only check (no board, no serial): apgi_impl.ApgiCore against apgi_ref.core_step.

Drives both with Gaussian noise, pulses, an exactly constant stretch, forced ignitions,
variable dt and NaN inputs. Run: python3 tests/test_impl_vs_ref.py
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import apgi_impl as I  # noqa: E402
import apgi_ref as R  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "common"))
import ssot_tol as T  # noqa: E402

KEYS = ("S", "theta", "r", "mu_e", "s2_e", "mu_i", "s2_i", "z_e", "z_i", "S_inst", "theta_eff", "B_prop", "pi_e", "pi_i")


def main(n=20000, seed=3):
    p = {**R.CORE_DEFAULTS, **R.OP_V12, "delta_reset": 0.2, "tau_theta": 10.0, "delta_ref": 0.2}
    rng = random.Random(seed)
    s, c = R.core_state(p), I.ApgiCore(p)
    worst, ign, rej = 0.0, 0, 0
    for k in range(n):
        x_e, x_i = rng.gauss(0, 1) + (3 if k % 100 < 10 else 0), rng.gauss(0, 1)
        if 8000 < k < 12000:
            x_e = 0.25                                   # exactly constant: degenerate window
        if k % 997 == 0:
            x_e = float("nan")                           # missing sample
        u = 0.0 if k % 300 == 0 else rng.random()
        dt = 0.01 if k < 15000 else rng.choice([0.005, 0.01, 0.02])
        if not math.isfinite(x_e):
            snap = c.snapshot()
            try:
                c.step(x_e, x_i, u, dt)
            except I.RejectedInput:
                rej += 1
            assert c.snapshot() == snap
            try:
                R.core_step(s, x_e, x_i, {**p, "dt": dt}, u)
                raise AssertionError("reference accepted NaN")
            except R.NonFiniteInputError:
                pass
            continue
        s, lr = R.core_step(s, x_e, x_i, {**p, "dt": dt}, u)
        li = c.step(x_e, x_i, u, dt)
        assert lr["B"] == li["B"], f"ignition mismatch at {k}"
        ign += li["B"]
        for key in KEYS:
            a, b = (lr[key] if key in lr else s[key]), li[key]
            worst = max(worst, float(T.frac(b, a)))   # a = reference
    assert worst <= 1.0, worst
    print(f"apgi_impl == apgi_ref over {n} steps: worst {100 * worst:.2g}% of tolerance, {ign} ignitions, {rej} NaN rejected")


if __name__ == "__main__":
    main()
