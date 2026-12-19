#!/usr/bin/env python3
"""run_record.py - archive one board run so it can be cited and re-checked later.

    python3 tools/run_record.py A0 A0_verification_bench/reports/20261220_101500
    python3 tools/run_record.py A1 A1_split_brain_hil/logs --since 20261220_1000
    python3 tools/run_record.py B2 B2_response_box/logs --note "key 0, loopback, D5 1k to D4"

Copies the run's files (raw logs, rows, report, PNGs) into runs/<date>_<app>_<board>/ and
writes run.json beside them: the repository commit (and whether the tree was dirty), the
board's identity and core version read from the log headers, the link state, the sha256 of
every file, and which items of docs/board-checklists.md the run is meant to satisfy.
Refuses a folder with no board logs, and warns when a header says the core version is
unknown or the run came from the simulator. Commit runs/<...>/ to publish the run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECKLIST = {"A0": "A0 board run", "A1": "A1 board run", "B2": "B2 board run"}
KEEP = (".csv", ".md", ".json", ".png", ".txt")
STAMP = re.compile(r"(\d{8}_\d{4,6})")


def sh(*cmd):
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def header(path):
    """'# key=value' lines at the top or bottom of an app CSV."""
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                if ln.startswith("# ") and "=" in ln:
                    k, v = ln[2:].rstrip("\n").split("=", 1)
                    out.setdefault(k.strip(), v)
    except OSError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app", choices=sorted(CHECKLIST) + ["A3", "A5", "C3", "C5"])
    ap.add_argument("src", help="report folder (A0) or logs folder")
    ap.add_argument("--since", default="", help="only files whose name sorts at or after this stamp, e.g. 20261220_1000")
    ap.add_argument("--note", default="", help="free text: wiring, conditions, anything a reader needs")
    ap.add_argument("--out", default=os.path.join(ROOT, "runs"))
    ap.add_argument("--allow-sim", action="store_true", help="archive a simulator run (marked as such)")
    a = ap.parse_args()

    files = []
    for dp, _, fs in os.walk(a.src):
        for fn in sorted(fs):
            m = STAMP.search(fn)                       # a1_live_20261220_101500_raw.csv -> 20261220_101500
            stamp = m.group(1) if m else ""
            if fn.endswith(KEEP) and (not a.since or (stamp and stamp >= a.since) or a.app == "A0"):
                files.append(os.path.join(dp, fn))
    csvs = [f for f in files if f.endswith(".csv")]
    if not csvs and not any(f.endswith("report.json") for f in files):
        sys.exit(f"no logs or report in {a.src}")

    heads = {os.path.basename(f): header(f) for f in csvs}
    meta = {}
    rep = next((f for f in files if f.endswith("report.json")), None)
    if rep:
        meta = json.load(open(rep, encoding="utf-8")).get("meta", {})
    first = next(iter(heads.values()), {}) if heads else {}
    get = lambda k: meta.get(k) or first.get(k) or "unknown"  # noqa: E731
    simulated = "simulat" in (str(meta.get("mode", "")) + get("board_core") + get("firmware")).lower()
    if simulated and not a.allow_sim:
        sys.exit("these logs come from the simulator; pass --allow-sim to archive them anyway (they will be marked)")
    warnings = []
    if get("board_core").startswith("unknown"):
        warnings.append("board core version unknown: write the IDE's arduino:zephyr version in --note")
    if get("board_serial").startswith("unknown"):
        warnings.append("board serial unknown: was this run on the UNO Q?")

    serial = get("board_serial")
    tag = "sim" if simulated else (serial[-6:] if not serial.startswith("unknown") else "board")
    name = f"{time.strftime('%Y%m%d_%H%M%S')}_{a.app}_{tag}"
    dest = os.path.join(a.out, name)
    os.makedirs(dest, exist_ok=False)
    rec_files = {}
    for f in files:
        rel = os.path.relpath(f, a.src)
        os.makedirs(os.path.dirname(os.path.join(dest, rel)) or dest, exist_ok=True)
        shutil.copy2(f, os.path.join(dest, rel))
        rec_files[rel] = hashlib.sha256(open(f, "rb").read()).hexdigest()

    dirty = bool(sh("git", "status", "--porcelain"))
    record = {
        "app": a.app, "archived": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "simulated": simulated,
        "repository_commit": sh("git", "rev-parse", "HEAD") or "unknown", "tree_dirty": dirty,
        "board_serial": serial, "board_model": get("board_model"), "board_core": get("board_core"),
        "board_zephyr": get("board_zephyr"), "firmware": get("firmware"), "firmware_built": get("firmware_built"),
        "os_image": get("os_image"), "kernel": get("kernel"), "manifest": get("manifest"),
        "link_status": sh("sh", "tools/link.sh", "status") if not simulated else "n/a (simulator)",
        "checklist": f"docs/board-checklists.md, section '{CHECKLIST.get(a.app, a.app)}'",
        "note": a.note, "warnings": warnings, "files_sha256": rec_files,
    }
    json.dump(record, open(os.path.join(dest, "run.json"), "w", encoding="utf-8"), indent=2, sort_keys=True)
    print(f"archived {len(rec_files)} files -> {os.path.relpath(dest, ROOT)}")
    if dirty:
        print("WARNING: the working tree has uncommitted changes; the commit above does not fully describe the code")
    for w in warnings:
        print("WARNING:", w)


if __name__ == "__main__":
    main()
