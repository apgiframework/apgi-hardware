"""experiments.py - the A0 plans and their pass/fail criteria.

Every experiment is a seeded plan for the MCU signal generator plus an
evaluator. Checks are tagged with the layer they test:
  math      implementation vs independent reference on the SAME measured inputs,
            or an exact algebraic identity of the core
  behaviour a property the APGI core must show on real measured signals
  analog    the DAC -> resistor -> ADC path (measured vs commanded)
  timing    sample clock, link losses, host compute time
Bench parameters: SSOT v1.2 core defaults with the declared operating point
OP-V12 (γ_sig 7.5, θ₀ 0.62, r_max 10 s⁻¹), τ_θ = 10 s (inside [10, 30]) and
δ_reset = 0.2. δ_reset, ρ_retain and r_max are 'fitted' quantities in the SSOT:
these are bench choices that make each property observable, not adopted values.
"""
from __future__ import annotations

import math

import numpy as np

import apgi_impl as I
import apgi_ref as R
import bench_gen as G
from bench_core import X_SCALE, Check, Experiment, code_to_x
import ssot_tol as T  # noqa: E402  (bench_core puts common/ on sys.path)

M0 = R.M0
P10 = 10000                                     # 10 ms sample period
BENCH = {**R.CORE_DEFAULTS, **R.OP_V12, "tau_theta": 10.0, "delta_reset": 0.2}
WARM = 1000
CAL = {}                                        # filled by E0: per-channel gain/offset/noise


def warm(n=WARM, period=P10):
    return G.Seg(n, G.gauss(), G.gauss(), period_us=period, label="warm-up")


def fmt(x, d=4):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n/a"
    return f"{x:.{d}g}"


def batch_se(x, b=200):
    x = np.asarray(x, float)
    m = len(x) // b
    if m < 4:
        return float(np.std(x) / math.sqrt(max(1, len(x))))
    bm = x[: m * b].reshape(m, b).mean(axis=1)
    return float(bm.std(ddof=1) / math.sqrt(m))


def onsets(sign_arr):
    s = np.asarray(sign_arr) != 0
    return np.flatnonzero(s & ~np.r_[False, s[:-1]])


