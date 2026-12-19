"""Compile bench_gen.h with g++ and compare its output with bench_gen.py, bit for bit."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import bench_gen as G  # noqa: E402

SEED = 20261218
PLAN = [
    G.Seg(300, G.gauss(2048, 200), G.const(1000), period_us=10000, jitter_us=1500),
    G.Seg(400, G.pulse(2048, 150, 900, 37, 6, True), G.rpulse(2048, 80, -700, 5, 40, 4), drop_every=50, drop_len=3),
    G.Seg(250, G.gauss(100, 600), G.gauss(4000, 600), flags=3),   # clipping at both rails
    G.Seg(200, G.rpulse(2048, 0, 1500, 0, 0, 1), G.pulse(2048, 0, -2000, 10, 10, False), period_us=5000),
    G.Seg(300, G.stair(0, 130, 7, 33), G.const(2048)),
]


def main():
    exe = os.path.join(tempfile.mkdtemp(), "gen_check")
    subprocess.run(["g++", "-O2", "-std=c++11", "-o", exe, os.path.join(HERE, "gen_check.cpp")], check=True)
    stdin = f"{SEED}\n" + "\n".join(" ".join(str(v) for v in s.ints()) for s in PLAN) + "\n"
    out = subprocess.run([exe], input=stdin, capture_output=True, text=True, check=True).stdout.split()
    e = G.expand(SEED, PLAN)
    py = [f"{k},{e.d0[k]},{e.d1[k]},{int(e.dropped[k])},{e.period_us[k]}" for k in range(len(e.d0))]
    assert len(out) == len(py), (len(out), len(py))
    bad = [i for i, (a, b) in enumerate(zip(out, py)) if a != b]
    assert not bad, f"first mismatch at k={bad[0]}: C++ {out[bad[0]]} vs Python {py[bad[0]]}"
    print(f"bench_gen.h == bench_gen.py for {len(py)} samples "
          f"(codes {e.d0.min()}..{e.d0.max()}, {int(e.dropped.sum())} drops, jitter {e.period_us.min()}..{e.period_us.max()} us)")


if __name__ == "__main__":
    main()
