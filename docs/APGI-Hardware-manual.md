# APGI Hardware Manual

Build instructions, wiring diagrams and checks for every APGI (Allostatic Precision-Gated Ignition) app on the Arduino UNO Q.

**Contents**

- [Build order](#build-order)
- [Before wiring anything](#before-wiring-anything)
- [Set-up and the shared routine](#set-up-and-the-shared-routine)
- [A0: Verification bench](#a0-verification-bench)
- [A1: Sensor and model loop](#a1-sensor-and-model-loop)
- [A3: Ignition display](#a3-ignition-display)
- [A5: Precision array](#a5-precision-array)
- [B2: Response box](#b2-response-box)
- [C3: Spectral control](#c3-spectral-control)
- [C5: Thermal homeostat](#c5-thermal-homeostat)
- [D1: Gated support agent](#d1-gated-support-agent)
- [Troubleshooting](#troubleshooting)

One UNO Q and the starter kit listed below cover the wiring of every APGI app. Five apps can be wired and run today (A0, A1, A3, A5, B2), two need no wiring (C3, D1), and C5 must stay in the simulator because its heater safeguards are unfinished.

## Build order

Start with A1, because A3 reuses the same circuit. C3 and D1 can be done at any point.

| Order | App | What it does | Change from the previous step | Status on 27 December 2026 |
| --- | --- | --- | --- | --- |
| 1 | **A1** Sensor and model loop | Reads light, touch and a dial, runs the APGI model, logs everything | Remove the A0 resistors if fitted, wire the A1 sheet | Sketch uploaded to a board; no wired capture recorded yet |
| 2 | **A3** Ignition display | Shows A1’s model state on the built-in LED matrix | Same wires plus a paper shield; new sketch | Tested in simulation only |
| 3 | **A5** Precision array | Checks that dead, stuck and missing channels cannot dominate | Rewire; upload A1’s sketch again | Tested in simulation only |
| 4 | **A0** Verification bench | Plays test signals and compares two versions of the model | Rewire; new sketch | 71 of 72 checks passed on a real board; E10 host timing failed, and the optimized code has not been timed there |
| 5 | **B2** Response box | Times button presses, tested without a person | Rewire; new sketch | Tested in simulation only |
| Any | **C3** Spectral control | Generates a known 1/f signal and analyses it | New sketch, no wires | Tested in simulation only |
| Any | **D1** Support agent | Chooses the tone of a chat reply | No sketch, no wires | Software tests pass; no board run yet |
| Later | **C5** Thermal homeostat | Fan and heater control | **Do not power it** | Simulator only |

The wiring sheets were checked by script against the pins in each sketch. Except for A0’s circuit, no layout here has a recorded run on a real breadboard yet.

### Parts the apps use

| Part | Reference kit quantity | Needed by |
| --- | --- | --- |
| Arduino UNO Q, 4 GB RAM, 32 GB storage | 1 | Every board app |
| MB-102 breadboard, 830 points | 1 | A0, A1, A3, A5, B2, C5 |
| Jumper wires, pin to pin | about 65 | A0 (4), A1 and A3 (about 9), A5 (8), B2 (5, then 11), C5 (19) |
| Rainbow ribbon wires, pin to socket | 40 | A1, A3 (3 for the touch module) |
| Photoresistor | 1, confirm | A1, A3, A5 |
| Touch module, TTP223 | 1 | A1, A3 |
| Potentiometer, 10 kΩ or 50 kΩ | 3 | A1, A3 (1); either value works |
| Red LED, 5 mm | several, in a mixed bag of about 20 | A1, A3, A5, B2 (1) |
| Resistor, 330 Ω | strip of 10 | A1, A3, A5, B2 (1); C5 (2) |
| Resistor, 10 kΩ | strip of 10 | A1, A3, A5, C5 (1) |
| Resistor, 1 kΩ | strip of 10, confirm | A0 (2), A5 (1), B2 (2) |
| Pushbutton, 12 mm, with cap | 4 | B2 (4) |
| L293D motor driver chip | 1, read the marking | C5 |
| DC motor and 4-blade fan | 1 each | C5 |
| Thermistor | 1, confirm | C5; the sketch assumes 10 kΩ at 25 °C, beta 3950 |

A computer with Arduino IDE 2 and a USB-C data cable are also required. The commands were written for macOS. The simulator needs macOS or Linux. A3 needs a folded piece of paper, and C5 would need tape.

## Before wiring anything

### Safety rules

1. **Wire with the power off.** Run `sudo poweroff` on the board, wait about 30 seconds, then unplug USB-C. The board starts again by itself when it is plugged in.
2. **Never put more than 3.3 V on a signal pin.** A0 and A1 are not 5 V-tolerant at all, D3 tolerates only 3.6 V, and no pin is 5 V-tolerant while it reads an analog signal ([Arduino datasheet](https://docs.arduino.cc/resources/datasheets/ABX00162-ABX00173-datasheet.pdf)).
3. **Use the pin marked 3.3V.** The 5V pin is right next to it. Only C5 uses 5V, and C5 stays unpowered.
4. **Build one app at a time.** The apps reuse the same pins, and the reference kit has one photoresistor.
5. **Match the sketch to the wiring.** Uploading one app’s sketch replaces the last one. Each sketch drives different pins as outputs, so the wrong pairing can short one of them.
6. **Leave the HC-SR04, LCD, servo, relay and buzzers off the board.** No current app needs them.

### Identify the parts

| Part | How to recognise it |
| --- | --- |
| 330 Ω resistor | Bands: orange, orange, black, black, brown |
| 1 kΩ resistor | Bands: brown, black, black, **brown**, brown |
| 10 kΩ resistor | Bands: brown, black, black, **red**, brown |
| 220 Ω resistor | Bands: red, red, black, black, brown |
| Photoresistor | Flat face with a wavy track, two legs, fits either way round |
| Thermistor | Tiny black bead, two thin legs |
| Red LED | Long leg is positive and goes to the resistor side |
| Touch module | Pins read SIG, VCC, GND, in that order |
| L293D | Printed L293D; the notch marks the pin 1 end |

No 1 kΩ resistors? Three 330 Ω in a chain (990 Ω) replace each one.

### Read a breadboard hole

A hole such as **10e** means row 10, column e. Holes a to e in one numbered row are joined, and so are f to j. The centre gap separates the two halves. On many MB-102 boards the long + and − rails are split halfway, so bridge the halves with a jumper if one end looks dead.

The sheets group the board’s pins for clarity, not in their physical order. Follow the printed pin names.

Ignore the “PDF page” notes on the sheets: they point to a private parts inventory that is not in this repository. Use the parts tables above instead.

## Set-up and the shared routine

The commands assume a copy of the repository in `~/apgi-hardware` on both the computer and the board. Replace `BOARD` with the board’s own network name.

### Once only

1. In Arduino IDE 2, open **Boards Manager**, search for “UNO Q” and install Arduino’s Zephyr core (`arduino:zephyr`).
2. Download the code to the computer, then copy it to the board:

```sh
git clone https://github.com/apgiframework/apgi-hardware.git ~/apgi-hardware
scp -r ~/apgi-hardware arduino@BOARD.local:~/
```

3. Install the Python packages on the board:

```sh
ssh arduino@BOARD.local
cd ~/apgi-hardware
sh tools/setup_board.sh
```

4. To update an existing copy later, run this on the computer, and on the board if its copy is a git clone:

```sh
cd ~/apgi-hardware && git pull
```

The set-up script installs the Python packages. It should print `APGI apps: Python packages OK`.

### Every app

1. **Upload while the old wiring is off.** Remove the old circuit with the power off, plug the board into the computer, open the app’s `.ino` file, choose **Arduino UNO Q**, then click Upload.
2. **Power off.** Run `sudo poweroff`, wait about 30 seconds and unplug USB-C.
3. **Wire** from the app’s sheet. Check every line of its “Every connection” table, and check that nothing joins 3.3V to GND.
4. **Power on**, wait about a minute, then run `ssh arduino@BOARD.local`.
5. **Go to the app’s folder and run it through `run_raw.sh`.** That script frees the link between the two processors and gives it back afterwards, even after Ctrl+C.
6. **Archive the run** from the main folder:

```sh
cd ~/apgi-hardware
python3 tools/run_record.py A1 A1_split_brain_hil/logs --since 20261227_1000 --note "wiring and conditions"
```

Replace the app, folder and start time with those of the actual run. Logs go into a `logs` folder inside the folder the command runs from, so always change into the app’s folder first. Some commands also run on the computer, from the same folder in its copy.

## A0: Verification bench

A0 plays known signals out of two pins, reads them back, and checks that two versions of the APGI model agree on every sample.

**Parts:** 2 × 1 kΩ, breadboard, 4 jumper wires.\
**Sketch:** `A0_verification_bench/apgi_bench/apgi_bench.ino`

### Wire it

![A0 wiring sheet: parts, breadboard layout and every connection](a0-wiring.png)

1. Power off. Remove everything from pins A0 to A3.
2. Put the first 1 kΩ in 5c and 9c. Run A0 to 5e and A2 to 9e.
3. Put the second 1 kΩ in 21c and 25c. Run A1 to 21e and A3 to 25e.
4. Leave 3.3V, 5V and GND unconnected. A0 needs none of them.

### Run it

1. Calibrate first:

```sh
cd ~/apgi-hardware/A0_verification_bench
sh ../tools/run_raw.sh python3 a0_bench.py --only E0
```

2. If E0 passes on both channels, run the timing test. It takes about 10 minutes and repeats E0 first:

```sh
sh ../tools/run_raw.sh python3 a0_bench.py --only E10
```

3. For the full bench, about 26 minutes, leave out `--only`:

```sh
sh ../tools/run_raw.sh python3 a0_bench.py
```

### Check it

- E0 passes when gain is 0.9 to 1.1, offset is at most 100 codes and crosstalk is at most 1%. If it fails, look for a loose or swapped wire.
- E10 passes when 99% of host steps finish in under 2 ms. The reference board measured 4.33 ms, then 4.18 ms, so it failed. The code was optimized afterwards. The optimized version passes in simulation, which says nothing about real timing, and has not been timed on the board.
- The report is in `reports/<date_time>/report.md`.

**Limits:** tests E11 to E18 and E20 are not built. E19 runs in software only. A pass shows that the code matches the reference model, not that APGI describes the brain.

## A1: Sensor and model loop

A1 reads light, touch and a dial 100 times a second, runs the APGI model on the Linux side, and logs enough to replay the run exactly.

**Parts:** photoresistor, 10 kΩ, potentiometer, touch module, red LED, 330 Ω, breadboard, about 9 jumper wires, 3 ribbon wires.\
**Sketch:** `A1_split_brain_hil/apgi_sensor_hub/apgi_sensor_hub.ino`

### Wire it

![A1 wiring sheet: parts, breadboard layout and every connection](a1-wiring.png)

1. Power off. Remove both A0 resistors and their wires, if fitted.
2. **Power rails:** 3.3V to the + rail, GND to the − rail.
3. **Light:** photoresistor legs in 5d and 10d. Jumper from 5a to the + rail. 10 kΩ from 10a to the − rail. A2 to 10e.
4. **Dial:** potentiometer legs in 18c, 20c and 22c. Jumper 18a to the + rail and 22a to the − rail. A3 to 20b. If the legs are spaced differently, use any three separate rows between 14 and 26.
5. **LED:** 330 Ω from 30c to 34c. LED long leg in row 34, short leg in row 35. D6 to 30b. A second GND pin to 35b.
6. **Touch:** with ribbon wires, SIG to D2, VCC to the + rail and GND to the − rail.
7. Point the LED away from the photoresistor.

### Run it

1. Record one minute with the model off. During that minute, cover the photoresistor for 5 seconds, turn the dial from end to end, and tap the touch pad a few times.

```sh
cd ~/apgi-hardware/A1_split_brain_hil
sh ../tools/run_raw.sh python3 a1_host.py capture --minutes 1
```

2. Print the range of each sensor. Replace the file name with the one the capture printed:

```sh
awk -F, '$2=="D"{for(i=9;i<=13;i++){if(!n||$i<lo[i])lo[i]=$i;if(!n||$i>hi[i])hi[i]=$i}n++}END{print n" frames; light "lo[9]"-"hi[9]"; dial "lo[10]"-"hi[10]"; touch "lo[13]"-"hi[13]}' logs/a1_capture_DATE_TIME.csv
```

3. When the sensors look right, run the model for 10 minutes. Keep everything still for the first 5 seconds.

```sh
sh ../tools/run_raw.sh python3 a1_host.py live --minutes 10
```

4. Copy and run the `Replay check:` command that the live run prints.

### Check it

| Reading | Expected | If not |
| --- | --- | --- |
| Frames in one minute | About 6,000 | See Troubleshooting |
| Light | Drops when covered, rises in bright light | Stuck near 0 or 4095: check the 10 kΩ and row 10. No change: the part may not be a photoresistor |
| Dial | From near 0 to near 4095 | Check the centre leg goes to A3 |
| Touch | 0 to 1 | Check the SIG, VCC, GND order |
| Red LED | Dark in capture, flashes on model events in the live run | Turn the LED round |
| Replay check | PASS, every row matches | Keep both files and report the mismatch |

**Limit:** the touch pad gives only 0 or 1. After a quiet spell its reference spread is zero, so the first touch produces a standardised value near 100 million. That is how the reference model behaves, not a wiring fault.

## A3: Ignition display

A3 draws A1’s model state on the LED matrix built into the UNO Q and flashes the red LED on each model event. The separate LCD and 7-segment displays are not used.

**Parts:** the A1 circuit, plus a folded piece of paper.\
**Sketch:** `A3_ignition_viz/apgi_ignition_viz/apgi_ignition_viz.ino`

### Wire it

![A3 wiring sheet: parts, breadboard layout and every connection](a3-wiring.png)

1. If A1 is still wired, change no wires. Otherwise follow A1’s wiring steps.
2. Stand the folded paper across row 26, between the LED and the photoresistor.
3. Upload the A3 sketch.

### Run it

1. Run 10 minutes with the display on. Note the date and time in the file names it prints.

```sh
cd ~/apgi-hardware/A1_split_brain_hil
sh ../tools/run_raw.sh python3 a1_host.py live --display --display-hz 15 --minutes 10
```

2. Run 10 minutes with the display off, in the same light:

```sh
sh ../tools/run_raw.sh python3 a1_host.py live --minutes 10
```

3. Compare the two. Replace ON and OFF with the two date-and-time stamps:

```sh
python3 ../A3_ignition_viz/a3_latency.py logs/a1_live_ON_events.csv --raw-on logs/a1_live_ON_raw.csv --raw-off logs/a1_live_OFF_raw.csv
```

### Check it

- The matrix scrolls 13 columns of history. Lights above the centre line mean the signal is over the model’s threshold; lights below mean it is under.
- The red LED flashes for 120 ms on each event.
- The comparison prints the event-to-LED delay and shows whether the display disturbs the sensor timing.

**Limit:** the delay is measured by the board’s own clock. An independent figure needs a logic analyser or a photodiode set-up.

## A5: Precision array

A5 feeds the model one controlled signal and one real light signal, then breaks the controlled channel on purpose to see whether the model handles it.

**Parts:** photoresistor, 1 kΩ, 10 kΩ, 330 Ω, red LED, breadboard, 8 jumper wires.\
**Sketch:** A1’s `A1_split_brain_hil/apgi_sensor_hub/apgi_sensor_hub.ino`. Upload it again if A3’s sketch is on the board.

### Wire it

![A5 wiring sheet: parts, breadboard layout and every connection](a5-wiring.png)

1. Power off. Remove the dial, the touch module and the old A2 and A3 wires.
2. **Power rails:** 3.3V to the + rail, GND to the − rail.
3. **Light:** photoresistor legs in 5d and 10d. Jumper from 5a to the + rail. 10 kΩ from 10a to the − rail. **A3** to 10e, not A2 as in A1.
4. **Test signal:** 1 kΩ from 18c to 22c. A0 to 18e. A2 to 22e.
5. **LED:** 330 Ω from 30c to 34c. LED long leg in 34d, short leg in 35d. D6 to 30b. A second GND pin to 35b.
6. Leave A1, A4 and A5 empty.

### Run it

1. Start the run and stay with it for about 9 minutes:

```sh
cd ~/apgi-hardware/A5_precision_array
sh ../tools/run_raw.sh python3 a5_host.py run
```

2. Keep the photoresistor undisturbed until the screen shows the prompt that begins `NOW wave`. Wave a hand slowly over it for that whole minute, then stop when prompted.
3. If it reports a frozen light sensor, cover and uncover the photoresistor.
4. To print the results again later:

```sh
python3 a5_host.py report logs/a5_DATE_TIME_rows.csv
```

### Check it

- The report lists PASS or FAIL for each check and a count at the end.
- Precision should follow the noise: a noise level half as large should give about four times the precision, within 10%.
- Each fault (dead, stuck, missing) should be flagged, lose its influence, and recover after repair.
- If only “switching the noisy channel” fails, the light did not vary enough. Run it again and wave closer to the photoresistor. This check always needs a hand, so it fails in the simulator.

**Limits:** a stuck channel looks valid for its first 0.5 seconds, because the software needs 50 equal readings to call it stuck. This is a two-channel test, not a five-sensor one.

## B2: Response box

B2 lights an LED and times the button press that follows. Build the loopback set-up first: the board presses its own keys, so no person is involved.

**Parts:** 330 Ω, 2 × 1 kΩ, red LED, breadboard, 5 jumper wires for set-up 1. Set-up 2 uses 4 pushbuttons, the 330 Ω, the LED and 11 jumper wires.\
**Sketch:** `B2_response_box/apgi_response_box/apgi_response_box.ino`

### Wire set-up 1: loopback

![B2 loopback wiring sheet: parts, breadboard layout and every connection](b2-loopback-wiring.png)

1. Power off. Disconnect all four buttons.
2. 1 kΩ from 5c to 9c. D5 to 5e.
3. Connect the key under test to 9e: D4 is key 0, D7 is key 1, D11 is key 2, D12 is key 3. Start with D4.
4. **LED:** 330 Ω from 30c to 34c. LED long leg in 34d, short leg in 35d. D6 to 30b. GND to 35b.
5. Connect nothing to 3.3V or 5V.

### Run set-up 1

1. Test key 0 with 1,000 trials, about 25 minutes:

```sh
cd ~/apgi-hardware/B2_response_box
sh ../tools/run_raw.sh python3 b2_host.py loopback --key 0
```

2. Run the bounce test, about 5 minutes:

```sh
sh ../tools/run_raw.sh python3 b2_host.py bounce --key 0
```

3. Power off, move the wire from D4 to D7, power on, and repeat step 1 with `--key 1`. Do the same for D11 (`--key 2`) and D12 (`--key 3`).
4. For the two-key test, power off. Put D4 back in 9e, add the second 1 kΩ from 5a to 15a, and run D7 to 15e. Then run:

```sh
sh ../tools/run_raw.sh python3 b2_host.py simul --keys 0,1
```

### Check set-up 1

| Test | Pass |
| --- | --- |
| Loopback | Summary says `MET`: 99% of errors under 0.5 ms, no missing trials |
| Bounce | Exactly one accepted response in every trial |
| Two keys | Every trial flagged as a tie |

### Wire set-up 2: four buttons

![B2 four-button wiring sheet: parts, breadboard layout and every connection](b2-buttons-wiring.png)

1. Power off. **Remove the D5 wire and both 1 kΩ resistors.** D5 sits at 3.3 V, so a button must never join it to GND.
2. Use both halves of the breadboard, with row 1 on the left and column j at the top. GND goes to the − rail beside column a.
3. Press each button in across the centre gap:

| Key | Button legs | Signal wire | Ground wire |
| --- | --- | --- | --- |
| 0 | 3g, 5g, 3d, 5d | D4 to 3j | 5a to − rail |
| 1 | 10g, 12g, 10d, 12d | D7 to 10j | 12a to − rail |
| 2 | 17g, 19g, 17d, 19d | D11 to 17j | 19a to − rail |
| 3 | 24g, 26g, 24d, 26d | D12 to 24j | 26a to − rail |

4. **LED:** 330 Ω from 28b to 32b. LED long leg in 32e, short leg in 33e. Jumper 33a to the − rail. D6 to 28a.
5. The buttons need no resistors.

**Stop here for now.** The only command that uses the buttons is `rt`, which times a person. It needs ethics approval, consent and screening first.

**Limit:** loopback uses one clock for both the signal and the measurement, so it shows that the box agrees with itself. Absolute timing needs a logic analyser.

## C3: Spectral control

C3 makes the board generate a signal with a known 1/f pattern, then checks that the analysis recovers it. It has no wiring diagram because it needs no wires.

**Parts:** the UNO Q only.\
**Sketch:** `C3_one_over_f/apgi_one_over_f/apgi_one_over_f.ino`

### Run it

1. Power off and remove any circuit from A0, because this sketch also sends its signal out of A0.
2. Upload the sketch.
3. Test the analysis on its own. This step needs no sketch and also runs on the computer:

```sh
cd ~/apgi-hardware/C3_one_over_f
python3 c3_selftest.py
```

4. Record 40 minutes from the board, then analyse the file it names:

```sh
sh ../tools/run_raw.sh python3 c3_record.py --alpha 0.9 --minutes 40
python3 c3_analyze.py logs/c3_DATE_TIME.csv
```

### Check it

- The recording reports 0 sequence gaps.
- `alpha_DFA` comes out close to the requested 0.9. The self-test gives 0.899.
- On 40-minute recordings the analysis usually reports a “break” near 1.2 Hz. That comes from how the generator is built and is not a discovery.

**Limit:** the signal is synthetic. It tests the analysis and is not evidence for APGI.

## C5: Thermal homeostat

**Do not power this circuit yet.** The sketch clears a heater fault as soon as the reading looks normal again, and nothing limits how long the heater stays on. Run C5 in the simulator, which needs no parts.

### Run it in the simulator, on the computer

1. Install the Python packages once:

```sh
python3 -m venv ~/apgi-venv
source ~/apgi-venv/bin/activate
pip install pyserial numpy scipy matplotlib
```

2. Start the simulated board. It prints a path that starts with `/dev/`. Leave this window open.

```sh
cd ~/apgi-hardware
python3 tools/sim_mcu.py homeostat
```

3. In a second window, run the step test with that path:

```sh
source ~/apgi-venv/bin/activate
cd ~/apgi-hardware/C5_thermal_homeostat
python3 c5_host.py step --minutes 1 --port PATH
```

It measures the starting temperature for 30 seconds, heats for half a minute, cools for half a minute, then prints the temperature rise.

### What must change before powering it

- [ ] Faults latch: after a fault the heater stays off until someone resets it.
- [ ] Heating is timed: the sketch enforces a maximum on-time.
- [ ] The thermistor is confirmed as 10 kΩ at 25 °C with beta 3950, or its real values are passed with `--r0` and `--beta`.
- [ ] Each heater resistor’s power rating is confirmed. At 5 V, one 330 Ω resistor gives off at most 0.08 W.

C5 also runs a stand-in model, not APGI v1.2, so its numbers are excluded from APGI results even in the simulator.

### Wiring sheet for later

Parts: L293D, DC motor and fan, thermistor, 10 kΩ, 2 × 330 Ω, 19 jumper wires and tape. The sheet’s 5V wire stays unplugged until every box above is ticked. Pin 1 of the L293D goes in 10e, with the notch at row 10.

![C5 wiring sheet for later, marked do not power](c5-wiring.png)

## D1: Gated support agent

D1 is a chat program that decides the tone of each reply before a language model writes it. It has no wiring diagram and no sketch.

**Parts:** the UNO Q or the computer. Ordinary answers also need a language model running on the same machine.

### Run it

1. Run the tests:

```sh
cd ~/apgi-hardware
python3 D1_gated_agent/d1_tests.py --mutations
python3 D1_gated_agent/d1_agent_tests.py
```

2. Type messages and see only the decisions. Nothing is stored. Press Ctrl+D to end.

```sh
python3 D1_gated_agent/pipeline.py
```

3. Start the chat. On the board, first run an App Lab app that uses the LLM Brick, which serves the model on port 9999.

```sh
python3 D1_gated_agent/agent.py
```

4. Type `/support` for support, `/wrong` to mark a bad decision, `/quit` to leave.

### Check it

- Both test files end with every test passed.
- Without a model, the program says so, and `/support` still answers.

**Limits:**

- D1 is an engineering rule inspired by APGI. It is not APGI v1.2 and is excluded from APGI results.
- Its distress detector failed both accuracy limits (6.8% false alarms, 30% found), so unsolicited check-ins stay off.
- The safety texts were drafted by an AI model (Claude). A clinician or crisis-line professional should review them before anyone else uses D1.
- The three-button panel is not built, so do not wire one.

## Troubleshooting

| Symptom | Likely cause | Action |
| --- | --- | --- |
| `arduino-router is running and owns the UART` | The app was started without `run_raw.sh` | Start it again with `sh ../tools/run_raw.sh` in front |
| `Already taken` | An earlier run ended badly | `sh ../tools/link.sh recover` |
| App Lab cannot reach the board after a run | The link was not given back | `sh ../tools/link.sh recover`, or restart the board |
| LED matrix keeps playing the start animation | The sketch is waiting for Linux | Run the app through `run_raw.sh` |
| `Need apgi_... 2.x` or no reply | The wrong sketch is on the board | Upload the app’s own sketch |
| The computer cannot see the board | Cable or port | Use a data cable straight into the computer and wait a minute |
| The board restarts or a part gets warm | Possible short circuit | Unplug USB-C at once and check the rails |

### Link test

If no app gets a reply, this small sketch tests the link between the two processors. It needs no parts.

1. Upload `tools/link_test/link_test.ino`.
2. On the board, take the link and watch it:

```sh
cd ~/apgi-hardware
sh tools/link.sh take
cat /dev/ttyHS1
```

3. The green LED on the board should blink. Lines that start with `LT,` should appear in 6-second bursts, with garbled text in between while the sketch tries another speed.
4. Press Ctrl+C, then give the link back:

```sh
sh tools/link.sh give
```