def perm_p_less(a, b, n=20000, seed=0):
    """One-sided permutation p-value for mean(a) < mean(b)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    obs = a.mean() - b.mean()
    pool = np.r_[a, b]
    rng = np.random.default_rng(seed)
    cnt = 0
    for _ in range(n):
        rng.shuffle(pool)
        cnt += pool[: len(a)].mean() - pool[len(a):].mean() <= obs + 1e-15
    return (cnt + 1) / (n + 1)


def mask_from(run, k0, k1=None):
    m = run.got.copy()
    m[:k0] = False
    if k1 is not None:
        m[k1:] = False
    return m


def seg_range(run, i):
    st = run.expected.seg_start + [run.n]
    return st[i], st[i + 1]


# ================================================================== E0
def ev_e0(run):
    e, a, got = run.expected, run.a, run.got
    checks, metrics = [], {}
    for c, name in ((0, "A0→A2"), (1, "A1→A3")):
        m = got & (e.seg == c)
        dac = (e.d0 if c == 0 else e.d1)[m]
        adc = a[m, c]
        used, means, sds = [], [], []
        for L in np.unique(dac):
            v = adc[dac == L][3:]                        # skip settling samples
            if len(v) >= 5:
                used.append(L); means.append(v.mean()); sds.append(v.std(ddof=1))
        used, means, sds = map(np.array, (used, means, sds))
        lin = (used >= 256) & (used <= 3840)
        g, o = np.polyfit(used[lin], means[lin], 1)
        resid = means - (g * used + o)
        r2 = 1 - np.sum(resid[lin] ** 2) / np.sum((means[lin] - means[lin].mean()) ** 2)
        noise = float(np.median(sds[lin]))
        xt = float(np.polyfit(dac, a[m, 1 - c], 1)[0])
        CAL[c] = dict(gain=float(g), offset=float(o), noise=noise)
        inl = float(np.abs(resid[lin]).max())
        metrics[name] = dict(gain=float(g), offset=float(o), r2=float(r2), inl_max=inl, noise_sd=noise,
                             crosstalk=xt, code0_reads=float(means[0]), code4095_reads=float(means[-1]))
        checks += [
            Check("analog", f"{name} gain", 0.9 <= g <= 1.1, fmt(g), "0.9 to 1.1 ADC code per DAC code"),
            Check("analog", f"{name} offset", abs(o) <= 100, f"{o:+.1f} codes", "|offset| ≤ 100 codes"),
            Check("analog", f"{name} linearity", r2 >= 0.9995, f"R² {r2:.6f}, INL {inl:.1f} codes",
                  "R² ≥ 0.9995 over codes 256..3840"),
            Check("analog", f"{name} noise", noise <= 6, f"SD {noise:.2f} codes", "≤ 6 codes (wiring sanity)"),
            Check("analog", f"{name} crosstalk", abs(xt) <= 0.01, f"{xt:+.4f}", "|slope| ≤ 0.01 code/code"),
            Check("analog", f"{name} rails", None, f"code 0 reads {means[0]:.0f}, code 4095 reads {means[-1]:.0f}",
                  "informational (DAC output buffer range)"),
        ]
    return checks, metrics


def e0():
    st = G.stair(0, 128, 25, 33)                   # 0, 128, ..., 4096 (clipped to 4095)
    return Experiment(
        "E0", "DAC→ADC calibration", "Characterise the analogue path so later deviations can be attributed",
        [G.Seg(825, st, G.const()), G.Seg(825, G.const(), st)], BENCH, ev_e0, seed=100, warmup=0,
        run_models=False)


# ================================================================== E1
def ev_e1(run):
    m = mask_from(run, run.exp.warmup)
    si = run.impl["S_inst"][m]
    mean, se = float(si.mean()), batch_se(si)
    tol = max(4 * se, 0.0) + 0.02
    sc = run.cmd["S_inst"][m]
    dur = m.sum() * 0.01
    n_ign = int(run.impl["B"][m].sum())
    op = R.operating_point(BENCH["gamma_sig"], BENCH["theta0"], BENCH["r_max"])
    return [
        Check("behaviour", "TC-07 mean S_inst (measured input)", abs(mean) <= tol,
              f"{mean:+.4f} (SE {se:.4f})", f"|mean| ≤ 4·SE + 0.02 = {tol:.4f}"),
        Check("math", "mean S_inst on commanded codes", None, f"{sc.mean():+.4f} (SE {batch_se(sc):.4f})",
              "informational: same statistic without the analogue path"),
        Check("behaviour", "TC-14 operating point", None,
              f"γθ₀ {op['gamma_sig_theta0']:.3f}, floor {op['propensity_floor']:.4f}, "
              f"baseline {op['baseline_rate']:.3f}/s predicted; observed {n_ign / dur:.3f}/s ({n_ign} in {dur:.0f} s)",
              "informational (observed includes noise in S)"),
    ], dict(mean_S_inst=mean, se=se, ignitions=n_ign, rate=n_ign / dur, **op)


def e1():
    return Experiment("E1", "Gaussian noise", "Zero-mean excess surprise (TC-07)",
                      [G.Seg(7000, G.gauss(), G.gauss())], BENCH, ev_e1, seed=101)


# ================================================================== E2
def mirrored(run):
    """Implementation on the sign-flipped measured input: x → −x on both channels."""
    core = I.ApgiCore(run.exp.params)
    out = {k: np.full(run.n, np.nan) for k in ("S_inst", "S", "theta", "B", "z_e")}
    xe, xi = code_to_x(run.a[:, 0]), code_to_x(run.a[:, 1])
    for k in range(run.n):
        if not run.got[k]:
            continue
        lg = core.step(-xe[k], -xi[k], run.u[k], run.dt[k])
        for key in out:
            out[key][k] = lg[key]
    return out


def ev_e2(run):
    mir = mirrored(run)
    m = run.got
    dS = float(np.max(np.abs(mir["S_inst"][m] - run.impl["S_inst"][m])))
    dz = float(np.max(np.abs(mir["z_e"][m] + run.impl["z_e"][m])))
    dB = int((mir["B"][m] != run.impl["B"][m]).sum())
    dth = float(np.max(np.abs(mir["theta"][m] - run.impl["theta"][m])))
    on = onsets(run.expected.pulse0)
    on = on[on >= run.exp.warmup]
    w = run.exp.segs[-1].ch0.e
    vals = {1: [], -1: []}
    vals_c = {1: [], -1: []}
    for k in on:
        sl = slice(k, k + w)
        if run.got[sl].all():
            sgn = int(run.expected.pulse0[k])
            vals[sgn].append(run.impl["S_inst"][sl].mean())
            vals_c[sgn].append(run.cmd["S_inst"][sl].mean())
    p, n = np.array(vals[1]), np.array(vals[-1])
    diff = float(p.mean() - n.mean())
    se = float(math.sqrt(p.var(ddof=1) / len(p) + n.var(ddof=1) / len(n)))
    tol = max(3 * se, 0.05 * abs(p.mean() + n.mean()) / 2)
    pc, nc = np.array(vals_c[1]), np.array(vals_c[-1])
    diff_c = float(pc.mean() - nc.mean())
    mean_mag = abs(p.mean() + n.mean()) / 2
    tol = max(4 * se, 0.05 * mean_mag)
    return [
        Check("math", "TC-09 exact sign symmetry (x → −x)", dS <= 1e-12 and dz <= 1e-12 and dB == 0 and dth <= 1e-12,
              f"max ΔS_inst {dS:.1e}, max |z+z'| {dz:.1e}, ΔB {dB}", "identical trajectory (≤ 1e-12, same ignitions)"),
        Check("behaviour", "TC-09 + vs − pulses (measured)", abs(diff) <= tol,
              f"mean S_inst in pulse + {p.mean():.4f} vs − {n.mean():.4f} (n={len(p)}/{len(n)}), Δ {diff:+.4f}, SE {se:.4f}",
              f"|Δ| ≤ max(4·SE, 5% of mean) = {tol:.4f}"),
        Check("analog", "asymmetry added by the DAC→ADC path", abs(diff - diff_c) <= 0.02 * mean_mag,
              f"Δ measured {diff:+.4f} vs Δ commanded {diff_c:+.4f}: path adds {diff - diff_c:+.4f}",
              f"|added| ≤ 2% of mean = {0.02 * mean_mag:.4f}"),
    ], dict(pos=float(p.mean()), neg=float(n.mean()), diff=diff, se=se, mirror_max_dS=dS)


def e2():
    return Experiment("E2", "Positive and negative pulses", "Sign symmetry (TC-09)",
                      [warm(), G.Seg(6000, G.pulse(2048, 200, 800, 100, 10, True), G.gauss())], BENCH, ev_e2, seed=102)


# ================================================================== E3
E3_SD = [100, 200, 400, 600, 300]


def ev_e3(run):
    checks, med, exp_m, exp_c = [], [], [], []
    for i, sd in enumerate(E3_SD):
        k0, k1 = seg_range(run, i + 1)
        tail = mask_from(run, k1 - 800, k1)
        body = mask_from(run, k0 + 500, k1)
        pm = float(np.median(run.impl["pi_e"][tail]))
        v = float(np.var(code_to_x(run.a[body, 0])))
        pe = min(10.0, max(0.1, 1.0 / v))
        pc = min(10.0, max(0.1, (X_SCALE / sd) ** 2))
        med.append(pm); exp_m.append(pe); exp_c.append(pc)
        checks.append(Check("behaviour", f"Π_e tracks variance, SD {sd} codes", abs(pm / pe - 1) <= 0.2,
                            f"median Π_e {pm:.3f} vs 1/var(measured) {pe:.3f} (commanded {pc:.3f})",
                            "within ±20% of 1/var of the measured input"))
    order = med[0] > med[1] > med[2] > med[3] < med[4]
    checks.append(Check("behaviour", "Π_e ordering follows the variance steps", order,
                        " > ".join(f"{x:.3f}" for x in med[:4]) + f" < {med[4]:.3f}", "strictly monotone with SD"))
    k0 = seg_range(run, 1)[0]
    pi_all = run.impl["pi_e"][mask_from(run, k0)]
    checks.append(Check("behaviour", "TC-10 precision inside clamp", bool(((pi_all >= 0.1) & (pi_all <= 10)).all()),
                        f"range {pi_all.min():.3f}..{pi_all.max():.3f}", "[Π_min, Π_max] = [0.1, 10]"))
    return checks, dict(median_pi=med, expected_measured=exp_m, expected_commanded=exp_c)


def e3():
    segs = [warm()] + [G.Seg(2500, G.gauss(2048, sd), G.gauss()) for sd in E3_SD]
    return Experiment("E3", "Increasing variance", "Precision adaptation", segs, BENCH, ev_e3, seed=103)


# ================================================================== E4
def ev_e4(run):
    p = run.exp.params
    k0, k1 = seg_range(run, 2)
    th, B, got = run.impl["theta"], run.impl["B"], run.got
    th0 = p["theta0"]
    m = mask_from(run, k0, k1)
    ign_c = int(B[m].sum())
    # ignition-free stretches >= 2 s inside the constant phase: fit log(θ - θ0) against time
    taus, k = [], k0
    idx = np.flatnonzero(m)
    run_start = idx[0]
    for a, b in zip(idx, np.r_[idx[1:], -1]):
        if B[a] or b != a + 1:
            if a - run_start >= 200:
                seg_t = np.arange(run_start + 1, a) * 0.01
                y = np.log(th[run_start + 1:a] - th0)
                taus.append(-1.0 / np.polyfit(seg_t, y, 1)[0])
            run_start = b
    tau_fit = float(np.median(taus)) if taus else float("nan")
    th_start, th_end = float(th[k0 - 1]), float(th[k1 - 1])
    tc = run.cmd["theta"]
    tc_start, tc_end = float(tc[k0 - 1]), float(tc[k1 - 1])
    ign_cmd = int(np.nansum(run.cmd["B"][m]))
    predicted = th0 + (tc_start - th0) * math.exp(-(k1 - k0) * 0.01 / p["tau_theta"])
    floor_ok = bool((th[got] >= p["theta_floor"]).all())
    frac_c = abs(tc_end - th0) / max(1e-12, tc_start - th0)
    frac_m = abs(th_end - th0) / max(1e-12, th_start - th0)
    pin = run.impl["pi_e"][m]
    return [
        Check("behaviour", "θ was raised before the constant phase", th_start - th0 >= 0.5,
              f"θ = {th_start:.3f} (θ₀ {th0})", "θ − θ₀ ≥ 0.5 after forced ignitions"),
        Check("math", "recovery time constant (measured run)", bool(taus) and abs(tau_fit / p["tau_theta"] - 1) <= 0.01,
              f"τ_fit {fmt(tau_fit, 5)} s from {len(taus)} ignition-free stretches", f"τ_θ = {p['tau_theta']} s ± 1%"),
        Check("behaviour", "threshold recovers under constant input (commanded codes)",
              ign_cmd == 0 and T.close(tc_end, predicted) and frac_c <= 0.05,
              f"{ign_cmd} ignitions; θ_end {tc_end:.5f} = θ₀ + {100 * frac_c:.2f}% of the excess (pure decay {predicted:.5f})",
              f"no ignitions, exact τ_θ decay, ≤ 5% excess left after {(k1 - k0) * 0.01:.0f} s"),
        Check("analog", "same phase on the measured ADC values", None,
              f"{ign_c} ignitions; θ_end {th_end:.4f} ({100 * frac_m:.0f}% of the excess left); "
              f"Π_e median {np.median(pin):.2f}, at Π_max on {100 * np.mean(pin >= p['pi_max']):.0f}% of steps",
              "informational: ADC noise on a constant DAC is standardised to unit z and amplified up to Π_max/Π̄ (see notes)"),
        Check("behaviour", "θ never below θ_floor", floor_ok, f"min θ {np.nanmin(th[got]):.4f}", "θ ≥ θ_floor = 0"),
    ], dict(theta_start=th_start, theta_end_measured=th_end, theta_end_commanded=tc_end, tau_fit=tau_fit,
            ignitions_constant_measured=ign_c, ignitions_constant_commanded=ign_cmd)


def e4():
    drive = G.Seg(800, G.pulse(2048, 200, 1200, 40, 10, True), G.gauss())
    segs = [warm(), drive, G.Seg(4000, G.const(), G.const())]
    force = [WARM + j for j in range(30, 800, 40)]           # first sample of every pulse
    return Experiment("E4", "Constant input", "Threshold recovery", segs, BENCH, ev_e4, seed=104, force=force)


# ================================================================== E5
def spearman(a, b):
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def ev_e5(run):
    p = run.exp.params
    on = onsets(run.expected.pulse0)
    on = on[on >= run.exp.warmup]
    w = run.exp.segs[-1].ch0.e
    L = w + 30                                   # response window: pulse + 0.3 s
    forced = set(run.exp.force)
    th, phit, ign = [], [], []
    for k in on:
        if not run.got[k:k + L].all() or any(f in forced for f in range(k, k + L)):
            continue
        th.append(run.impl["theta_eff"][k])
        phit.append(-math.expm1(-p["r_max"] * float(np.sum(run.impl["B_prop"][k:k + L] * run.dt[k:k + L]))))
        ign.append(float(run.impl["B"][k:k + L].any()))
    th, phit, ign = map(np.array, (th, phit, ign))
    rho = spearman(th, phit)
    rng = np.random.default_rng(5)
    null = np.array([spearman(th, rng.permutation(phit)) for _ in range(5000)])
    pval = float((np.sum(null <= rho) + 1) / (len(null) + 1))
    med = np.median(th)
    lo, hi = th <= med, th > med
    amp = run.exp.segs[-1].ch0.c
    return [
        Check("behaviour", "identical stimulus, state-dependent P(hit)", rho <= -0.5 and pval < 0.01,
              f"Spearman ρ(θ_eff at onset, P_hit) = {rho:+.3f}, permutation p = {pval:.4f}, {len(th)} pulses",
              "ρ ≤ −0.5 and p < 0.01 (P_hit = 1 − exp(−r_max·Σ B_t·dt), EQ-OBS-1)"),
        Check("behaviour", "P_hit by state", phit[lo].mean() > phit[hi].mean(),
              f"mean P_hit {phit[lo].mean():.3f} when θ_eff ≤ {med:.2f} vs {phit[hi].mean():.3f} above",
              "lower when θ_eff is higher"),
        Check("behaviour", "observed ignitions by state", None,
              f"{ign[lo].mean():.2f} vs {ign[hi].mean():.2f} (n = {lo.sum()}/{hi.sum()}); the same "
              f"{amp}-code, {w}-sample step on both channels every time", "informational (single draws per pulse)"),
    ], dict(rho=rho, p_value=pval, n_pulses=int(len(th)), p_hit_low=float(phit[lo].mean()), p_hit_high=float(phit[hi].mean()))


def e5():
    stim = G.pulse(2048, 200, 900, 300, 20)                   # 0.2 s step every 3 s, identical on both channels
    segs = [warm(), G.Seg(18000, stim, stim)]
    e = G.expand(105, segs)
    on = onsets(e.pulse0)
    rng = np.random.default_rng([105, 5])
    # vary the state, not the stimulus: a forced ignition 0.1-1 s before ~30% of the pulses
    force = [int(k - rng.integers(10, 100)) for k in on[on >= WARM] if rng.random() < 0.3]
    return Experiment("E5", "Identical repeated stimulus", "State-dependent ignition", segs, BENCH, ev_e5,
                      seed=105, force=force)


# ================================================================== E6
def exactly_once(log, params, dt_arr, got):
    """For every step, how many δ_reset / δ_ref / ρ_retain applications explain the logged update."""
    p = {**R.CORE_DEFAULTS, **params}
    res = dict(ign=0, theta1=0, r1=0, S1=0, nonign_bad=0, ign_bad=[])
    idx = np.flatnonzero(got)
    for j, k in enumerate(idx):
        if j == 0 or idx[j - 1] != k - 1:
            continue
        dt = dt_arr[k]
        lam = R.leak_gain(dt, p["tau_S"])
        th_d, S_d, r_prev = log["theta_decided"][k], log["S_decided"][k], log["r"][k - 1]

        def th_n(n):
            return max(p["theta_floor"], R.decay_step(th_d + n * p["delta_reset"], p["theta0"], dt, p["tau_theta"]))

        def r_n(n):
            return r_prev * math.exp(-(dt / p["tau_ref"])) + n * p["delta_ref"]

        def S_n(n):
            return (1 - lam) * (p["rho_retain"] ** n * S_d) + lam * log["S_inst"][k]

        def which(f, obs):
            errs = [abs(f(n) - obs) for n in (0, 1, 2)]
            best = int(np.argmin(errs))
            unique = sorted(errs)[1] > T.bound(obs)          # candidates must differ by more than the SSOT bound
            return best if errs[best] <= 1e-12 + 1e-12 * abs(obs) and unique else -1

        nt, nr, ns = which(th_n, log["theta"][k]), which(r_n, log["r"][k]), which(S_n, log["S"][k])
        if log["B"][k]:
            res["ign"] += 1
            res["theta1"] += nt == 1
            res["r1"] += nr == 1
            res["S1"] += ns == 1
            if not (nt == nr == ns == 1):
                res["ign_bad"].append(int(k))
        else:
            res["nonign_bad"] += not (nt in (0,) and nr in (0, -1) and ns in (0, -1))
    return res


def ev_e6(run):
    out = []
    forced = np.asarray(run.exp.force)
    fired = int(run.impl["B"][forced].sum())
    out.append(Check("behaviour", "every forced draw ignited", fired == len(forced), f"{fired}/{len(forced)}",
                     "u = 0 forces B = 1"))
    metrics = {}
    for name, lg in (("implementation", run.impl), ("reference", run.ref)):
        r = exactly_once(lg, run.exp.params, run.dt, run.got)
        ok = r["ign"] > 0 and r["theta1"] == r["S1"] == r["r1"] == r["ign"] and not r["ign_bad"]
        out.append(Check("math", f"TC-12 exactly once ({name})", ok,
                         f"{r['ign']} ignitions: one δ_reset {r['theta1']}, one δ_ref {r['r1']}, one ρ_retain {r['S1']}",
                         "every ignition explained by exactly 1 application of each (0 and 2 rejected)"))
        out.append(Check("math", f"no reset without ignition ({name})", r["nonign_bad"] == 0,
                         f"{r['nonign_bad']} unexplained non-ignition steps", "0"))
        metrics[name] = {k: v for k, v in r.items() if k != "ign_bad"}
    k = np.flatnonzero(run.got)
    k = k[1:][np.diff(k) == 1]
    ro = run.impl["theta_eff"][k] - run.impl["theta_decided"][k] - run.impl["r"][k - 1]
    out.append(Check("math", "TC-11 θ_eff is read-out only", float(np.max(np.abs(ro))) <= 1e-12,
                     f"max |θ_eff − θ − r| {np.max(np.abs(ro)):.1e}; θ updates explained without r (above)",
                     "θ_eff = θ + r(t) here, and θ never absorbs r or θ_eff"))
    return out, metrics


def e6():
    segs = [warm(), G.Seg(6000, G.gauss(), G.gauss())]
    force = list(range(WARM + 75, WARM + 6000, 150))
    params = {**BENCH, "delta_ref": 0.2}
    return Experiment("E6", "Forced ignition", "Exactly-once reset (TC-12)", segs, params, ev_e6, seed=106, force=force)


# ================================================================== E7
def ev_e7(run):
    planned = run.expected.dropped
    missing = ~run.got
    extra = int((missing & ~planned).sum())
    lost_planned = int((planned & run.got).sum())
    match = int((missing & planned).sum())
    rej_i = bool((run.impl_rejected == missing).all())
    rej_r = bool((run.ref_rejected == missing).all())
    gaps = onsets(missing.astype(int))
    post = []
    for k in gaps:
        nxt = k + np.argmax(run.got[k:]) if run.got[k:].any() else None
        if nxt is not None:
            post.append(nxt)
    return [
        Check("behaviour", "every injected gap detected", match == int(planned.sum()) and lost_planned == 0,
              f"{match}/{int(planned.sum())} planned samples missing, in {len(gaps)} gaps", "all planned gaps found by index"),
        Check("timing", "no unplanned losses", extra == 0, f"{extra} unplanned", "0 (else: link loss, reported separately)"),
        Check("math", "TC-13 missing sample rejected (implementation)", rej_i and run.impl_rejected_unchanged,
              f"{int(run.impl_rejected.sum())} NaN steps rejected, state unchanged: {run.impl_rejected_unchanged}",
              "NaN input raises; state identical before/after"),
        Check("math", "TC-13 missing sample rejected (reference)", rej_r,
              f"{int(run.ref_rejected.sum())} rejected", "NonFiniteInputError on every missing sample"),
        Check("math", "agreement right after each gap", bool(post) and run.tc04["ok"],
              f"{len(post)} first-samples-after-gap inside the TC-04 match", "TC-04 holds through gaps"),
    ], dict(planned=int(planned.sum()), detected=match, unplanned=extra, gaps=len(gaps))


def e7():
    segs = [warm(), G.Seg(5000, G.gauss(), G.gauss(), drop_every=100, drop_len=3),
            G.Seg(1000, G.gauss(), G.gauss(), drop_every=500, drop_len=50)]
    return Experiment("E7", "Missing samples", "Failure handling (TC-13)", segs, BENCH, ev_e7, seed=107)


# ================================================================== E8
def ev_e8(run):
    p = run.exp.params
    k0, k1 = seg_range(run, 2)
    allm = run.got
    pe, pi = run.impl["pi_e"][allm], run.impl["pi_i"][allm]
    inside = bool(((pe >= p["pi_min"]) & (pe <= p["pi_max"]) & (pi >= p["pi_min"]) & (pi <= p["pi_max"])).all())
    fz = mask_from(run, k0, k1)
    at_max = float(np.mean(run.impl["pi_e"][fz] >= p["pi_max"]))
    lb = -(p["pi_max"] / p["pi_bar_e"] + p["pi_max"] / p["pi_bar_i"]) * M0
    si_min = float(np.nanmin(run.impl["S_inst"][allm]))
    finite = all(np.isfinite(run.impl[k][allm]).all() for k in ("S", "theta", "S_inst", "z_e", "pi_e"))
    late = mask_from(run, k0 + 1500, k1)
    ign_fz = int(run.impl["B"][late].sum())
    unf = mask_from(run, k1, k1 + 50)
    zmax = float(np.nanmax(np.abs(run.impl["z_e"][unf])))
    smax = float(np.nanmax(run.impl["S"][unf]))
    clamp = R.clamp_report([dict(clamp_pi=not (p["pi_min"] < a < p["pi_max"]) or not (p["pi_min"] < b < p["pi_max"]),
                                 clamp_ne=False) for a, b in zip(pe, pi)])
    return [
        Check("behaviour", "TC-10 precision bounds", inside, f"Π_e {pe.min():.3f}..{pe.max():.3f}, Π_i {pi.min():.3f}..{pi.max():.3f}",
              "both inside [0.1, 10] at every step"),
        Check("behaviour", "clamp engages on the frozen channel", at_max >= 0.3,
              f"Π_e at Π_max on {100 * at_max:.0f}% of frozen steps", "≥ 30% (Σ_e decays with T_e = 5 s)"),
        Check("behaviour", "S_inst bounded below", si_min >= lb - 1e-9, f"min {si_min:.3f}", f"≥ −(Π_max/Π̄ₑ + Π_max/Π̄ᵢ)·m₀ = {lb:.3f}"),
        Check("math", "TC-13 all states finite", finite, str(finite), "no NaN/Inf from a zero-variance window"),
        Check("behaviour", "ignitions in the settled frozen phase", None, f"{ign_fz}", "informational (drive is negative)"),
        Check("behaviour", "first samples after unfreezing", None, f"max |z_e| {zmax:.3g}, max S {smax:.3g}",
              "informational: σ_ref ≈ 0 makes z ≈ ε/ε_stab; finite, but large (see notes)"),
    ], dict(pi_at_max=at_max, S_inst_min=si_min, z_after_unfreeze=zmax, S_after_unfreeze=smax, **clamp)


def e8():
    segs = [warm(), G.Seg(2000, G.gauss(), G.gauss()),
            G.Seg(2500, G.gauss(), G.gauss(), flags=G.F_FREEZE0), G.Seg(2000, G.gauss(), G.gauss())]
    return Experiment("E8", "Frozen sensor", "Precision bounds (TC-10)", segs, BENCH, ev_e8, seed=108)


# ================================================================== E9
E9_BLOCKS = [(5000, 0), (10000, 0), (20000, 0), (10000, 3000)]     # (period_us, jitter_us)


def window_probs(bp_t, bp, t0, t1, dt, r_max):
    """Propensity B(t) held piecewise constant from its measured samples; resampled on a grid of step dt
    over [t0, t1). Returns (hazard P(≥1), hazard E[count], Bernoulli P(≥1), Bernoulli E[count])."""
    grid = np.arange(t0, t1 - 1e-12, dt)
    b = bp[np.searchsorted(bp_t, grid, side="right") - 1]
    ph = -np.expm1(-r_max * b * dt)
    return (float(-np.expm1(np.sum(np.log1p(-ph)))), float(ph.sum()),
            float(-np.expm1(np.sum(np.log1p(-np.minimum(b, 1 - 1e-15))))), float(b.sum()))


def ev_e9(run):
    p = run.exp.params
    out, rows = [], []
    dts = run.dt[run.got]
    out.append(Check("timing", "EQ-STEP-1 for every measured dt", bool((dts <= 0.03 + 1e-12).all()),
                     f"dt {dts.min() * 1e3:.2f}..{dts.max() * 1e3:.2f} ms", "dt ≤ min(τ_S, τ_θ, T)/10 = 30 ms"))
    # (1) the sampler itself: one measured propensity trajectory, three step sizes
    k0, k1 = seg_range(run, 1)                                   # the 5 ms block is the finest
    sel = np.flatnonzero(run.got[k0:k1]) + k0
    t = (run.t_us[sel] - run.t_us[sel[0]]) * 1e-6
    bp = run.impl["B_prop"][sel]
    on = onsets(run.expected.pulse0[k0:k1]) + k0
    on_t = (run.t_us[on] - run.t_us[sel[0]]) * 1e-6
    res = {dt: np.array([window_probs(t, bp, a, b, dt, p["r_max"]) for a, b in zip(on_t[:-1], on_t[1:])]).mean(axis=0)
           for dt in (0.005, 0.01, 0.02)}
    hz = [res[d][0] for d in res]
    hc = [res[d][1] for d in res]
    bc = [res[d][3] for d in res]
    out += [
        Check("math", "TC-06 hazard sampler: P(≥1 ignition per 2 s window)", max(hz) / min(hz) <= 1.03,
              " / ".join(f"{d * 1e3:g} ms {res[d][0]:.4f}" for d in res) + f" (spread ×{max(hz) / min(hz):.4f})",
              "same measured propensity resampled at 5/10/20 ms: spread ≤ ×1.03"),
        Check("math", "TC-06 hazard sampler: expected ignitions per window", max(hc) / min(hc) <= 1.03,
              " / ".join(f"{d * 1e3:g} ms {res[d][1]:.4f}" for d in res), "spread ≤ ×1.03"),
        Check("math", "TC-06 negative control: per-step Bernoulli(B_t)", bc[0] / bc[2] >= 3.0,
              " / ".join(f"{d * 1e3:g} ms {res[d][3]:.3f}" for d in res) + f" expected ignitions (×{bc[0] / bc[2]:.2f})",
              "not dt-invariant: 5 ms / 20 ms ≥ 3 (ideal 4)"),
    ]
    # (2) the full model on the physical signal at each step size
    for i, (per, jit) in enumerate(E9_BLOCKS):
        k0, k1 = seg_range(run, i + 1)
        on = onsets(run.expected.pulse0[k0:k1]) + k0
        on = on[on >= k0 + int(5e6 / per)]
        haz, emp, sd = [], [], []
        for a, b in zip(on[:-1], on[1:]):
            if not run.got[a:b].all():
                continue
            haz.append(-math.expm1(-p["r_max"] * float(np.sum(run.impl["B_prop"][a:b] * run.dt[a:b]))))
            emp.append(float(run.impl["B"][a:b].any()))
        base = mask_from(run, k0 + int(5e6 / per), k1) & (run.expected.pulse0 == 0)
        rows.append(dict(period_ms=per / 1000, jitter_ms=jit / 1000, windows=len(haz), hazard=float(np.mean(haz)),
                         empirical=float(np.mean(emp)), S_sd_baseline=float(np.std(run.impl["S"][base]))))
    out += [
        Check("behaviour", "full model on the measured signal: P_hit per window", None,
              " / ".join(f"{r['period_ms']:g}{'±3' if r['jitter_ms'] else ''} ms {r['hazard']:.3f}" for r in rows),
              "informational: see the S noise line below"),
        Check("behaviour", "baseline SD of S by step size", None,
              " / ".join(f"{r['period_ms']:g}{'±3' if r['jitter_ms'] else ''} ms {r['S_sd_baseline']:.3f}" for r in rows),
              "informational: per-sample white input gives Var(S) ∝ λ ∝ dt (a property of the input, not the sampler)"),
        Check("behaviour", "observed ignition fraction per window", None,
              " / ".join(f"{r['period_ms']:g}{'±3' if r['jitter_ms'] else ''} ms {r['empirical']:.2f} (n={r['windows']})" for r in rows),
              "informational"),
    ]
    return out, dict(sampler={f"{d * 1e3:g}ms": list(map(float, res[d])) for d in res}, blocks=rows)


def e9():
    segs = [warm()]
    for per, jit in E9_BLOCKS:
        spp = int(2e6 / per)                                 # one 0.2 s pulse every 2 s, in samples
        segs.append(G.Seg(int(40e6 / per), G.pulse(1748, 200, 1500, spp, max(1, spp // 10), False), G.gauss(),
                          period_us=per, jitter_us=jit))
    params = {**BENCH, "delta_reset": 0.0}
    return Experiment("E9", "Variable integration step", "Hazard invariance (TC-06)", segs, params, ev_e9,
                      seed=109, dt_mode="measured")


# ================================================================== E10
def ev_e10(run):
    out, n = [], run.n
    idx = np.flatnonzero(run.got)
    first, last = idx[: len(idx) // 10], idx[-len(idx) // 10:]

    keys = ("S", "theta", "z_e", "z_i", "S_inst", "B_prop", "s2_e", "s2_i")
    scale = {k_: float(np.nanstd(run.ref[k_][run.got])) or 1.0 for k_ in keys}

    def maxerr(sel):          # error in units of each variable's own SD over the run
        return max(float(np.max(np.abs(run.impl[k_][sel] - run.ref[k_][sel]))) / scale[k_] for k_ in keys)

    e_first, e_last = maxerr(first), maxerr(last)
    out.append(Check("math", "no error growth over the run", e_last <= max(10 * e_first, 1e-12),
                     f"max |impl − ref| / SD: first 10% {e_first:.1e}, last 10% {e_last:.1e}", "last ≤ 10× first"))
    t = run.t_us[run.got]
    k = np.flatnonzero(run.got)
    cons = np.diff(k) == 1
    iv = np.diff(t)[cons]
    dev = np.abs(iv - P10)
    p99, mx = float(np.percentile(dev, 99)), float(dev.max())
    ov = run.end["overruns"]
    out.append(Check("timing", "sample clock", p99 <= 500 and ov == 0,
                     f"|interval − 10 ms|: p99 {p99:.0f} µs, max {mx:.0f} µs; overruns {ov}", "p99 ≤ 500 µs, 0 overruns"))
    lost = int((~run.got).sum())
    out.append(Check("timing", "link losses", lost == 0, f"{lost} of {n} samples", "0"))
    st = run.step_us[run.got]
    out.append(Check("timing", "host compute per step (implementation)", float(np.percentile(st, 99)) < 0.2 * P10,
                     f"median {np.median(st):.0f} µs, p99 {np.percentile(st, 99):.0f} µs, max {st.max():.0f} µs",
                     "p99 < 20% of the 10 ms period"))
    span_mcu = (t[-1] - t[0]) * 1e-6
    out.append(Check("timing", "duration", None, f"{span_mcu / 60:.1f} min of MCU time, {run.wall_s / 60:.1f} min wall",
                     "informational"))
    finite = all(np.isfinite(run.impl[k_][run.got]).all() for k_ in ("S", "theta", "S_inst"))
    out.append(Check("math", "TC-13 finite and θ ≥ θ_floor throughout", finite and bool((run.impl["theta"][run.got] >= 0).all()),
                     str(finite), "no NaN/Inf, θ ≥ 0"))
    return out, dict(err_first=e_first, err_last=e_last, interval_p99_us=p99, interval_max_us=mx, overruns=ov,
                     lost=lost, step_us_p99=float(np.percentile(st, 99)))


def e10(minutes=10.0):
    n = int(minutes * 6000)
    segs = [warm(), G.Seg(n, G.rpulse(2048, 200, 700, 100, 400, 10), G.gauss())]
    return Experiment("E10", "Long-duration operation", "Numerical stability and timing", segs, BENCH, ev_e10, seed=110)


NOTES = {
    "E0": "Every later experiment feeds the measured codes to both models, so these analogue errors cannot cause a "
          "math-layer failure; they only appear in the 'analogue effect' lines.",
    "E4": "The pass/fail recovery check uses the commanded DAC codes, which are exactly constant. On the measured "
          "codes the same phase is not constant: the ADC still sees 1 to 2 codes of noise. EQ-STD-1 rescales that "
          "noise to unit z, and because its variance is tiny, Π = 1/Σ climbs to Π_max = 10, so Π_rel amplifies it "
          "tenfold and ignitions keep firing. This is the model doing what its equations say with a real sensor; "
          "it argues for declaring a sensor noise floor (or a calibrated Π̄) in any hardware protocol.",
    "E8": "After a frozen stretch the reference window has σ_ref ≈ 0, so the first new sample gives "
          "z ≈ ε/ε_stab (order 10⁷ to 10⁸). The core stays finite and both implementations agree, but S jumps by the "
          "same order. ε_stab is a division guard, not a scale; a protocol that can see stuck sensors should gate "
          "them before standardisation.",
    "E9": "The sampler checks resample one measured propensity trajectory, so they isolate EQ-HAZARD-1. The full "
          "model at different dt is not expected to match exactly: the bench input is white per sample, so the "
          "variance of S scales with λ ≈ dt/τ_S (the baseline SD line shows the square-root law), and more S noise "
          "means more threshold crossings.",
}


def all_experiments(long_minutes=10.0):
    return [e0(), e1(), e2(), e3(), e4(), e5(), e6(), e7(), e8(), e9(), e10(long_minutes)]
