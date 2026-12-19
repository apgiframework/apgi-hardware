#!/usr/bin/env python3
"""a0_sim_mcu.py - simulated apgi_bench MCU on a pseudo-terminal.

Tests the real serial code path of a0_bench.py without a board:
    python3 a0_sim_mcu.py            # prints e.g. /dev/pts/5
    python3 a0_bench.py --port /dev/pts/5 --only E7
--realtime paces samples at the planned period (default: as fast as possible).
"""
import argparse
import os
import select
import sys
import time
import tty

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_sim  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--realtime", action="store_true")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    master, slave = os.openpty()
    tty.setraw(slave)
    print(os.ttyname(slave), flush=True)
    sim = bench_sim.SimLink(bench_sim.AnalogModel(seed=a.seed), burst=1 if a.realtime else 50)
    buf, next_t = b"", time.time()
    while True:
        r, _, _ = select.select([master], [], [], 0.0005)
        if r:
            try:
                buf += os.read(master, 4096)
            except OSError:
                return
            *lines, buf = buf.split(b"\n")
            for raw in lines:
                cmd = raw.decode(errors="replace").strip()
                if cmd:
                    sim.send(cmd)
        if a.realtime and sim.play and time.time() < next_t:
            continue
        if sim.play and a.realtime:
            next_t += sim.play["e"].period_us[sim.play["k"]] * 1e-6 if sim.play["k"] else 0
            if not sim.play["k"]:
                next_t = time.time()
        out = sim.read_lines() if sim.play else (sim.out and [sim.out.pop(0) for _ in range(len(sim.out))]) or []
        for line in out:
            os.write(master, (line + "\n").encode())


if __name__ == "__main__":
    main()
