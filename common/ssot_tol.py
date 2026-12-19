"""ssot_tol.py - the one float64 comparison rule of the APGI SSOT (TC-18).

    |actual - ref| <= TOL_ABS + TOL_REL * |ref|,  TOL_ABS = 1e-12, TOL_REL = 1e-9

The scale is the reference value, never max(|actual|, |ref|). Every comparison of an
implementation against the pinned reference in this repository goes through this module;
tests/test_tolerance_rule.py fails if another file defines its own tolerance.
"""
from __future__ import annotations

import numpy as np

TOL_ABS = 1e-12
TOL_REL = 1e-9
RULE = f"|a - ref| <= {TOL_ABS:g} + {TOL_REL:g}*|ref| (SSOT TC-18)"


def bound(ref):
    """Allowed |a - ref| for this reference value (scalar or array)."""
    return TOL_ABS + TOL_REL * np.abs(ref)


def frac(actual, ref):
    """|a - ref| as a fraction of the allowed error; <= 1 passes."""
    return np.abs(np.asarray(actual, dtype=float) - ref) / bound(ref)


def within(actual, ref):
    """True where actual matches ref under the SSOT rule (scalar or element-wise)."""
    return np.abs(np.asarray(actual, dtype=float) - ref) <= bound(ref)


def close(actual, ref) -> bool:
    """Scalar form for host programs: plain bool."""
    return bool(abs(actual - ref) <= TOL_ABS + TOL_REL * abs(ref))
