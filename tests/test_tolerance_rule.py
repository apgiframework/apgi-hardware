#!/usr/bin/env python3
"""Every implementation-vs-reference comparison must use common/ssot_tol.py (SSOT TC-18).

Fails if any other Python file defines its own ATOL/RTOL/TOL_* constants or writes the
old A0 rule (1e-9 + 1e-9*...), and checks the rule itself on known values.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "common"))
import ssot_tol as T  # noqa: E402

PATTERNS = [
    re.compile(r"^\s*(ATOL|RTOL|TOL_ABS|TOL_REL)\b[^=\n]*=", re.M),   # own tolerance constants
    re.compile(r"1e-9\s*\+\s*1e-9"),                                  # the old A0 rule
    re.compile(r"1e-12\s*\+\s*1e-9"),                                 # SSOT rule written by hand
]
ALLOWED = {os.path.join("common", "ssot_tol.py"), os.path.join("tests", "test_tolerance_rule.py"),
           os.path.join("common", "apgi_ref.py"), os.path.join("A0_verification_bench", "apgi_ref.py")}

bad = []
for dirpath, dirnames, files in os.walk(ROOT):
    dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", ".venv", "venv"}]
    for f in files:
        if not f.endswith(".py"):
            continue
        rel = os.path.relpath(os.path.join(dirpath, f), ROOT)
        if rel in ALLOWED:
            continue
        text = open(os.path.join(dirpath, f), encoding="utf-8").read()
        for pat in PATTERNS:
            for m in pat.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                bad.append(f"{rel}:{line}: {m.group(0).strip()}")

assert T.TOL_ABS == 1e-12 and T.TOL_REL == 1e-9
assert T.close(1.0 + 0.9e-9, 1.0) and not T.close(1.0 + 1.1e-9, 1.0)
assert T.close(0.9e-12, 0.0) and not T.close(1.1e-12, 0.0)     # absolute floor is 1e-12, not 1e-9
assert not T.close(1.0, 1.0 + 2e-9)
if bad:
    print("FAIL: tolerance defined outside common/ssot_tol.py:\n  " + "\n  ".join(bad))
    sys.exit(1)
print("PASS: one SSOT tolerance rule (TC-18), used everywhere")
