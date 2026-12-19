"""Does the bench catch a wrong implementation? Seeds three SSOT §10.1 prohibited shortcuts
into a copy of apgi_impl.py and runs E1 and E6 on the simulated MCU. Each must fail.
Run: python3 tests/test_mutations.py   (about 1 minute)"""
import io
import os
import sys
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import a0_bench  # noqa: E402
import apgi_impl as I  # noqa: E402

MUTANTS = {
    "uncentred drive Π|z|": ("(abs(z_e) - M0)", "abs(z_e)"),
    "retention applied twice": ('            self.S *= p["rho_retain"]\n', '            self.S *= p["rho_retain"] ** 2\n'),
    "ε_t inside its own reference window": ("        me, se = self.win_e.stats()\n",
                                            "        self.win_e.push(eps_e, 10**9); me, se = self.win_e.stats(); self.win_e.w.pop()\n"),
}


def main():
    src = open(os.path.join(HERE, "apgi_impl.py")).read()
    caught = 0
    for name, (a, b) in MUTANTS.items():
        assert a in src, name
        exec(compile(src.replace(a, b), "apgi_impl.py", "exec"), I.__dict__)
        sys.argv = ["a0_bench.py", "--sim", "--only", "E1,E6", "--no-csv", "--out", os.path.join("/tmp", "a0_mutant")]
        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                a0_bench.main()
                code = 0
            except SystemExit as e:
                code = e.code
        fails = [ln.strip() for ln in buf.getvalue().splitlines() if "[FAIL]" in ln]
        caught += code != 0
        print(f"{'CAUGHT' if code else 'MISSED'}  {name}: {len(fails)} failing checks, e.g. {fails[0][:110] if fails else '-'}")
    exec(compile(src, "apgi_impl.py", "exec"), I.__dict__)
    assert caught == len(MUTANTS), f"only {caught}/{len(MUTANTS)} mutants caught"
    print(f"all {len(MUTANTS)} mutants caught")


if __name__ == "__main__":
    main()
