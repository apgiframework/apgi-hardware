# Board checklists

Steps that only a person at a real UNO Q can do. Each run ends with `tools/run_record.py`,
which archives the logs under `runs/` with the commit, board identity, core version and
file hashes. Tick a box only when its log is archived. Simulator output never ticks a box.

## Before any board run

- [ ] Note the Arduino IDE's installed `arduino:zephyr` version (Tools > Board > Boards Manager).
      CI builds with the version pinned in `.github/workflows/check.yml`; if yours differs,
      say so in `--note` when you archive.
- [ ] Upload the sketch for the app. Its HELLO reply now ends in `core=...,zephyr=...,built=...`.
      An IDE build shows `core=unknown`, which is expected; the run record asks for the version.
- [ ] `git status` is clean, or you know what is uncommitted (the run record flags a dirty tree).
- [ ] `sh tools/link.sh status` on the board: note the names printed for lines 37, 38 and 70.
      If line 70 has a name, use it from now on: `export LINK_READY_NAME=<name>`.

## Start gate and router recovery (repeat test for `tools/link.sh`)

Goal: show the raw-UART start gate works the same way every time, across reboots and router
restarts, before raw mode is trusted for data. Use A1's `apgi_sensor_hub` with Startup mode
"Wait for Linux" (the default). Record each line's result in the run note.

- [ ] **10 take/give cycles.** `for i in 1 2 3 4 5 6 7 8 9 10; do sh tools/link.sh take && python3 A1_split_brain_hil/a1_host.py capture --minutes 0.2 && sh tools/link.sh give; done`.
      Every capture starts streaming; after each `give`, App Lab connects.
- [ ] **Held line stays high.** After `take`, wait 10 minutes, then `sh tools/link.sh status`:
      line 70 still output high, holder PID running, and the sketch still streams.
- [ ] **Oneshot comparison.** Repeat the 10-minute hold with `LINK_GPIO_MODE=oneshot` (the 18 Dec
      method). Note whether line 70 stays high without a holder. If it does not, keep `held`.
- [ ] **Reboot while taken.** `take`, then `sudo reboot`. After boot: the router runs, App Lab
      connects, `link.sh status` says "no take state". Then `take` works again.
- [ ] **Router restarted behind our back.** `take`, then `sudo systemctl unmask --runtime arduino-router && sudo systemctl start arduino-router`.
      Expect `take`'s held line to block the router's GPIO claim or the router to fail; note
      which. Then `sh tools/link.sh recover` brings App Lab back.
- [ ] **Host crash, trapped.** `sh tools/run_raw.sh python3 A1_split_brain_hil/a1_host.py live --minutes 5`,
      then Ctrl+C after 30 s, and in a second run `kill -TERM` the run_raw.sh process. Both
      times the router is back and `link.sh status` shows no take state.
- [ ] **Host crash, untrapped.** Same, but `kill -9` the run_raw.sh process. `link.sh status` must
      show the stale take; `link.sh recover` must restore App Lab.
- [ ] **Router stopped before take.** `sudo systemctl stop arduino-router`, then `take` and `give`:
      the router stays stopped (state `router_was=inactive`), units unmasked.
- [ ] Archive: `python3 tools/run_record.py A1 A1_split_brain_hil/logs --since <stamp> --note "link.sh repeat test: <results>"`.

## A0 board run

Wiring card in `A0_verification_bench/README.md`. Power off while wiring.

- [ ] One channel: DAC0 → 1 kΩ → A2 only. `sh tools/run_raw.sh python3 A0_verification_bench/a0_bench.py --only E0`.
      Report shows offset, gain and residuals for channel 0.
- [ ] Both channels: add DAC1 → 1 kΩ → A3. Run E0 again.
- [ ] Full bench: `sh tools/run_raw.sh python3 A0_verification_bench/a0_bench.py` (E0 to E10, 10-min E10).
- [ ] Long transport run: `... a0_bench.py --only E10 --long-minutes 30` (180,000 frames).
- [ ] Archive each report: `python3 tools/run_record.py A0 A0_verification_bench/reports/<stamp> --note "<wiring>"`.
- [ ] Calibration data: E0's offset, gain, residual and noise per channel are in report.json; quote them from the archive.

## A1 board run

Wiring card S-1 in `A1_split_brain_hil/README.md`.

- [ ] Raw capture, model off: `sh tools/run_raw.sh python3 A1_split_brain_hil/a1_host.py capture --minutes 10`.
- [ ] Live run: `sh tools/run_raw.sh python3 A1_split_brain_hil/a1_host.py live --minutes 10`.
- [ ] Replay: run the `Replay check:` command the live run printed. It must report every row matching.
- [ ] Optional flat/rest comparison: repeat the live run with `--constant-handling gap` and replay with the same flag.
- [ ] Archive: `python3 tools/run_record.py A1 A1_split_brain_hil/logs --since <stamp> --note "<wiring, light level>"`.
      The noise-floor calibration (`noise_floor_codes_var`) is in the rows file header.

## B2 board run

Wiring card RB-1 in `B2_response_box/README.md`. Loopback only; no person at the box.

- [ ] Loopback, 1,000 trials per key: `... b2_host.py loopback --key 0`, rewire, keys 1, 2, 3.
- [ ] Bounce: `... b2_host.py bounce --key 0`.
- [ ] Simultaneity: `... b2_host.py simul --keys 0,1`.
- [ ] Summaries: `python3 B2_response_box/b2_host.py summary <log>` for each.
- [ ] When a logic analyser is available: capture D6 and the key input during a loopback run
      and compare (`B2_response_box/README.md`, "Absolute timing with a logic analyser").
- [ ] Archive: `python3 tools/run_record.py B2 B2_response_box/logs --since <stamp> --note "key <n>, <wiring>"`.
