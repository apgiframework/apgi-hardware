#!/usr/bin/env python3
"""Flat/rest handling in the acquisition layer (common/sensor_states.py), no board needed."""
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "common"))
import sensor_states as SS  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")


rng = random.Random(3)
noise = [2048 + rng.choice((-1, 0, 0, 1)) for _ in range(500)]          # constant DAC: ADC noise only
nv = SS.calibrate_noise(noise)

for handling, expect in (("model", True), ("gap", False)):
    ch = SS.ChannelState("light", "analog", nv, frozen_run=50, constant_handling=handling)
    states = [ch.update(c) for c in noise[:200]]
    usable = ch.usable
    check(f"constant analog input -> valid_constant, reaches model: {expect} ({handling})",
          states[-1] == SS.VALID_CONSTANT and usable is expect)
    for k in range(200):
        ch.update(2048 + int(400 * (k % 7) - 1200))                      # the input starts changing
    check(f"changing again -> valid_changing and reaches the model ({handling})",
          ch.state == SS.VALID_CHANGING and ch.usable)

touch = SS.ChannelState("touch", "digital", None, frozen_run=50, constant_handling="gap")
for _ in range(60):
    touch.update(0)
check("touch at rest -> valid_constant, held back under 'gap'", touch.state == SS.VALID_CONSTANT and not touch.usable)
touch.update(1)
check("first touch reaches the model", touch.state == SS.VALID_CHANGING and touch.usable)
check("a fault is never usable, whatever the handling",
      not SS.reaches_model(SS.MISSING, "model") and not SS.reaches_model(SS.SUSPECT_FROZEN, "model"))
try:
    SS.ChannelState("x", constant_handling="clip")
    check("unknown constant_handling is refused", False)
except ValueError:
    check("unknown constant_handling is refused", True)
print("sensor states: all pass" if not fails else f"sensor states: {fails} FAILED")
sys.exit(1 if fails else 0)
