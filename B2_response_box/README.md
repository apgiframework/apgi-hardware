# B2 · Response box (master plan v2)

## Wiring card RB-1
Four buttons from D4, D7, D11, D12 to GND (internal pull-ups). D6 → 330 Ω → red LED → GND.
Loopback: disconnect the button under test and wire D5 → 1 kΩ → that input. Never let a
button short a driven-high D5 to ground. One input at a time. No SPI device (D11/D12 = SPI2).

## Firmware 2.0 fixes
* Timer-driven trial state machine; `loop()` never blocks.
* D6 on and off edges scheduled in every mode, loopback included; the pulse always finishes
  as scheduled whatever the response does.
* First response latched; a second key within 500 µs is a tie; wrong keys flagged.
* Clock checked before arming; invalid durations rejected with a status. HELLO read-only.
* Every trial answers: `R,id,status,key,rt_us,onset_late_us,early,n_keys,t_on_us,t_off_us,t_loop_us,edges`.

## Steps
```sh
python3 b2_host.py loopback --key 0     # 1,000 trials, 50/250/750 ms balanced (333/334), random order
python3 b2_host.py loopback --key 1     # rewire, then keys 2 and 3: 4,000 trials in all
python3 b2_host.py bounce --key 0       # debounce: one response per chattering press
python3 b2_host.py simul --keys 0,1     # D5 → 1 kΩ to BOTH inputs: every trial must be a tie
python3 b2_host.py summary logs/b2_loopback_X.csv
```
The host logs every trial, host silence included. The summary reports p99 |error| per delay,
maximum, drift and missing events against the proposed target (p99 < 0.5 ms, zero missing).
Then record D6 and each input on the logic analyser, and add an optical onset sensor.

Limits: shared-clock loopback measures internal consistency only; the simulator's timing is
fabricated. `rt` mode with a person needs ethics approval, consent and screening first.
