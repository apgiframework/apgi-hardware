# A0 simulator report, 19 Dec 2026 (SSOT tolerance)

`make bench-sim` on the code of this commit: 72 checks passed, 0 failed, under the SSOT
TC-18 rule. Simulated MCU and analogue path (`bench_sim.py`, seed 7, E10 10 minutes).

This is simulation output, not a board measurement: its timing and analogue numbers are
fabricated by the simulator. It is kept so the first board run can be compared with it.
The per-sample CSVs (about 45 MB) are left out; rerun `make bench-sim` to regenerate them.
`SHA256SUMS` lists the files as generated.
