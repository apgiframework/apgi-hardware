"""The original draft regulator (23 Dec 2026), kept unchanged in logic as the comparison baseline
for replay.py. Do not use it in an agent: it can refuse explicit requests, fires on steady terse
users and locks itself out under sustained distress (see README.md)."""
from dataclasses import dataclass

def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))

@dataclass
class AgentState:
    u: float = 0.5
    e: float = 0.0
    b: float = 1.0
    b_max: float = 1.0
    baseline_conciseness: float = 0.75
    cooldown_turns: int = 0

@dataclass
class TurnSignals:
    syntax_abruptness: float
    latency_surprise: float
    ambiguity: float
    explicit_support_req: bool
    user_stabilized: bool

def step_regulator(state: AgentState, sig: TurnSignals):
    u_target = clamp(0.65 * sig.ambiguity + 0.35 * (1.0 - sig.latency_surprise), 0.05, 0.95)
    state.u = clamp(0.7 * state.u + 0.3 * u_target, 0.0, 1.0)
    delta_e = 0.6 * sig.syntax_abruptness + 0.4 * sig.latency_surprise
    state.e = max(0.0, 0.75 * state.e + delta_e)
    if sig.user_stabilized or sig.explicit_support_req:
        state.b = clamp(state.b + (0.35 if sig.explicit_support_req else 0.15), 0.0, state.b_max)
    pi_t = clamp(1.2 / (1.0 + 1.5 * state.u), 0.2, 2.5)
    theta_t = (0.85 + 0.65 * state.u + 0.80 * (1.0 - state.b / max(state.b_max, 1e-6))
        - (1.20 if sig.explicit_support_req else 0.0))
    can_ignite = (state.cooldown_turns == 0) or sig.explicit_support_req
    ignite = int(can_ignite and (pi_t * state.e > theta_t) and (state.b >= 0.25))
    if ignite:
        mode = "CALIBRATED_SUPPORT"
        state.b = clamp(state.b - 0.35, 0.0, state.b_max)
        state.e *= 0.4
        state.cooldown_turns = 2
    else:
        mode = "GROUNDED_NEUTRAL"
        if state.cooldown_turns > 0:
            state.cooldown_turns -= 1
    target_conciseness = 0.45 if mode == "CALIBRATED_SUPPORT" else 0.85
    state.baseline_conciseness = 0.95 * state.baseline_conciseness + 0.05 * target_conciseness
    return mode, dict(pi_t=pi_t, theta_t=theta_t, score=pi_t*state.e, u=state.u, e=state.e, b=state.b, ignite=ignite)
