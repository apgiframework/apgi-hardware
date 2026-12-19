# A5 · Precision array, fault-first (master plan v2)

Proves that dead, stuck and missing channels cannot dominate before any extra sensor is
added. No variance floor: the old `a5_host.py` let a variance fall to 10⁻⁶, which gave a
static channel precision 1,000,000 and the light channel 0.000139% of the drive.

## Wiring card HY-1

| Connection | Role |
| --- | --- |
| A0 (DAC0) → 1 kΩ → A2 | x_e, controlled error stream (seeded noise of known SD) |
| 3.3 V → photoresistor → A3 → 10 kΩ → GND | x_i |
| D6 → 330 Ω → red LED → GND | event LED |

Nothing on A1 (DAC1) and nothing else on A0–A5. Firmware: A1's `apgi_sensor_hub` 2.0.

## Run

```sh
python3 a5_host.py run            # about 16 minutes; follow the prompts (wave a hand over the LDR once)
python3 a5_host.py report logs/a5_X_rows.csv
```

Phases: calibration, noise SD 1 / 0.5 / 2 (precision must track 1/SD², ±10%), noisy-channel
switch and recovery, a healthy constant channel (may reach the precision clamp; occupancy is
reported), then injected faults on A2 with repair: dead (reads 0), stuck (frozen value),
missing (valid bit clear). Faults are injected in the MCU, so the host meets them only as frames.

Each fault must be classified by the sensor-state table, never reach the model as a fresh
value once flagged, lose its influence (the CFG-CORE model pauses within the 0.25 s gap limit,
because the two-channel core cannot run on one channel), and resume in a new segment after
repair, with the recovery time reported. A stuck channel is indistinguishable from a valid
one until the declared run length (50 frames, 0.5 s); the report prints that window.

A suspected-frozen A2 gets an electrical diagnostic (DAC0 +400 codes for 200 ms); the LDR has
no electrical stimulus, so you are prompted to change its light.

Not here: touch, vibration and distance. CFG-CORE has two channels; a five-way
precision-normalised sum is a separate fusion extension that needs its own manifest and
definition first. The HC-SR04 stays off until its Echo line has a rated level translator.
