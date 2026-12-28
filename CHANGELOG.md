# Changelog

Versions follow the package, not APGI.

## v1.2.0 (2026-12-28)

First tagged release.

### Documentation and cleanup
- Hardware manual (`docs/APGI-Hardware-manual.md`), wiring diagrams for A0, A1, A3, A5, B2 and
  C5, and an architecture diagram.
- Corrected the A5 run time (about 9 minutes), the A0 and A1 status notes and the citation,
  which had presented the APGI corpus DOI as this software's own.
- `LICENSE` now holds only the MIT text; the CC BY 4.0 notice moved to `LICENSE-docs.md`.
- Removed the unused `common/log_lines.py`, unused imports and unused variables.
- CI actions updated to versions that run on Node.js 24.

### A0 board timing and experimental optimization
- The first physical A0 run passed 71 checks and failed the host timing check: E10 p99 was
  4,331 µs against a 2,000 µs limit. A repeat measured 4,179 µs. The MCU sample clock and
  serial loss checks passed. A paced offline replay associated slow steps with window
  re-summation; it did not prove the cause of the difference in host timing.
- An experimental NumPy reduction retains the 64-step re-summation schedule but changes the
  summation order. It passed the pinned golden vectors, a 20,000-step comparison and simulated
  E4 on the Mac, then full CI with the mutation checks. Physical E10 timing is still required. Do not
  describe the original board run as passing or assume the optimization meets the timing limit.
- The link test checks process state with `ps`, allowing the holder check to run on macOS and Linux.

### D1 gated support agent
- `D1_gated_agent/`: turn-level policy regulator, its hashed policy file, a replay against the
  original draft, and tests with 10 mutations, run by `make check`. An engineering rule inspired by
  APGI, not APGI v1.2.
- Text extractor (`extractor.py`, English rules), `pipeline.py`, a labelling tool and a scorer on
  public messages (`tools/fetch_d1_data.sh`). The distress cue failed both held-out limits (6.8%
  false, 30% found), so unsolicited check-ins are off by default.
- `pick_messages.py` picks messages to label from a Claude or ChatGPT export.
- Terminal agent (`agent.py`): fixed text for safety, support and check-ins; a local
  OpenAI-compatible model answers only the question. The log holds no message text and
  `--replay` reproduces its decisions. Tested against a fake model server, not yet on the board.

### Verification
- One tolerance rule: `common/ssot_tol.py` (SSOT TC-18, |a − ref| ≤ 1e-12 + 1e-9·|ref|) used by
  A0, A1 and the experiments; `tests/test_tolerance_rule.py` fails on any other definition.
- Tightening A0 to that rule exposed a real drift in `apgi_impl`'s streaming window sums on
  E4 (S up to 3.3× outside the bound near zero). Re-summation every 64 steps (was 512) fixes
  it; host p99 per step rises from about 11 µs to 130 µs. 72/72 A0 checks pass on seeds 7,
  11, 23 and 42.
- SSOT golden vectors from apgi-lean, pinned by commit `01e3655b` and sha256
  (`common/golden_pin.json`, `tools/fetch_golden.sh`, `common/golden.py`): all 13 families
  and both 120-step trajectories pass on `apgi_ref` and on A0's implementation. A1's golden
  check now runs instead of "not run".
- CI (`.github/workflows/check.yml`): `make check`, stub syntax check, A0 bench in simulation
  and the runnability check on Python 3.11, 3.12 and 3.13; every sketch built with
  arduino-cli and `arduino:zephyr` pinned at 1.0.0.

### Firmware and provenance
- Every HELLO reply ends in `core=...,zephyr=...,built=...` (`apgi_time.h`); CI builds embed
  the core version and check it is in the binary.
- Log headers add `board_core`, `board_zephyr`, `firmware_built`, `board_serial`,
  `board_model` and `hostname`; the A0 report meta carries the same fields.

### Board tooling
- `tools/link.sh`: start gate held by a background `gpioset -z`, optional lookup by line name
  (`LINK_READY_NAME`), router state saved at `take` and restored at `give`, new `recover`, and
  `status` reports a stale take or a dead holder. `LINK_GPIO_MODE=oneshot` keeps the 18 Dec
  method. Tested against fake system commands (`tests/test_link_sh.py`).
- `tools/run_raw.sh`: runs one host program in raw mode and always gives the UART back.
- `tools/run_record.py`: archives a board run under `runs/` with commit, board identity,
  core version and file hashes.
- `docs/board-checklists.md`: A0, A1 and B2 board runs and the `link.sh` repeat test across
  reboots, router restarts and host crashes.

### Apps
- Flat/rest handling in the acquisition layer: input-map key `constant_handling`
  (`model` default, `gap` opt-in), A1 `--constant-handling`, recorded in headers.
- `RUNNABILITY.md`, generated from `common/runnability.json` and the manifest statuses: what
  runs now, what needs the board, what is pending or blocked. A0 E11–E20 are registered.
- C5 marked excluded from APGI results in every log header and in a new README.
- B2: logic-analyser procedure and `b2_la_compare.py` for absolute timing.
- `reports/sim/2026-12-19_A0_sim_ssot-tolerance/`: archived simulator report for comparison
  with the first board run.

## 2026-12-19: v2 package (PR #1)
- Pinned SSOT v1.2 reference, adapter, manifests, A0 bench, rebuilt A1/A3/A5/B2/C3,
  `link.sh` start gate, LICENSE.
