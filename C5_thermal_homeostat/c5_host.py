#!/usr/bin/env python3
"""C5 allostatic thermal homeostat: reactive vs anticipatory control.

1) Plant test (measure the thermal time constant first):
     python3 c5_host.py step --minutes 20
2) Controllers, same disturbance schedule (heater 60 s on every 180 s):
     python3 c5_host.py reactive   --cycles 10
     python3 c5_host.py allostatic --cycles 10
     python3 c5_host.py apgi       --cycles 10
   Compare the per-cycle IAE (integrated |error|, degC*s) and fan duty-seconds.

Controllers
  reactive   : PI on e = T - setpoint (the fan can only cool)
  allostatic : the same PI plus a feed-forward fan profile learned over cycles
               (iterative learning control: u_ff[k] += L * e[k + lead])
  apgi       : no PI; APGI ignitions on precision-weighted |e| trigger 3 s fan bursts,
               plus the learned feed-forward, so anticipation shapes when bursts happen

EXCLUDED FROM APGI RESULTS. C5 has not been rebuilt: its "apgi" mode runs the labelled
stand-in (common/demo_standin.py), not the SSOT v1.2 reference. Every log says so in its
header (apgi_results=excluded ...), and no C5 number may be quoted as an APGI result.
"""
import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from demo_standin import APGIModel, APGIParams   # noqa: E402  (NOT APGI v1.2; C5 is not yet rebuilt)
import apgi_link as L                          # noqa: E402
import manifest as MF                          # noqa: E402
from dfa import read_log                       # noqa: E402

PERIOD_S, HEAT_ON_S = 180, 60
KP, KI = 60.0, 1.5                 # fan duty per degC, per degC*s (placeholders: tune after the step test)
ILC_GAIN, ILC_LEAD_S = 15.0, 10
FAN_MIN = 90                       # below this the motor stalls; 0 stays 0
BURST_S = 3.0


