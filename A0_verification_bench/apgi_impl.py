"""apgi_impl.py - streaming implementation of the APGI v1.2 minimal core (SSOT §10).

This is the *implementation under test* of the A0 bench. It is written for a
real-time host loop, independently of apgi_ref.py:

  * object state instead of dict copies, no per-step list copies;
  * O(1) sliding reference windows (deques with pivot-shifted running sums,
    re-summed every RESUM steps or when cancellation is detected);
  * a per-step dt argument, so measured MCU intervals can drive it.

It implements the same equations and the same 15-step order as SSOT §10 and
must agree with apgi_ref.core_step within tolerance (TC-04). It never writes
θ_eff back into θ (TC-11) and applies δ_reset, δ_ref and ρ_retain once per
ignition (TC-12). NaN/Inf inputs raise and leave the state unchanged (TC-13).
"""
from __future__ import annotations

import math
from collections import deque
import numpy as np

M0 = math.sqrt(2.0 / math.pi)
RESUM = 64           # re-summation period (steps); 512 drifted past the SSOT TC-18 bound on E4

DEFAULTS = dict(
    dt=0.01, tau_S=0.3, theta0=0.35, tau_theta=20.0, theta_floor=0.0,
    eta_theta=0.0, delta_reset=0.0, rho_retain=0.3, gamma_sig=5.0, r_max=1.0,
    c1=0.0, c2=0.0, v1=0.0, v2=0.0, g_ach=1.0, g_ne=1.0, gamma_ne=0.0,
    beta_da=0.0, beta_5ht=0.0, kappa_up=0.0, u_urg=0.0,
    tau_ref=0.3, delta_ref=0.0, pi_min=0.1, pi_max=10.0, pi_bar_e=1.0, pi_bar_i=1.0,
    eta_pred_e=0.0, eta_pred_i=0.0, T_e=5.0, T_i=10.0, eps_stab=1e-8,
)


class RejectedInput(ValueError):
    """A NaN/Inf (or non-numeric) input; the step was not applied."""


class _Window:
    """Sliding window of past errors with O(1) population mean/SD."""

    def __init__(self):
        self.w = deque()
        self.pivot = 0.0
        self.s1 = 0.0
        self.s2 = 0.0
        self.since = 0

    def _resum(self):
        n = len(self.w)
        if n:
            self.pivot = math.fsum(self.w) / n
            # NumPy reductions change summation order; TC-18 and board timing must be checked.
            d = np.asarray(self.w, dtype=np.float64) - self.pivot
            self.s1 = float(np.sum(d))
            self.s2 = float(np.dot(d, d))
        else:
            self.pivot = self.s1 = self.s2 = 0.0
        self.since = 0

    def stats(self):
        n = len(self.w)
        if n < 2:
            return 0.0, 1.0
        m1, ms = self.s1 / n, self.s2 / n
        var = ms - m1 * m1
        if var <= 1e-4 * ms:
            # The pivot has drifted far from the window mean: var would keep < 12 good digits.
            # Re-pivot on the current window (O(n), only while this condition holds).
            self._resum()
            m1, ms = self.s1 / n, self.s2 / n
            var = ms - m1 * m1
        if var <= 1e-12 * (ms + self.pivot * self.pivot) + 1e-300:
            # (Near-)constant window: use the defining two-pass formula in window order (EQ-STD-1).
            mu = sum(self.w) / n
            return mu, math.sqrt(sum((v - mu) ** 2 for v in self.w) / n)
        return self.pivot + m1, math.sqrt(var)

    def push(self, eps, cap):
        self.w.append(eps)
        d = eps - self.pivot
        self.s1 += d
        self.s2 += d * d
        while len(self.w) > cap:
            o = self.w.popleft() - self.pivot
            self.s1 -= o
            self.s2 -= o * o
        self.since += 1
        if self.since >= RESUM:
            self._resum()


