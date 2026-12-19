# C3 · Spectral control (master plan v2)

The generator's weights encode the target exponent, so it is a positive control for the
analysis, not evidence for APGI.

```sh
python3 c3_selftest.py                  # estimators and the generator algorithm, offline
python3 c3_controls.py --seeds 20       # break-search controls and false-break rate, offline
python3 c3_record.py --alpha 0.9 --minutes 40          # board: HELLO logged, then START
python3 c3_analyze.py logs/c3_X.csv
python3 c3_analyze.py ../A1_split_brain_hil/logs/a1_live_X_rows.csv --column theta_post
python3 c3_analyze.py ... --column S_post   # and B, x_e: each separately, never pooled
python3 c3_analyze.py --h8 run1.csv run2.csv --column theta_post --empirical
```

* Firmware 2.0: HELLO is read-only (it restarted the generator before); ALPHA/SEED only
  while stopped; the generator starts only on START; lines carry a sequence number.
* Legacy check kept: DFA 0.5–50 s and PSD slope 0.01–2 Hz (it omits the 3.2 Hz crossover).
* Break search 0.2–15 Hz: single slope, broken slope and broad knee compared on held-out
  quarters of the recording. A break counts only if "broken" beats both others by 5%.
* Controls (20 seeds × 400 s, offline, 19 Dec): known break 20/20 detected (median 3.15 Hz);
  no-break surrogates 0/20; shuffled 0/20; single leaky process 0/20 (the knee wins).
* SSOT H8: two qualifying datasets ≥ 400 s, α 0.85–0.95; fail on α < 0.70 in two datasets or
  no crossover. Synthetic recordings never qualify.

Finding: on 40-minute generator runs the rule reports a "break" near 1.2 Hz (the ripple of one
OU process per decade), while 400 s runs do not. Long synthetic runs therefore test the rule's
sensitivity, and any real-data break should be quoted with the control rates at matching length.
