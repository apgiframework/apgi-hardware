# APGI on the Arduino UNO Q

Hardware-in-the-loop apps, a verification bench and firmware for running the APGI (Allostatic Precision-Gated Ignition) minimal core on an Arduino UNO Q, measured against the APGI Single Source of Truth (SSOT), framework v1.2.

[![Board](https://img.shields.io/badge/Arduino-UNO%20Q-5b6b7f)](https://docs.arduino.cc/hardware/uno-q/)
[![Core](https://img.shields.io/badge/FQBN-arduino%3Azephyr%3Aunoq-5b6b7f)](#reproducibility)
[![Python](https://img.shields.io/badge/Python-3%20(Debian%2013)-5b6b7f)](tools/setup_board.sh)
[![check](https://github.com/apgiframework/apgi-hardware/actions/workflows/check.yml/badge.svg)](https://github.com/apgiframework/apgi-hardware/actions/workflows/check.yml)
[![License: MIT](https://img.shields.io/badge/code-MIT-2a5db0)](LICENSE)
[![DOI](https://img.shields.io/badge/Zenodo-10.5281%2Fzenodo.21632263-2a5db0)](https://doi.org/10.5281/zenodo.21632263)

[Specification](https://github.com/apgiframework/apgi-lean/tree/main/specification) · [Quickstart](#quickstart) · [Apps](#apps) · [Verification bench](A0_verification_bench/README.md) · [Archive](https://doi.org/10.5281/zenodo.21632263)

## How this repo relates to the other APGI repositories

- **[apgi-framework](https://github.com/apgiframework/apgi-framework):** the companion code for the four APGI papers, including their figure and simulation scripts.
- **[apgi-implementation](https://github.com/apgiframework/apgi-implementation):** the reference implementation of the APGI v1.2 core, with the computation engine and the identifiability and recovery gates.
- **[apgi-lean](https://github.com/apgiframework/apgi-lean):** the registry, the Lean proofs and the verification routines.
- **[apgi-validation](https://github.com/apgiframework/apgi-validation):** the application layer: the registered protocol bundle, the validation and falsification protocols and the K-gate pipeline.
- **[apgi-api](https://github.com/apgiframework/apgi-api):** the hosted REST API at `api.apgiframework.com` for the research pilot: consent, battery ingestion, scoring and norms.
- **[apgi-system](https://github.com/apgiframework/apgi-system):** the testing, simulation and analysis platform, with a desktop GUI, a REST API server and a Python API.
- **[apgi-research](https://github.com/apgiframework/apgi-research):** the desktop platform for paradigm simulations and human-supervised parameter tuning.
- **[APGI-Appendix](https://github.com/apgiframework/APGI-Appendix):** an iOS and macOS reference and learning app with a glossary, a bibliography and an illustrative simulator.
- **[APGI-Explorer](https://github.com/apgiframework/APGI-Explorer):** an iOS and macOS self-report questionnaire app.
- **apgi-hardware (this repository):** the v1.2 core on an Arduino UNO Q, with hardware-in-the-loop apps and a verification bench.

![APGI hardware architecture: acquisition, reference computation, logging, and replay](docs/apgi-hardware-architecture.png)

*Hardware and software architecture. The microcontroller acquires and timestamps; the Linux side parses, classifies, runs the pinned reference and logs. A replay of the log reproduces the live run.*

## What this repository does

APGI is specified in a numbered Single Source of Truth. This repository runs that specification on real hardware without re-implementing it. The STM32 microcontroller only acquires and timestamps; the Linux side runs the model through one path:

- `common/apgi_ref.py` is the pinned SSOT v1.2 reference (`core_state`, `core_step`), byte-identical in every place it appears and pinned by sha256;
- `common/apgi_adapter.py` wraps it and adds no mathematics;
- acquisition, fault classification, the fixed model grid, random draws and logging are separate layers, so any recording replays through identical code and must reproduce the live run hash for hash.

> A matching run shows that the code on the board computes what the pinned reference computes, from the same measured numbers. It is never evidence that APGI describes the brain. Simulator timing is fabricated and validates nothing about timing.

Every run is driven by a parameter manifest. A manifest is either adopted, pending (marked in every log header and needing `--allow-pending`) or refused because the SSOT does not yet define its values. Nothing undefined is filled in silently.

## Apps

| Folder | App | MCU sketch | Linux program | State |
| --- | --- | --- | --- | --- |
| `A0_verification_bench/` | Two-channel verification bench | `apgi_bench` | `a0_bench.py` | v1; passes in simulation; on the board, 71 of 72 checks passed and host timing failed |
| `A1_split_brain_hil/` | Sensor and model loop | `apgi_sensor_hub` 2.0 | `a1_host.py`, `a1_tests.py`, `dfa_monitor.py` | v2 |
| `A3_ignition_viz/` | Ignition display on the LED matrix | `apgi_ignition_viz` 2.0 | A1's `a1_host.py --display`, `a3_latency.py` | v2 |
| `A5_precision_array/` | Precision array, fault-first | A1's `apgi_sensor_hub` 2.0 | `a5_host.py` | v2 |
| `B2_response_box/` | Response box timing | `apgi_response_box` 2.0 | `b2_host.py` | v2 |
| `C3_one_over_f/` | Spectral (1/f) control | `apgi_one_over_f` 2.0 | `c3_record.py`, `c3_analyze.py`, `c3_controls.py` | v2 |
| `C5_thermal_homeostat/` | Thermal control | `apgi_homeostat` | `c5_host.py` | v1, not rebuilt: stand-in model, excluded from APGI results |
| `D1_gated_agent/` | Tone regulator for a support agent | none yet | `agent.py`, `pipeline.py`, `replay.py`, `d1_tests.py`, `d1_agent_tests.py` | v0; no board run yet; unsolicited check-ins disabled by an engineering rule (not part of APGI v1.2); excluded from APGI results |

Each folder has its own README; the hardware apps include a wiring card. All MCU I/O is 3.3 V; 5 V parts (HC-SR04 echo, LCD backpack pull-ups, relay, servo) stay disconnected until the app's README says how to translate them.

**A0, the verification bench,** is where to start. The STM32 plays seeded test signals on its two 12-bit DACs and reads them back through its own ADC (DAC0 → 1 kΩ → A2, DAC1 → 1 kΩ → A3). The Linux side feeds the measured values, sample by sample, to the implementation under test and to the float64 reference, and compares every state variable at every sample. A second reference run on the commanded DAC codes separates analog error from mathematical error.

## Manifests

| Manifest | Status |
| --- | --- |
| `CFG-CORE` | Default for every app; SSOT defaults. |
| `OP-V12` | Declared operating point (θ₀ 0.62, γ 7.5, r_max 10). |
| `ENG-1-UNIT` | Proposed preset, pending approval; needs `--allow-pending` and is marked in every header. |
| `CFG-CORE-R` | Refused: the SSOT gives no δ_ref value yet. |
| `ENG-1-CLOSED`, `ENG-1-ABLATIONS`, `ENG-1-STRESS` | Refused: not defined until the recovery tests. |
| `INPUT-S1`, `INPUT-HY1` | Input maps: channel sources, scale, dial role, gap limit. |

Each file carries the sha256 of its merged parameters, so an edited or corrupted manifest is refused. After a deliberate change, run `python3 common/manifest.py --rehash`, then `make runnability` to update [RUNNABILITY.md](RUNNABILITY.md).

Input maps may also set `constant_handling` (per channel or one value). `model`, the default, sends flat/rest readings (`valid_constant`) to the model as before. `gap` holds them back like a gap, so the model pauses and resumes in a new segment when the channel changes again. The model itself is never altered. A1 also takes `--constant-handling` on the command line and records the override in the header.

## Quickstart

```bash
git clone https://github.com/apgiframework/apgi-hardware && cd apgi-hardware

# Laptop, no board (Python 3 with numpy and scipy; the A0 generator test also needs g++)
make fetch-golden                     # SSOT golden vectors from apgi-lean, pinned commit and sha256
make check                            # every board-free test
make bench-sim                        # A0 bench, 72 checks, simulated MCU
make stub-compile                     # g++ syntax check of every sketch (CI does the real build)

# Laptop, no board: run any host program against the line-protocol simulator
python3 tools/sim_mcu.py hub          # prints a pseudo-terminal path; pass it with --port
```

On the board:

```bash
# Mac: upload the app's sketch with Arduino IDE 2 (board "Arduino UNO Q", FQBN arduino:zephyr:unoq)
scp -r apgi-hardware arduino@<hostname>.local:~/
ssh arduino@<hostname>.local
cd ~/apgi-hardware && sh tools/setup_board.sh    # once: pyserial, numpy, scipy, matplotlib
sh tools/run_raw.sh python3 A1_split_brain_hil/a1_host.py live --minutes 10
                                                 # take the UART, run, and always give it back
python3 tools/run_record.py A1 A1_split_brain_hil/logs --since <stamp>   # archive the run under runs/
```

`run_raw.sh` calls `tools/link.sh take` first. This matters because stopping `arduino-router` resets the MCU and holds the "Linux ready" line low; with the default startup mode ("Wait for Linux") the sketch never starts until that line is raised again. `take` records the router's state, stops it, and holds that line high with a background `gpioset -z` (set `LINK_READY_NAME` to find the line by name rather than offset 70). `give` releases the line and restarts the router only if it was running before; `recover` restores everything after a crash or a lost state file; `status` shows the UART owner, the lines and any stale take. `LINK_GPIO_MODE=oneshot` keeps the `gpioset -t0` method that worked on the board on 18 Dec 2026. The held-line method is tested against fake system commands only; its repeat test across reboots and router restarts is in [docs/board-checklists.md](docs/board-checklists.md).

## Reproducibility

- **Board:** Arduino UNO Q (Qualcomm Dragonwing QRB2210 running Debian 13, STM32U585 running Zephyr), sketches built for `arduino:zephyr:unoq` with Arduino IDE 2. CI builds them with the core version pinned in `.github/workflows/check.yml`.
- **Build and board identity:** every HELLO reply ends in `core=...,zephyr=...,built=...` (CI builds embed the core version; IDE builds report `unknown`). Every log header adds `board_core`, `board_zephyr`, `firmware_built`, and the board serial and model read from the Linux device tree.
- **Pinned reference:** `common/apgi_ref.py`, sha256 `3bf6e598875616db4ce71a09da97406522479b32b5eede53c41784450f842f91` (byte-identical to apgi-lean's `verification/python/apgi_ref.py`). `tests/test_common.py` fails if any copy differs from the pin.
- **One tolerance rule:** every implementation-vs-reference comparison uses `common/ssot_tol.py`, the SSOT TC-18 rule |a − ref| ≤ 1e-12 + 1e-9·|ref|. `tests/test_tolerance_rule.py` fails if any other file defines its own.
- **Golden vectors:** `common/golden_pin.json` pins the apgi-lean commit and sha256 of `golden_vectors.json`; `tools/fetch_golden.sh` downloads exactly that file and `common/golden.py` refuses any other.
- **Board runs:** `tools/run_record.py` archives each run under `runs/` with the commit, board identity, core version and the sha256 of every file.
- **Shared firmware:** `apgi_hub.h` and `apgi_time.h` are identical in every sketch folder that uses them; the consistency test checks this.
- **Logs:** one timestamped CSV per run in each app's `logs/`, with manifest, parameter hash, seed, boot ID and firmware version in `# key=value` header lines. Floats are written with `repr`, so replays compare exactly.
- **Random draws:** Philox, indexed by segment and tick, so a replay draws the same numbers whatever the frame timing.
- **Frame protocol:** boot ID, sequence number, acquisition timestamp in µs, valid mask, overflow count and raw 12-bit integers, one write per frame. `HELLO` is read-only; streaming starts only on `START`. The full protocol is in `common/frames.py`.

## Repository map

| Path | Contents |
| --- | --- |
| `common/` | Pinned reference, adapter, frame parser, sensor-state table, manifests, DFA, the labeled stand-in. |
| `common/manifests/` | Parameter manifests and input maps, each with its parameter hash. |
| `A0_` … `D1_` | One folder per app: sketch, host program, tests and a README with its wiring card. |
| `tests/` | Board-free checks: package consistency, tolerance rule, sensor states, `link.sh`, B2 analyzer comparison. |
| `docs/` | `board-checklists.md` (board runs and repeat tests still to do), `APGI-Hardware-manual.md` (build instructions and checks for every app) and the wiring diagrams. |
| `runs/` | Archived board runs (`tools/run_record.py`). |
| `reports/` | Archived simulator reports, for comparison with board runs. |
| `RUNNABILITY.md` | Generated table of what runs now and what is blocked. |
| `.github/workflows/` | CI: board-free checks on Python 3.11 to 3.13 and the sketch build with the pinned core. |
| `tools/` | `setup_board.sh`, `link.sh` (UART ownership), `run_raw.sh` (crash-safe raw run), `sim_mcu.py` (line-protocol simulator), `fetch_golden.sh`, `compile_sketches.sh` (arduino-cli), `stub_compile.sh` and `stub_arduino/`, `runnability.py`, `run_record.py`, `clean_project.py` (safe cleanup), `link_test/` (UART smoke-test sketch). |

## Cleanup

- `make clean-preview` previews disposable cache and temporary-file cleanup.
- `make clean` prompts before removing those files.
- Add `ARGS="--generated"` to also remove generated C3/DFA images, or
  `ARGS="--delete-logs"` to delete recorded app logs. Logs are preserved by
  default because they contain run data.

## APGI SSOT v1.2

- **Specification:** the APGI Single Source of Truth (SSOT) v1.2, published in the [APGI v1.2 archive](https://doi.org/10.5281/zenodo.25024109).
- **Pinned reference:** the model is apgi-lean's `apgi_ref.py`, pinned by sha256. No app re-implements the equations, except A0's independent copy, which exists to be compared with the reference.
- **Hardware-to-software correspondence:** the microcontroller acquires and timestamps; the Linux side computes every model step. Replaying a recording must give the same state hashes as the live run.
- **Numerical tolerance:** every comparison uses the SSOT TC-18 rule, |a − ref| ≤ 1e-12 + 1e-9·|ref|. The golden vectors cover 13 families and both 120-step trajectories.
- **Timing verification:** A0 host timing failed on the board in both measured runs. The code was optimized afterwards, and the optimized version has not been timed on the board; see [Status and scope](#status-and-scope).
- **Parameter manifests:** `CFG-CORE` and `OP-V12` are defined by the SSOT. Every other parameter preset is pending approval or refused; see [Manifests](#manifests).
- **Hardware-specific deviations:** A0 re-sums its streaming windows every 64 steps to stay inside the tolerance. C5 still uses the stand-in model, and D1 is an engineering rule inspired by APGI. Neither C5 nor D1 output is an APGI v1.2 result.


## Status and scope

State as of 2026-12-28.

- **Model path is single.** Every app that reports APGI results calls `apgi_ref.core_step` through the adapter. The old stand-in model survives as `common/demo_standin.py`, labeled "not APGI v1.2", and only C5 still uses it.
- **Board contact:** the v1 A1 acquisition firmware has streamed frames on `/dev/ttyHS1` on a real UNO Q (26 Dec 2026). The first physical A0 run passed 71 checks and failed one, host timing (E10 p99 4,331 µs against a 2,000 µs limit; 4,179 µs on a repeat). The 2.0 sketches have not yet run on the board. CI builds every sketch with the pinned `arduino:zephyr` core on each pull request; `make stub-compile` is a quick g++ syntax check against a stub API and says nothing about the real build. The board runs still to do are listed in [docs/board-checklists.md](docs/board-checklists.md).
- **Simulator-tested:** A0 passes 72 checks in simulation under the SSOT tolerance rule and catches all three seeded SSOT-prohibited bugs. A1 passes 31 acceptance tests, the SSOT golden vectors and 9 of 9 mutations. The golden vectors (apgi-lean, pinned commit) pass on `apgi_ref` and on A0's independent implementation, including both 120-step trajectories. A3, B2 and C3 pass their simulator runs. A5 passes every check except the hand-wave one, which needs a person at the light sensor.
- **Transport:** every app uses the raw internal UART (`tools/link.sh take`, or `tools/run_raw.sh` which always gives it back). Bridge, the planned default transport, is not built yet.
- **Out of scope:** human-participant data. The B2 response box ships with loopback and bounce tests only; `rt` mode with a person needs ethics approval, consent and screening first.
- **One command to check the package (no board needed):** `make fetch-golden && make check`: package consistency, the single tolerance rule, sensor states, `link.sh` against fake system commands, the B2 analyzer comparison, A0 generator, implementation-vs-reference and mutation tests, A1 acceptance and mutation tests, D1 policy and agent tests, golden vectors, the runnability table and the C3 self-test. `make bench-sim` runs the full A0 bench against its simulated MCU. CI runs all of these on Python 3.11, 3.12 and 3.13.

## Validation and limitations

- A0 now compares at the SSOT rule. Tightening it exposed a real drift in A0's streaming window sums on E4 (S exceeded the bound by up to 3.3× near zero); re-summing every 64 steps instead of 512 fixed it, at an off-board host p99 of about 130 µs per step. On the board, host p99 exceeded the 2,000 µs limit. The code was optimized afterwards. The optimized version passes full CI but has not been timed on the board.
- The two-channel core cannot run on one channel: when a sensor is flagged dead, stuck or missing, the model pauses within the gap limit and resumes in a new segment. A stuck channel cannot be told from a valid one until the declared run length (50 frames, 0.5 s).
- Two input findings stay open by default. A constant DAC still produces ADC noise, so precision reaches its clamp and multiplies the drive; and a touch or a sensor unfreezing after rest gives z near 1e8, because the reference spread is zero. `constant_handling: gap` avoids both by pausing the model while a channel rests; with a two-channel core that pauses everything, so it is opt-in.
- On 40-minute synthetic runs the C3 break search reports a break near 1.2 Hz (the ripple of one Ornstein–Uhlenbeck process per decade), while 400 s runs do not. Any break in real data should be quoted with the control rates at matching length.
- B2's loopback shares one clock with the measurement, so it checks internal consistency only. `B2_response_box/b2_la_compare.py` compares a run with a logic-analyzer capture; no analyzer is available yet.
- No result here has been reviewed by an independent person.

## Citation

Cite this software by version and URL. It has no DOI of its own yet: the DOI below belongs to the APGI v1.2 corpus, the specification that this repository runs ([10.5281/zenodo.25024109](https://doi.org/10.5281/zenodo.25024109)).

```bibtex
@misc{apgi_hardware,
  author = {Pesochin, Dimitry},
  title  = {{APGI} on the {Arduino} {UNO} {Q}: hardware-in-the-loop apps and verification bench},
  year   = {2026},
  url    = {https://github.com/apgiframework/apgi-hardware},
  note   = {Version 1.2.0. Runs the APGI v1.2 specification, doi:10.5281/zenodo.25024109}
}
```

## License

Code and firmware: MIT ([LICENSE](LICENSE)). Documentation text and wiring cards: CC BY 4.0 ([LICENSE-docs.md](LICENSE-docs.md)).
