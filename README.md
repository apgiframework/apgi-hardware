# APGI on the Arduino UNO Q

Hardware-in-the-loop apps, a verification bench and firmware for running the APGI (Allostatic Precision-Gated Ignition) minimal core on an Arduino UNO Q, measured against the APGI Single Source of Truth (SSOT), framework v1.2.

[![Board](https://img.shields.io/badge/Arduino-UNO%20Q-5b6b7f)](https://docs.arduino.cc/hardware/uno-q/)
[![Core](https://img.shields.io/badge/FQBN-arduino%3Azephyr%3Aunoq-5b6b7f)](#reproducibility)
[![Python](https://img.shields.io/badge/Python-3%20(Debian%2013)-5b6b7f)](tools/setup_board.sh)
[![License: MIT](https://img.shields.io/badge/code-MIT-2a5db0)](LICENSE)
[![DOI](https://img.shields.io/badge/Zenodo-10.5281%2Fzenodo.21632263-2a5db0)](https://doi.org/10.5281/zenodo.21632263)

[Specification](https://github.com/apgiframework/apgi-lean/tree/main/specification) · [Quickstart](#quickstart) · [Apps](#apps) · [Verification bench](A0_verification_bench/README.md) · [Archive](https://doi.org/10.5281/zenodo.21632263)

```
 sensors / DAC test signals                      STM32U585 (MCU, Zephyr)
 light · touch · dial · DAC0/DAC1 ─► acquire, timestamp, frame ─► LPUART1
                                                                     │  /dev/ttyHS1, 115200
                                                                     ▼
 QRB2210 (Linux, Debian 13)
 frames.py ─► sensor_states.py ─► ModelGrid ─► TickDraws ─► Adapter ─► RowLog
 (parse)      (classify faults)   (fixed grid,  (Philox,     (apgi_ref    (CSV, repr floats,
                                   gaps, segments) by tick)   core_step)   state hashes)
                                                                     │
                                       event LED · LED matrix ◄──────┘  replay offline = live
```

> A matching run shows that the code on the board computes what the pinned reference computes, from the same measured numbers. It is never evidence that APGI describes the brain. Simulator timing is fabricated and validates nothing about timing.

## What this repository does

APGI is specified in a numbered Single Source of Truth. This repository runs that specification on real hardware without re-implementing it. The STM32 microcontroller only acquires and timestamps; the Linux side runs the model through one path:

- `common/apgi_ref.py` is the pinned SSOT v1.2 reference (`core_state`, `core_step`), byte-identical in every place it appears and pinned by sha256;
- `common/apgi_adapter.py` wraps it and adds no mathematics;
- acquisition, fault classification, the fixed model grid, random draws and logging are separate layers, so any recording replays through identical code and must reproduce the live run hash for hash.

Every run is driven by a parameter manifest. A manifest is either adopted, pending (marked in every log header and needing `--allow-pending`) or refused because the SSOT does not yet define its values. Nothing undefined is filled in silently.

## Status and scope

State as of 2026-12-19, for APGI v1.2.

- **Model path is single.** Every app that reports APGI results calls `apgi_ref.core_step` through the adapter. The old stand-in model survives as `common/demo_standin.py`, labelled "not APGI v1.2", and only C5 still uses it.
- **Board contact:** the A1 acquisition firmware has streamed frames on `/dev/ttyHS1` on a real UNO Q, and its host program has logged them. The rebuilt 2.0 sketches have so far been compiled against a stub only, not yet with the `arduino:zephyr` core and not yet run on the board.
- **Simulator-tested:** A0 passes 72 checks in simulation and catches all three seeded SSOT-prohibited bugs. A1 passes 31 acceptance tests and catches 9 of 9 mutations; its SSOT golden-vector check is not run, because the vector file lives in apgi-lean. A3, A5, B2 and C3 pass their simulator runs.
- **Transport:** every app uses the raw internal UART (`tools/link.sh take`). Bridge, the routine mode in the master plan, is not built yet.
- **Out of scope:** human-participant data. The B2 response box ships with loopback and bounce tests only; `rt` mode with a person needs ethics approval, consent and screening first.
- **One command to check the package (no board needed):** `make check` (package consistency, A0 generator, implementation-vs-reference and mutation tests, A1 acceptance and mutation tests, C3 self-test). `make bench-sim` runs the full A0 bench against its simulated MCU.

## Quickstart

```bash
git clone https://github.com/apgiframework/apgi-hardware && cd apgi-hardware

# Laptop, no board (Python 3 with numpy and scipy; the A0 generator test also needs g++)
make check                            # every board-free test
make bench-sim                        # A0 bench, 72 checks, simulated MCU

# Laptop, no board: run any host program against the line-protocol simulator
python3 tools/sim_mcu.py hub          # prints a pseudo-terminal path; pass it with --port
```

On the board:

```bash
# Mac: upload the app's sketch with Arduino IDE 2 (board "Arduino UNO Q", FQBN arduino:zephyr:unoq)
scp -r apgi-hardware arduino@<hostname>.local:~/
ssh arduino@<hostname>.local
cd ~/apgi-hardware && sh tools/setup_board.sh    # once: pyserial, numpy, scipy, matplotlib
sh tools/link.sh take                            # stop arduino-router, free /dev/ttyHS1, release the MCU start gate
cd A1_split_brain_hil && python3 a1_host.py live --minutes 10
sh ../tools/link.sh give                         # hand the UART back: App Lab works again
```

`link.sh take` matters because stopping `arduino-router` resets the MCU and holds the "Linux ready" line low; with the default startup mode ("Wait for Linux") the sketch never starts until that line is raised again. `take` raises it (gpiochip1 line 70) after stopping the router, and `sh tools/link.sh status` shows who holds the UART and the state of that line. The line is set with `gpioset -t0`, which worked on the board on 18 Dec 2026, but the Debian man page does not promise the line keeps its state after gpioset exits; a held line (`gpioset -z`), lookup by line name and restoring the router's earlier state are still to do.

## Apps

| Folder | App | MCU sketch | Linux program | State |
| --- | --- | --- | --- | --- |
| `A0_verification_bench/` | Two-channel verification bench | `apgi_bench` | `a0_bench.py` | v1, simulator-tested |
| `A1_split_brain_hil/` | Sensor and model loop | `apgi_sensor_hub` 2.0 | `a1_host.py`, `a1_tests.py`, `dfa_monitor.py` | v2 |
| `A3_ignition_viz/` | Ignition display on the LED matrix | `apgi_ignition_viz` 2.0 | A1's `a1_host.py --display`, `a3_latency.py` | v2 |
| `A5_precision_array/` | Precision array, fault-first | A1's `apgi_sensor_hub` 2.0 | `a5_host.py` | v2 |
| `B2_response_box/` | Response box timing | `apgi_response_box` 2.0 | `b2_host.py` | v2 |
| `C3_one_over_f/` | Spectral (1/f) control | `apgi_one_over_f` 2.0 | `c3_record.py`, `c3_analyze.py`, `c3_controls.py` | v2 |
| `C5_thermal_homeostat/` | Thermal control | `apgi_homeostat` | `c5_host.py` | v1, not rebuilt (stand-in model) |

Each folder has its own README with its wiring card, run steps and exit conditions. All MCU I/O is 3.3 V; 5 V parts (HC-SR04 echo, LCD backpack pull-ups, relay, servo) stay disconnected until the app's README says how to translate them.

**A0, the verification bench,** is where to start. The STM32 plays seeded test signals on its two 12-bit DACs and reads them back through its own ADC (DAC0 → 1 kΩ → A2, DAC1 → 1 kΩ → A3). The Linux side feeds the measured values, sample by sample, to the implementation under test and to the float64 reference, and compares every state variable at every sample. A second reference run on the commanded DAC codes separates analogue error from mathematical error.

## Manifests

| Manifest | Status |
| --- | --- |
| `CFG-CORE` | Default for every app; SSOT defaults. |
| `OP-V12` | Declared operating point (θ₀ 0.62, γ 7.5, r_max 10). |
| `ENG-1-UNIT` | Proposed preset, pending approval; needs `--allow-pending` and is marked in every header. |
| `CFG-CORE-R` | Refused: the SSOT gives no δ_ref value yet. |
| `ENG-1-CLOSED`, `ENG-1-ABLATIONS`, `ENG-1-STRESS` | Refused: not defined until the recovery tests. |
| `INPUT-S1`, `INPUT-HY1` | Input maps: channel sources, scale, dial role, gap limit. |

Each file carries the sha256 of its merged parameters, so an edited or corrupted manifest is refused. After a deliberate change, run `python3 common/manifest.py --rehash`.

## Reproducibility

- **Board:** Arduino UNO Q (Qualcomm Dragonwing QRB2210 running Debian 13, STM32U585 running Zephyr), sketches built for `arduino:zephyr:unoq` with Arduino IDE 2.
- **Pinned reference:** `common/apgi_ref.py`, sha256 `3bf6e598875616db4ce71a09da97406522479b32b5eede53c41784450f842f91`. `tests/test_common.py` fails if any copy differs from the pin.
- **Shared firmware:** `apgi_hub.h` and `apgi_time.h` are identical in every sketch folder that uses them; the consistency test checks this.
- **Logs:** one timestamped CSV per run in each app's `logs/`, with manifest, parameter hash, seed, boot ID and firmware version in `# key=value` header lines. Floats are written with `repr`, so replays compare exactly.
- **Random draws:** Philox, indexed by segment and tick, so a replay draws the same numbers whatever the frame timing.
- **Frame protocol:** boot ID, sequence number, acquisition timestamp in µs, valid mask, overflow count and raw 12-bit integers, one write per frame. `HELLO` is read-only; streaming starts only on `START`. The full protocol is in `common/frames.py`.

## Repository map

| Path | Contents |
| --- | --- |
| `common/` | Pinned reference, adapter, frame parser, sensor-state table, manifests, DFA, log helpers, the labelled stand-in. |
| `common/manifests/` | Parameter manifests and input maps, each with its parameter hash. |
| `A0_` … `C5_` | One folder per app: sketch, host program, tests and a README with its wiring card. |
| `tests/` | Package consistency checks that need no board. |
| `tools/` | `setup_board.sh`, `link.sh` (UART ownership), `sim_mcu.py` (line-protocol simulator), `clean_project.py` (safe cleanup), `link_test/` (UART smoke-test sketch). |

## Cleanup

- `make clean-preview` previews disposable cache and temporary-file cleanup.
- `make clean` prompts before removing those files.
- Add `ARGS="--generated"` to also remove generated C3/DFA images, or
  `ARGS="--delete-logs"` to delete recorded app logs. Logs are preserved by
  default because they contain run data.

## How this relates to the other APGI repositories

- **[apgi-lean](https://github.com/apgiframework/apgi-lean):** the machine-readable registry, the Lean proofs and the verification routines for the SSOT. Its tolerance rule (TC-18) and golden vectors are the targets the bench here is moving to.
- **[apgi-implementation](https://github.com/apgiframework/apgi-implementation):** the reference implementation of the v1.2 core.
- **[apgi-framework](https://github.com/apgiframework/apgi-framework):** the companion code for the four APGI papers.
- **[apgi-validation](https://github.com/apgiframework/apgi-validation):** the application layer and its analysis code.
- **apgi-hardware (this repository):** acquisition firmware, hardware-in-the-loop apps and the on-board verification bench.

## Validation and limitations

- A0 compares implementation and reference at an absolute and relative tolerance of 1e-9. The SSOT tolerance (1e-12 absolute plus 1e-9 relative, TC-18) is not yet applied, and the golden vectors have not been run against this package.
- The two-channel core cannot run on one channel: when a sensor is flagged dead, stuck or missing, the model pauses within the gap limit and resumes in a new segment. A stuck channel cannot be told from a valid one until the declared run length (50 frames, 0.5 s).
- Two input findings stay open. A constant DAC still produces ADC noise, so precision reaches its clamp and multiplies the drive; and a touch or a sensor unfreezing after rest gives z near 1e8, because the reference spread is zero.
- On 40-minute synthetic runs the C3 break search reports a break near 1.2 Hz (the ripple of one Ornstein–Uhlenbeck process per decade), while 400 s runs do not. Any break in real data should be quoted with the control rates at matching length.
- B2's loopback shares one clock with the measurement, so it checks internal consistency only; an external logic analyser is needed for absolute timing.
- No result here has been reviewed by an independent person.

## Citation

Cite the APGI release that this repository runs. Until the v1.2 record is published, use the all-versions Zenodo DOI:

```bibtex
@misc{apgi_hardware,
  author = {Pesochin, Dimitry},
  title  = {{APGI} on the {Arduino} {UNO} {Q}: hardware-in-the-loop apps and verification bench},
  year   = {2026},
  doi    = {10.5281/zenodo.21632263},
  url    = {https://github.com/apgiframework/apgi-hardware}
}
```

## License

Code and firmware: MIT (`LICENSE`). Documentation text and wiring cards: CC BY 4.0.
