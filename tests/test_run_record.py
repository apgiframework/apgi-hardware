#!/usr/bin/env python3
"""tools/run_record.py selects runs by their timestamp, not by digits in the app name."""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0
with tempfile.TemporaryDirectory() as d:
    logs, out = os.path.join(d, "logs"), os.path.join(d, "runs")
    os.makedirs(logs)
    names = ["a1_live_20261220_101500_raw.csv", "a1_live_20261219_090000_raw.csv", "b2_loopback_20200101_000000.csv"]
    for n in names:
        with open(os.path.join(logs, n), "w") as f:
            f.write("# board_core=arduino:zephyr@1.0.0\n# board_serial=TEST123456\nseq,x\n1,2\n")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "run_record.py"), "A1", logs,
                        "--since", "20261220_1000", "--out", out], capture_output=True, text=True)
    runs = os.listdir(out) if os.path.isdir(out) else []
    got = set(json.load(open(os.path.join(out, runs[0], "run.json")))["files_sha256"]) if runs else set()
    ok = r.returncode == 0 and got == {"a1_live_20261220_101500_raw.csv"}
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] --since 20261220_1000 keeps only the newer A1 run ({sorted(got)}) {r.stderr.strip()}")
sys.exit(1 if fails else 0)
