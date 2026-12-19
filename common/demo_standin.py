"""demo_standin.py - NOT APGI v1.2. Demonstration stand-in kept for C5 only.

No app that reports APGI results may import this file: every APGI computation goes
through common/apgi_adapter.py, which calls the pinned reference apgi_ref.core_step.
(Formerly common/apgi_core.py.) This is a stand-in with the structure of the APGI model
(z_e, z_i, Pi^e, Pi^i_eff, S_t, theta_t, B_t). Your own update lines live in
apgi_qrb2210_host.cpp. Replace the bodies of `instantaneous_surprise`,
`drift_S`, `drift_theta` and `hazard` with your exact equations; nothing else
in the apps depends on their form.

Numerics
  * Euler-Maruyama with a fixed 1 ms step on *MCU time* (not wall-clock time).
  * Ignition is drawn from a hazard rate: p = 1 - exp(-lambda * dt), so the
    ignition rate does not change when dt changes. If APGI defines B_t as a
    Bernoulli draw per native step, put that rule in `hazard` and keep dt equal
    to the native step instead.
  * Every random number comes from one numpy Generator seeded by `seed`, so a
    recorded input file replayed with the same seed gives identical output.
"""
import math
from dataclasses import dataclass, asdict

import numpy as np


@dataclass
class APGIParams:
    dt: float = 1e-3            # s, Euler-Maruyama step
    tau_S: float = 0.30         # s, surprise leak time constant
    sigma_S: float = 0.05       # surprise noise (per sqrt(s))
    theta_0: float = 0.55       # resting threshold
    tau_theta: float = 12.0     # s, threshold relaxation (build plan Phase 6)
    sigma_theta: float = 0.01   # threshold noise (per sqrt(s))
    delta_reset: float = 0.15   # refractory jump of theta after ignition
    t_refractory: float = 0.25  # s, absolute refractory period
    lambda_max: float = 20.0    # 1/s, maximum ignition hazard
    temp: float = 0.05          # softness of the hazard sigmoid
    pi_e: float = 1.0           # exteroceptive precision (fixed here; A5 learns it)
    pi_i: float = 1.0           # interoceptive precision
    beta_sm: float = 1.0        # somatic-marker gain applied through the dial
    norm_alpha: float = 0.01    # running-normalisation rate per sample
    s_scale: float = 0.25       # maps z-units to the 0..1 range of theta


class RunningNorm:
    """Exponentially weighted mean/variance; returns a z-score."""

    def __init__(self, alpha, var_floor=0.01):
        self.a = alpha
        self.floor = var_floor          # caps |z| for near-constant inputs (e.g. touch at rest)
        self.mu = 0.0
        self.var = 1.0
        self.n = 0

    def update(self, x):
        self.n += 1
        a = max(self.a, 1.0 / self.n)            # fast start
        d = x - self.mu
        self.mu += a * d
        self.var = (1 - a) * (self.var + a * d * d)
        return (x - self.mu) / math.sqrt(max(self.var, self.floor))


class APGIModel:
    def __init__(self, params=None, seed=12345):
        self.p = params or APGIParams()
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.S = 0.0
        self.theta = self.p.theta_0
        self.t = 0.0                    # model time, s
        self.last_ign_t = -1e9
        self.n_ign = 0
        self.ne = RunningNorm(self.p.norm_alpha)
        self.ni = RunningNorm(self.p.norm_alpha)
        self._prev_extero = None
        self.z_e = self.z_i = self.pi_i_eff = self.s_inst = 0.0

    # ---- replace these four with your exact APGI equations -----------------
    def instantaneous_surprise(self, extero, intero, dial):
        dx = 0.0 if self._prev_extero is None else abs(extero - self._prev_extero)
        self._prev_extero = extero
        self.z_e = self.ne.update(dx)
        self.z_i = self.ni.update(intero)
        self.pi_i_eff = self.p.pi_i * math.exp(self.p.beta_sm * (dial - 0.5))
        s = self.p.pi_e * max(self.z_e, 0.0) + self.pi_i_eff * abs(self.z_i)
        return self.p.s_scale * s

    def drift_S(self, S, s_inst):
        return (-S + s_inst) / self.p.tau_S

    def drift_theta(self, theta):
        return -(theta - self.p.theta_0) / self.p.tau_theta

    def hazard(self, S, theta):
        x = (S - theta) / self.p.temp
        return self.p.lambda_max / (1.0 + math.exp(-max(min(x, 50.0), -50.0)))
    # -------------------------------------------------------------------------

    def advance(self, n_steps, s_inst):
        """Integrate n_steps of dt with s_inst held constant. Returns ignition times."""
        p = self.p
        sq = math.sqrt(p.dt)
        ignitions = []
        noise = self.rng.standard_normal((n_steps, 2))
        u = self.rng.random(n_steps)
        for k in range(n_steps):
            self.S += p.dt * self.drift_S(self.S, s_inst) + p.sigma_S * sq * noise[k, 0]
            self.theta += p.dt * self.drift_theta(self.theta) + p.sigma_theta * sq * noise[k, 1]
            self.t += p.dt
            if self.t - self.last_ign_t >= p.t_refractory:
                prob = 1.0 - math.exp(-self.hazard(self.S, self.theta) * p.dt)
                if u[k] < prob:
                    self.theta += p.delta_reset
                    self.last_ign_t = self.t
                    self.n_ign += 1
                    ignitions.append(self.t)
        return ignitions

    def step_sample(self, mcu_dt_ms, extero, intero, dial, s_inst=None):
        """One MCU sample: compute S_inst (unless given), then integrate the elapsed MCU time."""
        if s_inst is None:
            s_inst = self.instantaneous_surprise(extero, intero, dial)
        self.s_inst = s_inst
        n = max(1, int(round(mcu_dt_ms * 1e-3 / self.p.dt)))
        n = min(n, 1000)                 # a gap over 1 s is a link dropout: cap it
        return self.advance(n, s_inst)

    def meta(self):
        d = asdict(self.p)
        d["seed"] = self.seed
        d["core"] = "demo_standin.py (NOT APGI v1.2)"
        return d
