#!/usr/bin/env python3
"""C3 recorder: HELLO (read-only) -> log the metadata -> configure -> START -> N lines.

    python3 c3_record.py --alpha 0.9 --seed 12345 --minutes 40

START is sent only after the HELLO reply has been written to the log header (master plan
rule 7). Lines: N,seq,ms,x at 100 Hz; sequence gaps are counted and reported.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import apgi_link as L   # noqa: E402
import manifest as MF   # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--alpha", type=float, default=0.9)
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--minutes", type=float, default=40)
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    L.require_router_stopped(); L.install_stop_handler()
    link = L.Link(a.port, a.baud)
    link.send("STOP")
    for cmd in (f"ALPHA:{a.alpha}", f"SEED:{a.seed}"):
        link.send(cmd)
        r = link.wait_for("A,", 2)
        if not r or ",ok" not in r:
            sys.exit(f"generator refused {cmd}: {r}")
    hello = link.wait_for("H,", 3, resend="HELLO")
    if not hello or "one_over_f 2" not in hello:
        sys.exit(f"Need apgi_one_over_f 2.x; got {hello!r}")
    out = a.out or L.timestamped("c3")
    log = L.CsvLog(out, ["seq", "ms", "x"], MF.provenance("C3", hello, {"alpha_target": a.alpha, "seed": a.seed,
                                                                       "role": "positive control (synthetic)"}))
    log.f.flush()
    link.send("START")                       # only now: the metadata is on disk
    t_end, n, gaps, last = time.time() + 60 * a.minutes, 0, 0, None
    print(f"Recording {a.minutes} min to {out}. Ctrl+C stops early.")
    while not L.stop_requested() and time.time() < t_end:
        for line in link.read_lines():
            p = line.split(",")
            if p[0] != "N" or len(p) != 4:
                continue
            seq = int(p[1])
            if last is not None and seq != last + 1:
                gaps += 1
            last = seq
            log.f.write(f"{p[1]},{p[2]},{p[3]}\n")
            n += 1
            if n % 6000 == 0:
                print(f"{n / 100 / 60:.1f} min, {gaps} gaps")
    link.send("STOP")
    log.close(); link.close()
    print(f"Stopped. {n} lines, {gaps} sequence gaps. Analyse: python3 c3_analyze.py {out}")


if __name__ == "__main__":
    main()
