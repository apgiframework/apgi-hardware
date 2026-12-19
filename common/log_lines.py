#!/usr/bin/env python3
"""Generic logger: writes every MCU line with a given prefix to a CSV.

python3 log_lines.py --prefix V --columns mcu_ms,light,dial,touch,s_inst,S,theta,theta0,ign_total --name a3
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apgi_link as L  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--columns", required=True)
    ap.add_argument("--name", default="log")
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    cols = a.columns.split(",")
    L.require_router_stopped(); L.install_stop_handler()
    link = L.Link(a.port, a.baud)
    out = a.out or L.timestamped(a.name)
    meta = {"prefix": a.prefix}
    log = L.CsvLog(out, cols, meta)
    n = 0
    print(f"Logging '{a.prefix},' lines to {out}. Ctrl+C to stop.")
    while not L.stop_requested():
        for line in link.read_lines():
            if line.startswith("H,"):
                print("firmware:", line); log.f.write(f"# firmware={line}\n")
            parts = line.split(",")
            if parts[0] == a.prefix and len(parts) == len(cols) + 1:
                log.row(parts[1:]); n += 1
                if n % 500 == 0:
                    print(f"{n} rows; last: {line}")
    log.close(); link.close()
    print(f"Stopped. {n} rows in {out}")


if __name__ == "__main__":
    main()
