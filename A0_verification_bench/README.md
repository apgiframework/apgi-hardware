# A0 · APGI verification bench

The UNO Q tests APGI against itself. The STM32U585 plays seeded test signals on
its two 12-bit DACs and reads them back through two of its own ADC inputs. The
Linux side feeds the **measured** ADC values, sample by sample, to two
independent programs:

* `apgi_impl.py`: the implementation under test (streaming, O(1) windows, runs live);
* `apgi_ref.py`: your float64 reference (`core_step`, unchanged copy of your upload).

and compares every state variable at every sample (TC-04). Because both see the
same measured numbers, any difference between them is a mathematical
difference. The analogue path is measured separately (E0, and a reference run on
the commanded DAC codes in every experiment), so analogue error can never be
mistaken for a math error.

```
seeded plan ─► STM32: DAC0 ─1 kΩ─► A2 (x_e)  ─┐ timestamped S lines
                      DAC1 ─1 kΩ─► A3 (x_i)  ─┘        │ /dev/ttyHS1
                                                        ▼
                         apgi_impl (live)   apgi_ref (measured)   apgi_ref (commanded)
                                └──── TC-04 state-by-state ────┘          │
                                                └──── analogue effect ────┘
                                                        ▼
                                          report.md · report.json · CSV · PNG
```

## Wiring

Disconnect every other circuit from A0 to A3 first (the A1 hub uses A1, A2 and A3).

| Output | Series resistor | Input | Model channel |
| --- | --- | --- | --- |
| A0 / DAC0 | 1 kΩ | A2 | exteroceptive x_e |
| A1 / DAC1 | 1 kΩ | A3 | interoceptive x_i |

No 1 kΩ to hand: three 330 Ω in series (990 Ω) work. Everything stays at 3.3 V; the
resistor only limits current if a pin is misconfigured. Nothing else is needed.

## Files

| File | Role |
| --- | --- |
| `apgi_bench/apgi_bench.ino` | MCU firmware: plan player, DAC out, ADC in, µs timestamps |
| `apgi_bench/bench_gen.h` | integer-only seeded generator (xorshift32, Irwin–Hall Gaussian) |
| `apgi_bench/apgi_time.h` | shared UART/timing helpers (same as the other apps) |
| `bench_gen.py` | bit-exact Python twin of `bench_gen.h` (the host checks every echoed code) |
| `apgi_impl.py` | APGI v1.2 minimal core, implementation under test |
| `apgi_ref.py` | your reference model (unchanged) |
| `bench_core.py` | acquisition, the three model runs, TC-04 comparison |
| `experiments.py` | the eleven plans (E0 to E10) and their pass/fail criteria |
| `a0_bench.py` | main program and report writer |
| `bench_sim.py`, `a0_sim_mcu.py` | simulated MCU (in-process, or on a pseudo-terminal) |
| `tests/test_gen.py` | compiles `bench_gen.h` with g++ and compares it with `bench_gen.py` |
| `tests/test_impl_vs_ref.py` | host-only implementation vs reference check |
| `tests/test_mutations.py` | seeds three SSOT §10.1 prohibited shortcuts into the implementation; the bench must fail each |

## Run it

On the Mac, Arduino IDE 2: open `apgi_bench/apgi_bench.ino`, board **Arduino UNO Q**
(`arduino:zephyr:unoq`), Upload. Then:

```sh
scp -r apgi-hardware arduino@<hostname>.local:~/
ssh arduino@<hostname>.local
cd ~/apgi-hardware && sh tools/setup_board.sh          # once (pyserial, numpy, matplotlib)
sh tools/link.sh take                              # free /dev/ttyHS1, release the MCU
cd A0_verification_bench
python3 a0_bench.py                                # all experiments, about 26 minutes
python3 a0_bench.py --only E1,E6                   # a subset (E0 calibration is always added)
python3 a0_bench.py --long-minutes 60              # longer E10
sh ../tools/link.sh give                           # App Lab works again
```

Without a board (any computer with Python 3, numpy; matplotlib optional):

```sh
python3 a0_bench.py --sim                          # in-process simulated MCU and analogue path
python3 a0_sim_mcu.py &                            # or: simulated MCU on a pseudo-terminal...
python3 a0_bench.py --port /dev/pts/N              # ...to exercise the real serial code
python3 tests/test_gen.py && python3 tests/test_impl_vs_ref.py
python3 tests/test_mutations.py                    # proves the bench catches wrong implementations
```

