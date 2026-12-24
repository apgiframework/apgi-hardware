#!/usr/bin/env python3
"""Message in, tone out: extractor + regulator, with no reply text yet.

    python3 D1_gated_agent/pipeline.py            # type messages, see the decision and the rules behind it

Unsolicited check-ins are OFF by default, because the extractor failed both distress limits on unseen
messages (README.md). A check-in the regulator would have made is logged as withheld=1 and the
reply stays NEUTRAL. The safety path and explicit requests do not depend on that cue.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extractor as X  # noqa: E402
import regulator as G  # noqa: E402


class Pipeline:
    def __init__(self, check_ins=False, params=None):
        self.p = params or G.load_params()
        self.check_ins = check_ins
        self.x, self.state = X.Extractor(), G.State()

    def handle(self, text, latency_s=None):
        """Returns (mode, log). The log holds signals and rule names, never the message."""
        turn, why = self.x.read(text, latency_s)
        self.state, mode, log = G.step(self.state, turn, self.p)
        withheld = mode == "CHECK_IN" and not self.check_ins
        if withheld:
            mode = "NEUTRAL"
        log.update(mode=mode, withheld=int(withheld), extractor=X.VERSION, signals=vars(turn).copy(), why=why,
                   latency_s=latency_s)
        return mode, log


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check-ins", action="store_true", help="allow unsolicited check-ins (extractor not good enough yet)")
    pipe = Pipeline(ap.parse_args().check_ins)
    shown = time.monotonic()
    print("Type a message; Ctrl+D ends. This shows decisions only and stores nothing.")
    try:
        while True:
            text = input("> ")
            # a line prompt sees only Enter, so this delay includes typing time
            mode, log = pipe.handle(text, time.monotonic() - shown)
            fired = {k: v for k, v in log["why"].items() if v}
            print(f"  {mode}{' (check-in withheld)' if log['withheld'] else ''}   "
                  + " ".join(f"{k}={float(v):.2f}" for k, v in log["signals"].items()) + f"   {fired or ''}")
            shown = time.monotonic()
    except (EOFError, KeyboardInterrupt):
        print()


if __name__ == "__main__":
    main()
