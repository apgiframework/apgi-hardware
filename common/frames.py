"""frames.py - line protocol of apgi_sensor_hub 2.x (A1, A3, A5). No model knowledge here.

MCU -> Linux
  H,key=value,...                     HELLO reply (read-only metadata)
  A,<cmd>,ok|err[,detail]             acknowledgement of a configuration command
  D,boot,seq,t_us,mask,ovf,period_ms,a2,a3,a4,a1,touch,vib,dist_mm,dist_age_ms
        boot      8 hex digits, new on every MCU reset
        seq       frame counter (32-bit), +1 per acquired frame
        t_us      micros() latched at the start of acquisition (32-bit, wraps)
        mask      valid mask, hex: bit0 A2, bit1 A3, bit2 A4, bit3 A1, bit4 touch,
                  bit5 vib, bit6 dist (enabled AND fresh AND not injected-missing)
        ovf       frames lost so far (acquisition fell behind, or TX buffer full)
        period_ms accepted sample period
        a2..a1    raw 12-bit ADC codes (0..4095); ages are 0 by construction
                  (read inside the acquisition block, before printing)
        touch     0/1;  vib: switch edges counted since the previous frame
        dist_mm   last HC-SR04 distance, -1 if none; dist_age_ms: age of that echo
  E,boot,n,t_us_cmd,t_us_led          event LED edge: command n parsed at t_us_cmd,
                                      D6 driven high at t_us_led (MCU clock)
Linux -> MCU
  HELLO                    metadata only, changes nothing
  PROFILE:S1|HY1           channel set (only while stopped)
  RATE:<ms>                5..1000 (only while stopped)
  START / STOP             streaming; START only after the host logged HELLO
  EV:<n>                   flash D6 for 120 ms and report its edge
  X:<margin_milli>,<ev>    display snapshot (A3 build only; display channel)
  GEN:<sd_codes>,<seed>    DAC0 noise around 2048 (HY-1); GEN:OFF
  DIAG                     DAC0 diagnostic step (+400 codes for 200 ms)
  INJ:<ch>,none|dead|stuck|missing    injected fault on analog channel ch (0=A2,1=A3)
"""
from __future__ import annotations

BITS = {"a2": 0, "a3": 1, "a4": 2, "a1": 3, "touch": 4, "vib": 5, "dist": 6}
D_FIELDS = ["boot", "seq", "t_us", "mask", "ovf", "period_ms", "a2", "a3", "a4", "a1", "touch", "vib",
            "dist_mm", "dist_age_ms"]
ALIASES = {"light": "a2", "dial": "a3", "therm": "a4", "ir": "a1"}   # S-1 names


def parse_D(line):
    parts = line.split(",")
    if len(parts) != 15 or parts[0] != "D":
        return None
    try:
        v = [parts[1], int(parts[2]), int(parts[3]), int(parts[4], 16)] + [int(x) for x in parts[5:]]
    except ValueError:
        return None
    d = dict(zip(D_FIELDS, v))
    d["valid"] = {k: bool(d["mask"] >> b & 1) for k, b in BITS.items()}
    return d


def parse_E(line):
    p = line.split(",")
    if len(p) != 5 or p[0] != "E":
        return None
    try:
        return dict(boot=p[1], n=int(p[2]), t_us_cmd=int(p[3]), t_us_led=int(p[4]))
    except ValueError:
        return None


def parse_H(line):
    if not line.startswith("H,"):
        return None
    out = {}
    for kv in line[2:].split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k] = v
    return out


def raw_value(frame, source):
    return frame[ALIASES.get(source, source)]


def is_valid(frame, source):
    return frame["valid"][ALIASES.get(source, source)]
