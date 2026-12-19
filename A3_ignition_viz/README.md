# A3 · Lean ignition display (master plan v2)

A3 shows A1's logged state; it runs no model. `apgi_ignition_viz/` is the A1 acquisition
firmware (`apgi_hub.h`, identical file) built with the 8 × 13 matrix renderer.

* Matrix: signed margin S − θ_eff against a centre line (rows 0–3 above, 4–7 below; 0.5 AU
  fills four rows), 13 columns of history, one column per snapshot.
* D6 → 330 Ω → red LED flashes 120 ms per model event; the MCU reports the measured edge.
* HELLO returns firmware, boot ID and the output map and changes nothing.
* Removed from version 1: the standalone APGI loop, LCD, servo (and its busy-wait), buzzer,
  seven-segment. The LCD returns only after its pull-ups are verified at 3.3 V or translated.

Wiring card: S-1 (as A1). Keep D6 out of the photoresistor's view (a paper shield works).

```sh
# upload apgi_ignition_viz/ (2.0), then on the board:
cd ../A1_split_brain_hil
python3 a1_host.py live --display --display-hz 15 --minutes 10      # display ON
python3 a1_host.py live --minutes 10                                 # display OFF, same conditions
python3 ../A3_ignition_viz/a3_latency.py logs/a1_live_ON_events.csv \
        --raw-on logs/a1_live_ON_raw.csv --raw-off logs/a1_live_OFF_raw.csv
```

`a3_latency.py` reports model event → D6 edge on the MCU clock (median, p99, maximum) and
compares the frame-interval distributions with the display on and off. The exit condition
also needs the same delay on a logic analyser; the script says so.

Dial: A1 and the old A3 gave the pot different roles. The default is `logged_only` until you
choose θ₀ (`--dial-role theta0_at_start`, locked for the session) or somatic gain (which has
no slot in `apgi_ref.core_step`, so it would need an SSOT decision first).
Decay fits: only on noise-free intervals without new events; with allostatic feedback on, a
free exponential fit across events is invalid.