Each run writes `reports/<timestamp>/`: `report.md` (verdicts and numbers), `report.json`,
one CSV per experiment (every sample: codes, inputs, draws, dt, both models' states) and
one PNG per experiment. The exit code is 0 only if every check passed.

## Experiments

| Id | Experiment | Objective | Pass criteria (main) |
| --- | --- | --- | --- |
| E0 | DAC→ADC staircase | calibration | gain 0.9–1.1, offset ≤ 100 codes, R² ≥ 0.9995, noise ≤ 6 codes, crosstalk ≤ 1% |
| E1 | Gaussian noise | zero-mean excess surprise (TC-07) | \|mean S_inst\| ≤ 4·SE + 0.02; TC-14 operating point reported |
| E2 | ± pulses | sign symmetry (TC-09) | x → −x gives an identical trajectory; path adds ≤ 2% asymmetry |
| E3 | variance steps 100→600→300 codes | precision adaptation | median Π_e within ±20% of 1/var(measured); monotone; inside clamp |
| E4 | forced ignitions, then constant DAC | threshold recovery | τ_fit = τ_θ ± 1%; commanded run: no ignitions, exact decay, ≤ 5% excess left |
| E5 | identical 0.2 s step every 3 s | state-dependent ignition | Spearman ρ(θ_eff, P_hit) ≤ −0.5, p < 0.01 |
| E6 | 40 forced ignitions (u = 0) | exactly-once reset (TC-12, TC-11) | every ignition explained by exactly one δ_reset, δ_ref and ρ_retain, in both models |
| E7 | planned drops (3%, and 50-sample bursts) | failure handling (TC-13) | every gap found; NaN rejected with state unchanged; no unplanned losses |
| E8 | A2 reading frozen 25 s | precision bounds (TC-10) | Π in [0.1, 10] always; clamp engages; S_inst bounded; all finite |
| E9 | 5, 10, 20 ms and 10 ± 3 ms blocks | hazard invariance (TC-06) | sampler P(≥1) spread ≤ ×1.03; per-step Bernoulli ratio ≥ 3 |
| E10 | 10 min (default) | numerical stability, timing | no error growth; interval p99 ≤ 500 µs; 0 losses; host p99 < 2 ms |

Every experiment also checks that the MCU played exactly the seeded sequence
(every echoed DAC code equals the host's replay) and TC-04 (all 14 compared
variables within the SSOT TC-18 rule, |a − ref| ≤ 1e-12 + 1e-9·|ref|, from
`common/ssot_tol.py`, identical ignitions).

Bench parameters: SSOT v1.2 core defaults, operating point OP-V12 (γ_sig 7.5,
θ₀ 0.62, r_max 10 s⁻¹), τ_θ = 10 s, δ_reset = 0.2 (E6 adds δ_ref = 0.2, E9 sets
δ_reset = 0). Input map x = (code − 2048)/200, so SD-200 noise gives Π ≈ 1.
These are bench choices that make each property visible, not adopted values.

## Findings the bench surfaces (read with the report)

* **Constant input on a real ADC is not "no input" (E4).** One to two codes of ADC noise
  are standardised to unit z, and their tiny variance drives Π to Π_max, so the drive is
  amplified up to tenfold and ignitions continue. The pass/fail recovery check therefore
  uses the commanded (exactly constant) codes; the measured run is reported beside it.
* **Unfreezing a stuck sensor (E8).** With σ_ref ≈ 0 the next sample gives z ≈ ε/ε_stab
  (10⁷ to 10⁸). Finite and reproduced by both models, but S jumps by that order.
* **dt and white input (E9).** The hazard sampler is dt-invariant; the full model on
  per-sample white input is not exactly, because Var(S) ∝ λ ∝ dt.

## Status

Tightening TC-04 from 1e-9 + 1e-9·max(|a|,|b|) to the SSOT rule exposed a real
drift: on E4's measured run the implementation's running window sums, re-summed every
512 steps, put S up to 3.3× outside the bound (|Δ| 5.6e-11 where S is near zero). The
windows are now re-summed every 64 steps; E4 passes with S at 0.25% of the bound, at
the cost of host p99 rising from about 11 µs to 130 µs per step (budget 2 ms).


In simulation, all 72 checks pass under the SSOT TC-18 rule with the default
analogue model and with three other noise seeds (11, 23, 42; 19 Dec 2026) and with a three-times noisier, less linear model; the serial
path was tested through a pseudo-terminal; three deliberately wrong implementations
(uncentred drive, double retention, ε_t inside its own window) are each caught by
TC-04 and by a behaviour check; the generator in `bench_gen.h` is compiled
and compared bit for bit with its Python twin; the sketch compiles against a stub
Arduino API, and CI builds it with the pinned `arduino:zephyr` core. The simulated numbers
are not measurements of a UNO Q.

On the board, the first run passed 71 of 72 checks and failed host timing: E10 p99 was
4,331 µs against the 2,000 µs limit (4,179 µs on a repeat). The window
re-summation was optimized afterwards. The optimized version passes CI but has not been
timed on the board.
