# A1 · Sensor and model loop (master plan v2)

The STM32 acquires and timestamps; Linux runs APGI through `common/apgi_adapter.py`, which
calls the pinned reference `apgi_ref.core_step` (SSOT v1.2) and nothing else. The old
stand-in model is gone from this app (`common/demo_standin.py`, labelled "not APGI v1.2").

## Wiring card S-1 (power off, USB-C unplugged)

| Signal | Pin | Wiring |
| --- | --- | --- |
| Light (x_e) | A2 | 3.3 V → photoresistor → A2 → 10 kΩ → GND |
| Dial (logged only) | A3 | pot outer legs to 3.3 V and GND, wiper to A3 |
| Touch (x_i) | D2 | module VCC 3.3 V, GND, SIG → D2 |
| Event LED | D6 | D6 → 330 Ω → red LED → GND (keep it out of the photoresistor's view) |

Leave off: HC-SR04, LCD, servo, buzzer. Thermistor on A4 only after BC-8 (`CH:` command).

## Steps

```sh
python3 a1_tests.py --mutations          # on the Mac first: five acceptance tests + mutation suite
# upload apgi_sensor_hub/ (2.0) from the IDE, then on the board after link.sh take:
python3 a1_host.py capture --minutes 10  # raw frames, model disabled
python3 a1_host.py check logs/a1_capture_*.csv          # replay twice: hashes must match
python3 a1_host.py live --minutes 10     # CFG-CORE (default); cover/uncover the photoresistor
python3 a1_host.py check logs/a1_live_X_raw.csv --rows logs/a1_live_X_rows.csv   # live = offline
python3 dfa_monitor.py logs/a1_live_X_rows.csv --column theta_post
```

`--manifest OP-V12` runs the declared operating point. `ENG-1-UNIT` needs `--allow-pending`
and is marked PENDING in every header until approved. `ENG-1-CLOSED` (allostatic feedback on
in a live run) is refused until its values exist, so the master plan's "run live with ENG-1"
step waits for that decision. `--dial-role theta0_at_start` locks θ₀ from the dial for the
session; the default `logged_only` keeps the dial out of the model until you pick its role.

## What changed (master plan table)

* Frames: boot ID, sequence, acquisition µs timestamp, valid mask, overflow count, accepted
  rate; raw 12-bit integers; one write per frame. HELLO is read-only; streaming starts on START.
* Fixed grid: duplicates, backwards or non-finite frames are rejected before any state change;
  gaps up to 0.25 s hold the last valid value (flag `held`); longer gaps, a new boot ID or a
  channel that stays invalid split the segment and restart the state. A 1.5 s gap no longer
  advances 1,000 ms; a 0 ms frame is rejected.
* Draws are indexed by (segment, tick) with Philox, so batching cannot change a run.
* Sensor states per channel per frame (`common/sensor_states.py`); no variance floor anywhere.
* Rows: raw input key, pre/post S and θ, θ_eff, errors, gains, drive per channel, C, V,
  propensity, hazard probability, draw, event, retention, refractory term, clamp flags, deadline
  status; `repr` floats; state and event sha256 at the end. LED edges go to `*_events.csv`.
* Run header: package, reference, firmware, manifest and input-map hashes, OS, Python, draws.

## Tests (`a1_tests.py`)

1. Step bound and equality (0.0487706 at S = θ_eff; strict access false at equality).
2. Fixed-margin null under OP-V12 (0.009471, 0.094710 s⁻¹, 0.046251 at dt 10, 5, 1 ms), plus the
   measured null rate with Gaussian input, reported separately.
3. Retention and reset (S = 0.290165; θ difference = δ_reset·e^(−dt/τθ)).
4. Sign symmetry, same-step propensity independence, NaN/Inf rejection.
5. Full suite: golden vectors (run `make fetch-golden` once, or pass `--golden PATH`; without the file
   this part reports NOT RUN), a 30 s run with prediction learning, allostatic
   feedback and OP-V12 against the independent evaluator `A0_verification_bench/apgi_impl.py`
   (exact event bits, SSOT tolerance), and the ENG-1-UNIT threshold table.
Mutation suite: eight SSOT-prohibited changes to a copy of the reference plus a corrupted
manifest; each must be caught.

## Known limits

* Touch as x_i: a binary input at rest has zero reference spread, so the first touch after a
  quiet spell gives z ≈ 1/ε_stab ≈ 10⁸ (the A0 E8 finding). That is the canonical model's
  behaviour, not a bug to patch here; choose an analogue x_i (thermistor) if you want graded input.
* Raw-UART transport only; the Bridge transport of the master plan is not implemented.
* Tested on the simulator, and CI builds the sketch with the pinned `arduino:zephyr` core. The
  2.0 sketch has not yet run on the board.
