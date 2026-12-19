#!/usr/bin/env python3
"""Package consistency checks (no board needed):  python3 tests/test_common.py

* the pinned reference: common/apgi_ref.py and A0's copy are byte-identical and match the pin;
* shared firmware headers are identical in every sketch folder;
* every manifest and input map loads or is refused for its declared reason;
* no app that reports APGI results imports the stand-in.
"""
import filecmp
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "common"))
import manifest as MF  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")


check("A0 apgi_ref.py is byte-identical to common/apgi_ref.py",
      filecmp.cmp(os.path.join(ROOT, "common", "apgi_ref.py"),
                  os.path.join(ROOT, "A0_verification_bench", "apgi_ref.py"), shallow=False))
check("common/apgi_ref.py matches the pinned sha256", MF.sha256_file(os.path.join(ROOT, "common", "apgi_ref.py"))
      == MF.REF_SHA256)
for header in ("apgi_time.h", "apgi_hub.h"):
    copies = sorted(glob.glob(os.path.join(ROOT, "*", "*", header)))
    same = all(filecmp.cmp(copies[0], c, shallow=False) for c in copies[1:])
    check(f"{header}: {len(copies)} copies identical", same and copies)
for name in ("CFG-CORE", "OP-V12"):
    m = MF.load(name)
    check(f"{name} loads ({m.status})", m.status == "defined-by-ssot")
try:
    MF.load("ENG-1-UNIT")
    check("ENG-1-UNIT refused without --allow-pending", False)
except MF.ManifestError:
    check("ENG-1-UNIT refused without --allow-pending", True)
for name in ("CFG-CORE-R", "ENG-1-CLOSED", "ENG-1-ABLATIONS", "ENG-1-STRESS"):
    try:
        MF.load(name, allow_pending=True)
        check(f"{name} refused (undefined)", False)
    except MF.ManifestError:
        check(f"{name} refused (undefined)", True)
for name in ("INPUT-S1", "INPUT-HY1"):
    check(f"{name} loads", MF.load_inputs(name).id == name)
users = [p for p in glob.glob(os.path.join(ROOT, "*", "*.py"))
         if "demo_standin" in open(p).read() and "C5_" not in p and "common" not in p and "tests" not in p]
check("no APGI app imports demo_standin (C5 excepted until rebuilt)", not users)
print("all consistent" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
