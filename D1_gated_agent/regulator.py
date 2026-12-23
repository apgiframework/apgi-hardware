"""D1 turn-level policy regulator. An engineering rule inspired by APGI; NOT APGI v1.2.

It does not call apgi_ref.core_step and its output is never an APGI result. It decides the tone
of one reply before any language model writes. Constants come from POLICY-V0.json: hand-set
starting values, not fitted and not validated.

Order of decisions (first match wins):
  1. safety flag              SAFETY    fixed, human-written reply; no gate, no budget
  2. explicit request         SUPPORT   always honoured, costs no budget
  3. gate open + distress cue CHECK_IN  one short unsolicited acknowledgement; costs budget
  4. otherwise                NEUTRAL

The gate responds to magnitude only. Direction comes from the separate distress cue, because a
user who suddenly relaxes is as surprising as one who suddenly struggles.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass, replace

M0 = math.sqrt(2 / math.pi)              # E|z| for standard-normal z: ordinary variation averages to 0
MODES = ("SAFETY", "SUPPORT", "CHECK_IN", "NEUTRAL")
POLICY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "POLICY-V0.json")


@dataclass(frozen=True)
class Params:
    leak: float                          # evidence leak per turn
    theta0: float                        # threshold with a full budget
    w_budget: float                      # threshold rise when the budget is empty
    alpha_u: float                       # how strongly uncertainty lowers precision
    beta_u: float                        # update rate of the uncertainty estimate
    alpha_slow: float                    # update rate of this user's style baseline
    sd_floor: float                      # smallest style spread used for scaling
    distress_sd: float                   # scale of the distress cue
    distress_min: float                  # cue needed before an unsolicited check-in
    z_max: float
    cost: float                          # budget spent per check-in
    recharge: float                      # budget regained every turn, unconditionally
    cooldown: int                        # turns without a check-in after one
    warmup: int                          # turns spent learning the user's style first
    retain: float                        # evidence kept after a check-in


def params_sha256(params: dict) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load_params(path: str = POLICY) -> Params:
    """Read the policy manifest; refuse it if the values were edited without a new hash."""
    with open(path, encoding="utf-8") as f:
        m = json.load(f)
    if params_sha256(m["params"]) != m["params_sha256"]:
        raise ValueError(f"{m['id']}: params_sha256 mismatch - corrupted, or edited without re-hashing")
    return Params(**m["params"])


@dataclass(frozen=True)
class State:
    n: int = 0                           # turns seen
    S: float = 0.0                       # accumulated evidence
    u: float = 0.3                       # uncertainty
    b: float = 1.0                       # budget for unsolicited check-ins, 0 to 1
    cool: int = 0
    mu: float = 0.3                      # this user's usual style score, and its variance
    var: float = 0.04


@dataclass(frozen=True)
class Turn:
    abruptness: float                    # [0, 1]
    latency: float = 0.0                 # [0, 1]
    ambiguity: float = 0.0               # [0, 1]
    distress: float = 0.0                # [0, 1] content cue: stated frustration, repeated failure
    request: bool = False
    safety: bool = False


def step(s: State, t: Turn, p: Params) -> tuple[State, str, dict]:
    """One turn. Returns (new state, mode, log). A rejected turn raises and changes nothing."""
    for name in ("abruptness", "latency", "ambiguity", "distress"):
        v = getattr(t, name)
        if not (math.isfinite(v) and 0.0 <= v <= 1.0):
            raise ValueError(f"{name} must be finite and in [0, 1], got {v!r}")
    style = 0.6 * t.abruptness + 0.4 * t.latency
    # score against this user's earlier turns; the current turn is not in its own reference
    z_style = (style - s.mu) / max(math.sqrt(s.var), p.sd_floor)
    z_style = max(-p.z_max, min(p.z_max, z_style))
    z_distress = t.distress / p.distress_sd
    u = (1 - p.beta_u) * s.u + p.beta_u * t.ambiguity
    precision = 1.0 / (1.0 + p.alpha_u * u)
    # style evidence is floored at 0: a user whose usual style is already tense gives z_style near 0,
    # and that must not cancel a steady distress cue
    drive = precision * (max(0.0, abs(z_style) - M0) + (z_distress - M0))
    S = (1 - p.leak) * s.S + p.leak * drive
    b = min(1.0, s.b + p.recharge)
    theta = p.theta0 + p.w_budget * (1.0 - b)
    gate = S > theta and s.cool == 0 and s.n >= p.warmup and b >= p.cost
    log = dict(S=S, theta=theta, precision=precision, u=u, b=b, z_style=z_style, gate=int(gate))

    cool = max(0, s.cool - 1)
    if t.safety:
        mode = "SAFETY"
    elif t.request:
        mode = "SUPPORT"
    elif gate and t.distress >= p.distress_min:
        mode = "CHECK_IN"
        b, S, cool = b - p.cost, S * p.retain, p.cooldown
    else:
        mode = "NEUTRAL"
    d = style - s.mu                     # slow baseline, updated after the decision
    new = replace(s, n=s.n + 1, S=S, u=u, b=b, cool=cool, mu=s.mu + p.alpha_slow * d,
                  var=(1 - p.alpha_slow) * (s.var + p.alpha_slow * d * d))
    log.update(mode=mode, b_after=b, S_after=S)
    return new, mode, log


def rehash(path: str = POLICY) -> None:
    with open(path, encoding="utf-8") as f:
        m = json.load(f)
    m["params_sha256"] = params_sha256(asdict(Params(**m["params"])))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    import sys
    if "--rehash" in sys.argv:
        rehash()
    print(load_params())