def parse_T(line):
    p = line.split(",")
    if len(p) != 7 or p[0] != "T":
        return None
    return int(p[1]), int(p[2]), float(p[3]), int(p[4]), int(p[5]), int(p[6])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["step", "reactive", "allostatic", "apgi"])
    ap.add_argument("--cycles", type=int, default=10)
    ap.add_argument("--minutes", type=float, default=20, help="step test length")
    ap.add_argument("--offset", type=float, default=1.0, help="setpoint above the measured ambient, degC")
    ap.add_argument("--beta", type=float, default=3950)
    ap.add_argument("--r0", type=float, default=10000)
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--port", default=L.DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=L.DEFAULT_BAUD)
    ap.add_argument("--period-s", type=int, default=PERIOD_S, help="disturbance cycle length")
    ap.add_argument("--heat-on-s", type=int, default=HEAT_ON_S)
    ap.add_argument("--baseline-s", type=float, default=30)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    period, heat_on = a.period_s, a.heat_on_s

    L.require_router_stopped(); L.install_stop_handler()
    link = L.Link(a.port, a.baud)
    hello = link.wait_for("H,", 3, resend="HELLO")
    if not hello:
        sys.exit("No reply from the MCU. Is apgi_homeostat uploaded, and is the router stopped?")
    link.send(f"BETA:{a.beta}"); link.send(f"R0:{a.r0}")

    out = a.out or L.timestamped(f"c5_{a.mode}")
    cols = ["mcu_ms", "t_s", "temp_c", "setpoint", "error", "fan_cmd", "heat_cmd", "fault", "u_ff", "S", "theta", "ign"]
    model = APGIModel(APGIParams(tau_S=2.0, tau_theta=30.0, t_refractory=BURST_S), seed=a.seed) if a.mode == "apgi" else None
    meta = MF.provenance("C5", hello, {
        "apgi_results": "excluded: C5 runs the demo_standin model, not APGI v1.2; do not quote as an APGI result",
        "reference": "none (demo_standin.py)", "mode": a.mode, "kp": KP, "ki": KI, "ilc_gain": ILC_GAIN,
        "ilc_lead_s": ILC_LEAD_S, "period_s": period, "heat_on_s": heat_on, "beta": a.beta, "r0": a.r0})
    meta.pop("reference_sha256", None)                 # the pinned reference is not used here
    if model:
        meta.update(model.meta())
    log = L.CsvLog(out, cols, meta)
    print("NOTE: C5 is excluded from APGI results (stand-in model, not APGI v1.2).")

    # --- 30 s ambient baseline with everything off ---
    print(f"Measuring ambient for {a.baseline_s:.0f} s (fan and heater off)...")
    temps, t0 = [], time.time()
    while time.time() - t0 < a.baseline_s and not L.stop_requested():
        link.send("FAN:0"); link.send("HEAT:0")
        for line in link.read_lines():
            r = parse_T(line)
            if r and r[5] == 0:
                temps.append(r[2])
        time.sleep(0.2)
    if not temps:
        sys.exit("No valid temperature readings: check the thermistor wiring.")
    ambient = float(np.median(temps)); setpoint = ambient + a.offset
    print(f"ambient {ambient:.2f} C  setpoint {setpoint:.2f} C   log: {out}")

    total_s = a.minutes * 60 if a.mode == "step" else a.cycles * period
    u_ff = np.zeros(period)          # learned fan profile, one value per second of the cycle
    err_hist = np.zeros(period)
    integ, burst_until, last_ms = 0.0, -1.0, None
    iae, duty_s, cycle, t_start = 0.0, 0.0, 0, time.time()
    last_send = 0.0
    while not L.stop_requested():
        t = time.time() - t_start
        if t >= total_s:
            break
        for line in link.read_lines():
            r = parse_T(line)
            if r is None:
                continue
            ms, adc, temp, fan_now, heat_now, fault = r
            dt = 0.1 if last_ms is None else ((ms - last_ms) & 0xFFFFFFFF) / 1000.0
            last_ms = ms
            phase = int(t) % period
            if a.mode == "step":
                heat_cmd = 255 if t < total_s / 2 else 0
            else:
                heat_cmd = 255 if phase < heat_on else 0
            e = temp - setpoint
            fan_cmd, S, th, nign, ff = 0.0, "", "", 0, ""
            if a.mode in ("reactive", "allostatic"):
                integ = max(0.0, integ + e * dt) if e > 0 or integ > 0 else 0.0
                fan_cmd = KP * e + KI * integ
            if a.mode in ("allostatic", "apgi"):
                ff = float(u_ff[phase]); fan_cmd += ff
                err_hist[phase] = e
            if a.mode == "apgi":
                ign = model.step_sample(dt * 1000, 0, 0, 0, s_inst=max(e, 0.0) / 2.0)
                if ign:
                    burst_until = t + BURST_S
                if t < burst_until:
                    fan_cmd = 255
                S, th, nign = model.S, model.theta, len(ign)
            fan = int(np.clip(fan_cmd, 0, 255))
            if 0 < fan < FAN_MIN:
                fan = FAN_MIN
            if fault:
                heat_cmd = 0
            if time.time() - last_send > 0.2:
                link.send(f"FAN:{fan}"); link.send(f"HEAT:{heat_cmd}"); last_send = time.time()
            log.row([ms, round(t, 2), temp, round(setpoint, 3), round(e, 3), fan, heat_cmd, fault, ff, S, th, nign])
            iae += abs(e) * dt; duty_s += fan / 255.0 * dt
            new_cycle = int(t // period)
            if a.mode != "step" and new_cycle != cycle:
                print(f"cycle {cycle+1}: IAE {iae:7.1f} C*s   fan duty-seconds {duty_s:6.1f}")
                if a.mode in ("allostatic", "apgi"):
                    # iterative learning: raise the fan ILC_LEAD_S seconds before past errors
                    u_ff = np.clip(u_ff + ILC_GAIN * np.roll(np.clip(err_hist, 0, None), -ILC_LEAD_S), 0, 255)
                cycle, iae, duty_s = new_cycle, 0.0, 0.0
            if fault and int(t * 10) % 50 == 0:
                print(f"FAULT {fault} (1 over-temp, 2 sensor, 3 watchdog): heater held off")
    if a.mode != "step" and iae > 0:
        print(f"cycle {cycle+1}: IAE {iae:7.1f} C*s   fan duty-seconds {duty_s:6.1f}  (partial or final cycle)")
    link.send("HEAT:0"); link.send("FAN:0"); log.close(); link.close()
    print(f"Stopped; heater off. Log: {out}")
    if a.mode == "step":
        d = read_log(out)
        on = d["t_s"] < total_s / 2
        tt, T = d["t_s"][on], d["temp_c"][on]
        if len(T) > 20:
            rise = T[-20:].mean() - T[:20].mean()
            k = np.argmax(T >= T[:20].mean() + 0.632 * rise)
            print(f"heater step: rise {rise:.2f} C, time constant ~{tt[k]-tt[0]:.0f} s "
                  f"(63% point; valid only if the curve flattened before the heater went off)")


if __name__ == "__main__":
    main()
