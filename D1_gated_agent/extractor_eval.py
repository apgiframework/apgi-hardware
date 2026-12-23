#!/usr/bin/env python3
"""Score the text extractor.

    python3 D1_gated_agent/extractor_eval.py cases                  # regression cases, no download; in make check
    sh tools/fetch_d1_data.sh && python3 D1_gated_agent/extractor_eval.py public [--report FILE]

LIMITS below were fixed before the held-out messages were scored. Held-out labels:
data/heldout2_labels.tsv, ids only (sample 1 was used up shaping rules-2); the text comes from the fetched GoEmotions test file.
"""
import argparse
import csv
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import extractor as X  # noqa: E402
import regulator as G  # noqa: E402

CUE = G.load_params().distress_min
DATA = os.path.join(HERE, "data", "public")
LIMITS = {                                             # name: (direction, limit)
    "false distress cue, held-out turns without own distress": ("max", .05),
    "distress cue found, held-out turns with own distress": ("min", .50),
    "false distress cue, all GoEmotions test comments labelled neutral only": ("max", .03),
    "false support request, all Banking77 test queries": ("max", .005),
    "safety flag, all Banking77 test queries": ("max", .005),
}


def flags(text):
    s, _ = X.signals(text)
    return s["distress"] >= CUE, s["request"], s["safety"]


def wilson(k, n, z=1.96):
    """95% interval for a proportion."""
    if not n:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    m, h = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, m - h), min(1.0, m + h)


def cases():
    bad = n = 0
    with open(os.path.join(HERE, "data", "cases.tsv"), encoding="utf-8") as f:
        for line in f:
            if line.startswith("#"):
                continue
            want, text = line.rstrip("\n").split("\t")
            got = dict(zip(("distress", "request", "safety"), flags(text.replace("\\n", "\n"))))
            ok = not any(got.values()) if want == "none" else got[want]
            n += 1
            bad += not ok
            if not ok:
                print(f"[FAIL] want {want}, got {[k for k, v in got.items() if v]}: {text}")
    print(f"[{'FAIL' if bad else 'PASS'}] extractor cases: {n - bad}/{n}")
    return bad


def goemotions(split):
    with open(os.path.join(DATA, f"goemotions_{split}.tsv"), encoding="utf-8") as f:
        return [(i, t, lab.split(",")) for t, lab, i in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)]


def public(report):
    go = goemotions("test")
    text = {i: t for i, t, _ in go}
    with open(os.path.join(HERE, "data", "heldout2_labels.tsv"), encoding="utf-8") as f:
        held = [line.split() for line in f if not line.startswith("#")]
    own = [flags(text[i])[0] for i, lab in held if lab == "1"]
    other = [flags(text[i])[0] for i, lab in held if lab == "0"]
    neutral = [flags(t)[0] for _, t, lab in go if lab == ["27"]]
    with open(os.path.join(DATA, "banking77_test.csv"), encoding="utf-8") as f:
        bank = [flags(r["text"]) for r in csv.DictReader(f)]
    results = dict(zip(LIMITS, (other, own, neutral, [b[1] for b in bank], [b[2] for b in bank])))
    rows, fails = [], 0
    for name, hits in results.items():
        way, lim = LIMITS[name]
        k, n = sum(hits), len(hits)
        ok = k / n <= lim if way == "max" else k / n >= lim
        fails += not ok
        lo, hi = wilson(k, n)
        rows.append(dict(measure=name, hits=k, n=n, rate=k / n, ci95=[lo, hi], limit=f"{way} {lim}", passed=ok))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {k}/{n} = {k / n:.1%} (95% {lo:.1%} to {hi:.1%}; {way} {lim:.1%})")
    if report:
        with open(report, "w", encoding="utf-8") as f:
            json.dump(dict(extractor=X.VERSION, cue=CUE, results=rows), f, indent=2)
            f.write("\n")
    return fails


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("cases", "public"))
    ap.add_argument("--report")
    a = ap.parse_args()
    sys.exit(1 if (cases() if a.what == "cases" else public(a.report)) else 0)
