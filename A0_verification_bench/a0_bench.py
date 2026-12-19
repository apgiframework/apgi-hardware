#!/usr/bin/env python3
"""a0_bench.py - A0 verification bench for APGI on the Arduino UNO Q.

The MCU plays seeded test signals on DAC0/DAC1 and measures them on A2/A3.
This program feeds the measured ADC values to the APGI implementation under
test (apgi_impl.py, live) and to the independent reference model (apgi_ref.py,
afterwards), compares them state by state, evaluates each experiment's
criteria and writes a verification report.

  python3 a0_bench.py                    # all experiments on the board (/dev/ttyHS1)
  python3 a0_bench.py --only E1,E6       # a subset
  python3 a0_bench.py --long-minutes 60  # longer E10
  python3 a0_bench.py --sim              # no board: simulated MCU and analogue path
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "common"))

import bench_core as BC  # noqa: E402
import experiments as X  # noqa: E402
import ssot_tol as T  # noqa: E402
import manifest as MF  # noqa: E402

VERSION = "A0 verification bench 1.0"


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def open_link(a):
    if a.sim:
        import bench_sim
        return bench_sim.SimLink(bench_sim.AnalogModel(seed=a.sim_seed, loss_prob=a.sim_loss)), "simulated MCU"
    import apgi_link as L
    L.require_router_stopped()
    link = L.Link(a.port, a.baud)
    hello = link.wait_for("H,", timeout_s=4.0, resend="HELLO")
    if not hello:
        sys.exit("No reply from apgi_bench on the MCU. Is the sketch uploaded and did you run tools/link.sh take?")
    return link, hello


def save_csv(run, folder):
    path = os.path.join(folder, f"{run.exp.id}_samples.csv")
    cols = ["k", "got", "t_us", "dac0", "dac1", "adc2", "adc3", "x_e", "x_i", "u", "dt"]
    keys = ["S", "theta", "theta_eff", "S_inst", "z_e", "z_i", "pi_e", "pi_i", "B_prop", "B"]
    cols += [f"impl_{k}" for k in keys] + ([f"ref_{k}" for k in keys] if run.ref else [])
    x = BC.code_to_x(run.a)
    with open(path, "w") as f:
        f.write(f"# {VERSION} {run.exp.id} seed={run.exp.seed}\n")
        f.write(",".join(cols) + "\n")
        for k in range(run.n):
            row = [k, int(run.got[k]), run.t_us[k], run.expected.d0[k], run.expected.d1[k], run.a[k, 0], run.a[k, 1],
                   x[k, 0], x[k, 1], run.u[k], run.dt[k]]
            row += [run.impl[c][k] for c in keys]
            if run.ref:
                row += [run.ref[c][k] for c in keys]
            f.write(",".join("" if (isinstance(v, float) and v != v) else
                             (f"{v:.10g}" if isinstance(v, (float, np.floating)) else str(v)) for v in row) + "\n")
    return path


def plot(run, folder):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    k = np.arange(run.n)
    t = k * 0.01 if run.exp.dt_mode == "nominal" else np.nancumsum(np.nan_to_num(run.dt))
    fig, ax = plt.subplots(3, 1, figsize=(10, 6.5), sharex=True)
    ax[0].plot(t, run.a[:, 0], lw=0.5, color="#4a6fa5", label="A2 measured (x_e)")
    ax[0].plot(t, run.a[:, 1], lw=0.5, color="#c08a3e", alpha=0.6, label="A3 measured (x_i)")
    ax[0].set_ylabel("ADC code")
    ax[0].legend(loc="upper right", fontsize=7, frameon=False)
    if run.exp.run_models:
        ax[1].plot(t, run.impl["S"], lw=0.7, color="#2e7d5b", label="S")
        ax[1].plot(t, run.impl["theta_eff"], lw=0.9, color="#b23a48", label="θ_eff")
        ign = run.impl["B"] == 1
        ax[1].plot(t[ign], run.impl["theta_eff"][ign], "|", color="k", ms=8, label="ignition")
        ax[1].set_ylabel("AU")
        ax[1].legend(loc="upper right", fontsize=7, frameon=False)
        worst = np.zeros(run.n)
        for key in BC.COMPARE:
            a_, b_ = run.impl[key], run.ref[key]
            worst = np.fmax(worst, T.frac(a_, b_))
        ax[2].semilogy(t, np.maximum(worst, 1e-9), lw=0.5, color="#555")
        ax[2].axhline(1.0, color="#b23a48", lw=0.8, ls="--")
        ax[2].set_ylabel("TC-04 error / tolerance")
    ax[-1].set_xlabel("time (s)")
    fig.suptitle(f"{run.exp.id} {run.exp.name}: {run.exp.objective}", fontsize=10)
    fig.tight_layout()
    path = os.path.join(folder, f"{run.exp.id}.png")
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return os.path.basename(path)


def common_checks(run):
    out = []
    e = run.expected
    g = run.got
    echo = bool((run.d[g, 0] == e.d0[g]).all() and (run.d[g, 1] == e.d1[g]).all())
    out.append(BC.Check("math", "seeded sequence reproduced", echo,
                        f"{int(g.sum())} echoed DAC code pairs vs the host's replay of seed {run.exp.seed}",
                        "every code identical (bench_gen.h == bench_gen.py)"))
    if run.tc04:
        t = run.tc04
        worst = max(((k, v) for k, v in t.items() if isinstance(v, dict)), key=lambda kv: kv[1]["max_frac"])
        out.append(BC.Check("math", "TC-04 implementation = reference (measured inputs)", t["ok"],
                            f"{t['violations']} violations, {t['B_mismatch']} ignition mismatches over {int(g.sum())} samples × "
                            f"{len(BC.COMPARE)} variables; worst {worst[0]} at {100 * worst[1]['max_frac']:.2g}% of tolerance "
                            f"(|Δ| {worst[1]['max_abs']:.1e})", f"{T.RULE} everywhere, identical B"))
        dS = np.abs(run.ref["S"] - run.cmd["S"])
        nb_m, nb_c = int(np.nansum(run.ref["B"])), int(np.nansum(run.cmd["B"]))
        out.append(BC.Check("analog", "analogue effect on the model", None,
                            f"max |S(measured) − S(commanded)| {np.nanmax(dS):.3g}; ignitions {nb_m} vs {nb_c}",
                            "informational: what the DAC→ADC path changes, separate from the math layer"))
    if X.CAL and run.exp.id != "E0":
        m = g & ~e.freeze0 & ~e.freeze1
        res = []
        for c, dd in ((0, e.d0), (1, e.d1)):
            cal = X.CAL[c]
            ok = m & (dd >= 256) & (dd <= 3840)
            res.append(np.sqrt(np.mean((run.a[ok, c] - (cal["gain"] * dd[ok] + cal["offset"])) ** 2)))
        out.append(BC.Check("analog", "ADC residual after E0 calibration", None,
                            f"RMS A2 {res[0]:.2f}, A3 {res[1]:.2f} codes", "informational"))
    lost = int((~g & ~e.dropped).sum())
    out.append(BC.Check("timing", "link", None,
                        f"{lost} unplanned losses, {run.end['overruns']} overruns", "informational"))
    return out


def md_escape(s):
    return str(s).replace("|", "\\|")


def write_report(folder, results, meta):
    lines = [f"# APGI A0 verification report", "",
             f"{meta['created']} · {meta['mode']} · {VERSION}", ""]
    n_fail = sum(1 for r in results for c in r["checks"] if c.ok is False)
    n_pass = sum(1 for r in results for c in r["checks"] if c.ok is True)
    lines += [f"**{n_pass} checks passed, {n_fail} failed.**", "",
              "| Experiment | Objective | Verdict | Checks |", "| --- | --- | --- | --- |"]
    for r in results:
        cs = r["checks"]
        v = "ERROR" if r.get("error") else ("PASS" if all(c.ok is not False for c in cs) else "FAIL")
        lines.append(f"| {r['id']} {r['name']} | {r['objective']} | **{v}** | "
                     f"{sum(c.ok is True for c in cs)} pass, {sum(c.ok is False for c in cs)} fail |")
    lines += ["", "Layers: **math** = implementation vs independent reference on the same measured ADC values "
              "(or an exact identity); **behaviour** = a property the core must show on real signals; "
              "**analog** = DAC→ADC path; **timing** = sample clock, link and host compute.", ""]
    for r in results:
        lines += [f"## {r['id']} {r['name']}: {r['objective']}", ""]
        if r.get("error"):
            lines += [f"Error: `{r['error']}`", ""]
            continue
        lines += [f"Seed {r['seed']}, {r['samples']} samples, dt mode {r['dt_mode']}. "
                  f"Parameter changes from the bench set: {r['param_changes'] or 'none'}.", ""]
        lines += ["| Layer | Check | Result | Value | Criterion |", "| --- | --- | --- | --- | --- |"]
        for c in r["checks"]:
            res = "info" if c.ok is None else ("PASS" if c.ok else "**FAIL**")
            lines.append(f"| {c.layer} | {md_escape(c.name)} | {res} | {md_escape(c.value)} | {md_escape(c.criterion)} |")
        if X.NOTES.get(r["id"]):
            lines += ["", f"**How to read this:** {X.NOTES[r['id']]}"]
        if r.get("plot"):
            lines += ["", f"![{r['id']}]({r['plot']})"]
        lines.append("")
    lines += ["## Provenance", ""] + [f"- {k}: {v}" for k, v in meta.items()] + [""]
    path = os.path.join(folder, "report.md")
    with open(path, "w") as f:
        f.write("\n".join(lines))
    return path, n_pass, n_fail


def to_jsonable(x):
    if isinstance(x, dict):
        return {k: to_jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_jsonable(v) for v in x]
    if isinstance(x, (np.floating, np.integer)):
        return x.item()
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyHS1")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--only", default="", help="comma-separated experiment ids, e.g. E0,E1,E6")
    ap.add_argument("--long-minutes", type=float, default=10.0, help="duration of E10")
    ap.add_argument("--out", default=None, help="report folder (default reports/<timestamp>)")
    ap.add_argument("--sim", action="store_true", help="simulated MCU (no board)")
    ap.add_argument("--sim-seed", type=int, default=7)
    ap.add_argument("--sim-loss", type=float, default=0.0, help="simulated probability that a line is lost")
    ap.add_argument("--no-csv", action="store_true")
    a = ap.parse_args()

    exps = X.all_experiments(a.long_minutes)
    if a.only:
        want = {s.strip().upper() for s in a.only.split(",")}
        if want - {"E0"} and "E0" not in want:
            want.add("E0")                      # calibration first: later analogue numbers use it
        exps = [e for e in exps if e.id in want]
    folder = a.out or os.path.join(HERE, "reports", time.strftime("%Y%m%d_%H%M%S") + ("_sim" if a.sim else ""))
    os.makedirs(folder, exist_ok=True)
    link, hello = open_link(a)
    print(f"{VERSION}: {hello}\nreport folder: {folder}")
    meta = dict(created=time.strftime("%Y-%m-%d %H:%M:%S %Z"), mode="SIMULATION (no board)" if a.sim else f"board via {a.port}",
                firmware=hello, host=f"{platform.node()} {platform.machine()} Python {platform.python_version()} "
                f"numpy {np.__version__}", apgi_ref_sha256=sha(os.path.join(HERE, "apgi_ref.py")),
                apgi_impl_sha256=sha(os.path.join(HERE, "apgi_impl.py")),
                tolerance=T.RULE, input_map=f"x = (code − {BC.MID}) / {BC.X_SCALE:g}",
                bench_params=json.dumps({k: v for k, v in X.BENCH.items() if v != X.R.CORE_DEFAULTS.get(k)}))
    prov = MF.provenance("A0", hello)
    meta.update({k: prov[k] for k in ("package_sha256", "board_core", "board_zephyr", "firmware_built",
                                      "board_serial", "board_model", "os_image", "kernel")})
    results = []
    try:
        for exp in exps:
            dur = sum(s.n * s.period_us for s in exp.segs) / 1e6
            print(f"\n{exp.id} {exp.name} ({exp.objective}): {sum(s.n for s in exp.segs)} samples, {dur:.0f} s")
            r = dict(id=exp.id, name=exp.name, objective=exp.objective, seed=exp.seed, dt_mode=exp.dt_mode,
                     param_changes={k: v for k, v in exp.params.items() if X.BENCH.get(k) != v}, checks=[])
            try:
                run = BC.run_experiment(link, exp)
                checks, metrics = exp.evaluate(run)
                r["checks"] = common_checks(run) + checks
                r["metrics"] = metrics
                r["tc04"] = run.tc04
                r["samples"] = run.n
                r["plot"] = plot(run, folder)
                if not a.no_csv:
                    save_csv(run, folder)
            except BC.LinkError as err:
                r["error"] = str(err)
            for c in r["checks"]:
                tag = "info" if c.ok is None else ("PASS" if c.ok else "FAIL")
                print(f"   [{tag:4}] {c.layer:9} {c.name}: {c.value}")
            if r.get("error"):
                print(f"   ERROR: {r['error']}")
            results.append(r)
    except KeyboardInterrupt:
        print("\ninterrupted: writing the report for the experiments that finished")
        try:
            link.send("ABORT")
        except Exception:
            pass
    finally:
        link.close()
    path, n_pass, n_fail = write_report(folder, results, meta)
    with open(os.path.join(folder, "report.json"), "w") as f:
        json.dump(to_jsonable(dict(meta=meta, results=[{**r, "checks": [c.__dict__ for c in r["checks"]]}
                                                      for r in results])), f, indent=1, default=str)
    print(f"\n{n_pass} checks passed, {n_fail} failed. Report: {path}")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
