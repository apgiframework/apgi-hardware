#!/usr/bin/env python3
"""Label your own chat messages, then score the extractor on them. Everything stays on this machine.

    python3 D1_gated_agent/label_turns.py messages.txt     # from pick_messages.py, or one message per line; resumes
    python3 D1_gated_agent/label_turns.py --score

Writes D1_gated_agent/data/private/labels.tsv, which git ignores. The extractor's answer is not
shown while you label, so it cannot influence you.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from extractor_eval import flags, wilson  # noqa: E402

OUT = os.path.join(HERE, "data", "private", "labels.tsv")
KEYS = {"d": "distress", "r": "request", "n": "none"}


def load():
    if not os.path.exists(OUT):
        return []
    with open(OUT, encoding="utf-8") as f:
        return [line.rstrip("\n").split("\t", 1) for line in f]


def label(path):
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    os.umask(0o077)                                        # the labels are readable only by you
    done = {t for _, t in load()}
    with open(path, encoding="utf-8") as f:
        todo = [m for m in (" ".join(line.split()) for line in f) if m and m not in done]
    print("d = I was distressed or frustrated, r = I was asking for support, n = neither, s = skip, q = quit")
    with open(OUT, "a", encoding="utf-8") as out:
        for i, m in enumerate(todo, 1):
            a = ""
            while a not in (*KEYS, "s", "q"):
                a = input(f"\n[{i}/{len(todo)}] {m}\n d/r/n/s/q: ").strip().lower()
            if a == "q":
                break
            if a in KEYS:
                out.write(f"{KEYS[a]}\t{m}\n")
                out.flush()


def score():
    rows = [(lab, flags(t)) for lab, t in load()]
    if not rows:
        sys.exit("no labels yet")
    for name, hits in (("distress found", [f[0] for lab, f in rows if lab == "distress"]),
                       ("false distress cue", [f[0] for lab, f in rows if lab == "none"]),
                       ("requests found", [f[1] for lab, f in rows if lab == "request"]),
                       ("false requests", [f[1] for lab, f in rows if lab != "request"])):
        if hits:
            lo, hi = wilson(sum(hits), len(hits))
            print(f"{name}: {sum(hits)}/{len(hits)} = {sum(hits) / len(hits):.0%} (95% {lo:.0%} to {hi:.0%})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    score() if sys.argv[1] == "--score" else label(sys.argv[1])
