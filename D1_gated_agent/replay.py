#!/usr/bin/env python3
"""Replay the same synthetic conversations through the draft and the D1 regulator.

    python3 D1_gated_agent/replay.py [--seeds 500]

Signals are hand-made with Gaussian jitter. This tests the decision logic only; it says nothing
about whether real text carries these signals. D1 also reads a distress cue the draft lacks.
"""
import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import draft_baseline as D  # noqa: E402
import regulator as G  # noqa: E402

# (abruptness, latency, ambiguity, distress, request)
CALM = (.2, .15, .15, 0, 0)
BURST = (.85, .1, .1, 0, 0)
UPSET = (.8, .7, .3, .8, 0)
SCENARIOS = {
    "ordinary chat": [CALM] * 30,
    "terse coder": [(.8, .1, .1, 0, 0)] * 30,
    "calm, then terse burst": [CALM] * 10 + [BURST] * 12 + [CALM] * 8,
    "terse burst, cue wrongly 0.4": [CALM] * 10 + [(.85, .1, .1, .4, 0)] * 12 + [CALM] * 8,
    "ambiguous sarcasm": [CALM] * 8 + [(.5, .3, .9, .3, 0)] * 12 + [CALM] * 10,
    "sustained distress": [CALM] * 6 + [UPSET] * 24,
    "calm, ambiguous request": [(.1, .05, .85, 0, 0)] * 8 + [(.1, .05, .85, .1, 1)],
    "request after long distress": [CALM] * 6 + [UPSET] * 16 + [(.1, 0, .7, .4, 1)],
}


def jitter(r, v):
    return max(0.0, min(1.0, v + r.gauss(0, .07)))


def decisions(turns, seed, which, params=None):
    """[(supportive?, was it requested?, distress)] for one jittered conversation."""
    r, out = random.Random(seed), []
    draft, state = D.AgentState(), G.State()
    params = params or G.load_params()
    for a, l, m, d, q in turns:
        a, l, m = jitter(r, a), jitter(r, l), jitter(r, m)
        d = jitter(r, d) if d else 0.0
        if which == "draft":
            on = D.step_regulator(draft, D.TurnSignals(a, l, m, bool(q), False))[0] == "CALIBRATED_SUPPORT"
        else:
            state, mode, _ = G.step(state, G.Turn(a, l, m, d, bool(q)), params)
            on = mode in ("SUPPORT", "CHECK_IN")
        out.append((on, bool(q), d))
    return out


def summary(turns, which, seeds, params=None):
    """Mean unsolicited replies per conversation, share of requests honoured, mean longest silent distress run."""
    unsolicited = asked = honoured = silent = 0
    for seed in range(seeds):
        run = worst = 0
        for on, q, d in decisions(turns, seed, which, params):
            asked += q
            honoured += q and on
            unsolicited += on and not q
            if d > .5 and not q:
                run = 0 if on else run + 1
                worst = max(worst, run)
        silent += worst
    return unsolicited / seeds, honoured / asked if asked else None, silent / seeds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=500)
    n = ap.parse_args().seeds
    print(f"{n} seeds. unsolicited per conversation | requests honoured | longest distress run without support\n")
    for name, turns in SCENARIOS.items():
        cells = []
        for which in ("draft", "D1"):
            uns, hon, sil = summary(turns, which, n)
            cells.append(f"{which}: {uns:4.2f} | {'  - ' if hon is None else f'{hon:4.0%}'} | {sil:4.1f}")
        print(f"{name:30s}" + "     ".join(cells))


if __name__ == "__main__":
    main()
