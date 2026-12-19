#!/usr/bin/env python3
"""B2's logic-analyser comparison on a synthetic capture with known errors (no board)."""
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "B2_response_box"))
import b2_la_compare as C  # noqa: E402

rng = random.Random(1)
fs = 10000.0                                   # 100 us resolution keeps the test fast
events = [(0.5 + k * 1.0, rng.choice([0.05, 0.25, 0.75])) for k in range(20)]
box_err = [rng.choice([-1, 1]) * 30 for _ in events]          # the box is off by +-30 us
box = [int(round(rt * 1e6)) + e for (_, rt), e in zip(events, box_err)]
lines = ["; synthetic sigrok export", "Time [s],D6,D4"]
for i in range(int(21 * fs)):
    t = i / fs
    s = any(on <= t < on + 0.1 for on, _ in events)
    r = 0 if any(on + rt <= t < on + rt + 0.2 for on, rt in events) else 1
    lines.append(f"{t:.6f},{int(s)},{r}")
with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
    f.write("\n".join(lines) + "\n")
t, s, r = C.read_capture(f.name, "D6", "D4", None)
la = [x * 1e6 for x in C.pair(C.edges(t, s, "rising"), C.edges(t, r, "falling"))]
os.unlink(f.name)
fails = 0
ok, msg = C.compare(box, la, 200)
fails += not ok
print(("[PASS] " if ok else "[FAIL] ") + "30 us box error found within a 200 us target: " + msg)
ok2, _ = C.compare(box, la, 10)
fails += ok2
print(("[PASS] " if not ok2 else "[FAIL] ") + "the same capture fails a 10 us target")
ok3, _ = C.compare(box + [100000], la, 200)
fails += ok3
print(("[PASS] " if not ok3 else "[FAIL] ") + "a trial the analyser did not see fails the comparison")
sys.exit(1 if fails else 0)