def _logistic(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def _clip(lo, hi, x):
    return lo if x < lo else hi if x > hi else x


class ApgiCore:
    def __init__(self, params=None):
        self.p = {**DEFAULTS, **(params or {})}
        p = self.p
        self.S = 0.0
        self.theta = p["theta0"]
        self.r = 0.0
        self.B_prev = 0
        self.xhat_e = self.xhat_i = 0.0
        self.mu_e, self.s2_e, self.mu_i, self.s2_i = 0.0, 1.0, 0.0, 1.0
        self.win_e, self.win_i = _Window(), _Window()
        self.steps = 0
        self.ignitions = 0

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _finite(name, x):
        if isinstance(x, bool) or not isinstance(x, (int, float)) and not hasattr(x, "__float__"):
            raise RejectedInput(f"{name} is not a number")
        x = float(x)
        if not math.isfinite(x):
            raise RejectedInput(f"{name} = {x!r}")
        return x

    def snapshot(self):
        """Hashable copy of the full state (used to prove a rejected step changed nothing)."""
        return (self.S, self.theta, self.r, self.B_prev, self.xhat_e, self.xhat_i, self.mu_e, self.s2_e,
                self.mu_i, self.s2_i, tuple(self.win_e.w), tuple(self.win_i.w))

    # -- one step ------------------------------------------------------------
    def step(self, x_e, x_i, u, dt=None):
        """Advance one sample. u is the uniform draw of the hazard sampler (0 forces, 1 blocks)."""
        x_e, x_i, u = self._finite("x_e", x_e), self._finite("x_i", x_i), self._finite("u", u)
        p = self.p
        dt = p["dt"] if dt is None else self._finite("dt", dt)
        if dt <= 0:
            raise RejectedInput(f"dt = {dt}")
        es = p["eps_stab"]
        # 2  signed errors against the previous predictions
        eps_e = x_e - self.xhat_e
        eps_i = x_i - self.xhat_i
        # 3  standardise against windows that do not yet contain eps(t)
        me, se = self.win_e.stats()
        mi, si = self.win_i.stats()
        z_e = (eps_e - me) / (se + es)
        z_i = (eps_i - mi) / (si + es)
        # 4  precision from the separate EMA variance, clamped
        lo, hi = p["pi_min"], p["pi_max"]
        pi_e = _clip(lo, hi, 1.0 / (self.s2_e + es))
        pi_i = _clip(lo, hi, 1.0 / (self.s2_i + es))
        # 5  NE clamp, neuromodulatory gains, DA bias
        g_ne, gam = p["g_ne"], p["gamma_ne"]
        if gam and abs(gam) * g_ne > 0.5:
            g_ne = 0.5 / abs(gam)
        pi_e_eff = _clip(lo, hi, p["g_ach"] * pi_e)
        pi_i_eff = _clip(lo, hi, g_ne * pi_i)
        z_i_eff = z_i + p["beta_da"]
        # 6  centred drive
        s_inst = (pi_e_eff / p["pi_bar_e"]) * (abs(z_e) - M0) + (pi_i_eff / p["pi_bar_i"]) * (abs(z_i_eff) - M0)
        # 7  effective threshold, read-out only
        th_eff = self.theta * (1.0 + gam * g_ne) * (1.0 - p["kappa_up"] * 0.0) + self.r + p["beta_5ht"] - p["u_urg"]
        # 8-9  propensity from the existing S, then the dt-invariant hazard draw
        b_prop = _logistic(p["gamma_sig"] * (self.S - th_eff))
        B = 1 if u < -math.expm1(-(p["r_max"] * b_prop * dt)) else 0
        # 10  cost, value, allostatic step, exact decay, floor
        C = p["c1"] * self.S + p["c2"] * self.B_prev
        V = p["v1"] * abs(z_e) + p["v2"] * abs(z_i_eff)
        th_new = self.theta + p["eta_theta"] * (C - V) + p["delta_reset"] * B
        theta_decided, S_decided = self.theta, self.S
        self.theta = max(p["theta_floor"], p["theta0"] + (th_new - p["theta0"]) * math.exp(-(dt / p["tau_theta"])))
        # 11  refractory term
        self.r = self.r * math.exp(-(dt / p["tau_ref"])) + p["delta_ref"] * B
        # 12  reset, exactly once
        if B:
            self.S *= p["rho_retain"]
            self.ignitions += 1
        # 13  leaky accumulation
        lam = -math.expm1(-(dt / p["tau_S"]))
        self.S = (1.0 - lam) * self.S + lam * s_inst
        # 14  statistics (EMA residual uses the pre-update mean), windows, predictions
        a_e = -math.expm1(-(dt / p["T_e"]))
        a_i = -math.expm1(-(dt / p["T_i"]))
        self.s2_e = (1.0 - a_e) * self.s2_e + a_e * (eps_e - self.mu_e) ** 2
        self.mu_e = (1.0 - a_e) * self.mu_e + a_e * eps_e
        self.s2_i = (1.0 - a_i) * self.s2_i + a_i * (eps_i - self.mu_i) ** 2
        self.mu_i = (1.0 - a_i) * self.mu_i + a_i * eps_i
        self.win_e.push(eps_e, max(2, round(p["T_e"] / dt)))
        self.win_i.push(eps_i, max(2, round(p["T_i"] / dt)))
        self.xhat_e += p["eta_pred_e"] * pi_e * eps_e
        self.xhat_i += p["eta_pred_i"] * pi_i * eps_i
        # 15
        self.B_prev = B
        self.steps += 1
        for k, v in (("S", self.S), ("theta", self.theta), ("s2_e", self.s2_e), ("s2_i", self.s2_i)):
            if not math.isfinite(v):
                raise OverflowError(f"non-finite {k} after step {self.steps}")
        return dict(eps_e=eps_e, eps_i=eps_i, z_e=z_e, z_i=z_i, pi_e=pi_e, pi_i=pi_i, pi_e_eff=pi_e_eff,
                    pi_i_eff=pi_i_eff, S_inst=s_inst, theta_eff=th_eff, B_prop=b_prop, B=B,
                    S_decided=S_decided, theta_decided=theta_decided,
                    S=self.S, theta=self.theta, r=self.r, mu_e=self.mu_e, s2_e=self.s2_e,
                    mu_i=self.mu_i, s2_i=self.s2_i)
