"""sensor_states.py - acquisition-layer channel classifier (master plan "Sensor states", rule 14).

One state per channel per frame, logged with every row. Only the acquisition
layer decides whether a reading reaches the model; the model is never changed
to cope with a bad sensor (no variance floor, no z clipping).

    VALID_CHANGING   passes range and freshness checks             -> model
    VALID_CONSTANT   variance at the ADC noise floor measured in    -> model; clamp
                     calibration (a healthy sensor on a constant       occupancy reported
                     quantity)
    SUSPECT_FROZEN   bit-identical readings beyond the declared run -> gap; diagnostic
                     length, or variance below the noise floor         stimulus requested
    DEFECTIVE        failed the diagnostic (or no diagnostic exists -> gap (excluded)
                     and it stayed frozen for diag_timeout samples)
    MISSING          no fresh reading (valid bit clear, no echo)    -> gap; age recorded,
                                                                       never mapped to a number
    SATURATED        at an ADC rail                                 -> gap (declared handling)
    RECONNECTED      valid again after DEFECTIVE or MISSING         -> model, in a new segment

Digital channels (touch) are VALID_CHANGING / VALID_CONSTANT / MISSING only:
a binary input at rest is legitimately bit-identical.

Flat/rest handling (input map key "constant_handling", per channel or one value):
    "model" (default)  VALID_CONSTANT reaches the model, as before. Known consequences
                       (A0 E4, E8): ADC noise on a constant input drives precision to its
                       clamp, and a channel that starts changing after rest gives z near 1e8.
    "gap"              VALID_CONSTANT is held back like a gap, so the model pauses (within
                       the gap limit) and resumes in a new segment when the channel changes
                       again. The model is not altered: no floor, no clipping. With a
                       two-channel core this pauses the whole model while EITHER channel
                       rests, so it suits runs where rest is the exception.
"""
from __future__ import annotations

from collections import deque

VALID_CHANGING = "valid_changing"
VALID_CONSTANT = "valid_constant"
SUSPECT_FROZEN = "suspect_frozen"
DEFECTIVE = "defective"
MISSING = "missing"
SATURATED = "saturated"
RECONNECTED = "reconnected"
USABLE = {VALID_CHANGING, VALID_CONSTANT, RECONNECTED}
CONSTANT_HANDLING = ("model", "gap")


def reaches_model(state, constant_handling="model"):
    """Does a reading in this state go to the model under the declared flat/rest handling?"""
    if constant_handling not in CONSTANT_HANDLING:
        raise ValueError(f"constant_handling {constant_handling!r}: use one of {CONSTANT_HANDLING}")
    if state == VALID_CONSTANT:
        return constant_handling == "model"
    return state in USABLE


class ChannelState:
    def __init__(self, name, kind="analog", noise_var=None, frozen_run=50, sat_codes=(0, 4095),
                 diag_timeout=200, recover_n=20, window=None, verify_holdoff=3000, constant_handling="model"):
        reaches_model(VALID_CHANGING, constant_handling)       # validates the value
        self.name, self.kind = name, kind
        self.constant_handling = constant_handling
        self.noise_var = noise_var            # raw-code variance at rest, from calibration
        self.frozen_run = frozen_run
        self.sat = set(sat_codes)
        self.diag_timeout = diag_timeout
        self.recover_n = recover_n
        self.win = deque(maxlen=window or max(frozen_run, 20))
        self.state = VALID_CHANGING
        self.last = None
        self.run = 0
        self.flag_age = 0
        self.good_run = 0
        self.was_bad = False
        self.diag_requested = False
        self.diag_result = None               # None, True (passed), False (failed)
        self.verify_holdoff = verify_holdoff  # frames without re-flagging after a passed diagnostic
        self.verified_left = 0
        self.counts = {}

    # diagnostic hook: the app performs the stimulus and reports the outcome
    def diagnostic_done(self, passed):
        self.diag_result = bool(passed)

    def _var(self):
        n = len(self.win)
        if n < 2:
            return None
        m = sum(self.win) / n
        return sum((w - m) ** 2 for w in self.win) / n

    def update(self, raw, valid=True):
        st = self._classify(raw, valid)
        if st not in USABLE:
            self.was_bad = True
            self.good_run = 0
        self.state = st
        self.counts[st] = self.counts.get(st, 0) + 1
        return st

    def _classify(self, raw, valid):
        if not valid or raw is None:
            self.run, self.last = 0, None
            return MISSING
        self.run = self.run + 1 if raw == self.last else 0
        self.last = raw
        self.win.append(raw)
        if self.kind == "digital":
            st = VALID_CONSTANT if self.run >= self.frozen_run else VALID_CHANGING
            return self._maybe_reconnected(st)
        var = self._var()
        if self.verified_left > 0:
            self.verified_left -= 1
        frozen = self.verified_left == 0 and self.run >= self.frozen_run or self.verified_left == 0 and (
            self.noise_var is not None and var is not None and len(self.win) == self.win.maxlen
            and var < 0.25 * self.noise_var)
        if self.state in (SUSPECT_FROZEN, DEFECTIVE) and frozen:
            if self.state == DEFECTIVE:
                return DEFECTIVE
            self.flag_age += 1
            if self.diag_result is False or (self.diag_result is None and self.flag_age > self.diag_timeout):
                return DEFECTIVE
            if self.diag_result is True:          # responded to the stimulus: a healthy constant sensor
                self.diag_result, self.diag_requested = None, False
                self.run = 0
                self.verified_left = self.verify_holdoff
                return VALID_CONSTANT
            return SUSPECT_FROZEN
        if frozen:
            self.flag_age, self.diag_requested, self.diag_result = 0, True, None
            return SUSPECT_FROZEN
        if raw in self.sat:
            return SATURATED
        if self.noise_var is not None and var is not None and var <= 2.0 * self.noise_var:
            st = VALID_CONSTANT
        else:
            st = VALID_CHANGING
        return self._maybe_reconnected(st)

    def _maybe_reconnected(self, st):
        if self.was_bad:
            self.good_run += 1
            if self.good_run < self.recover_n:
                return RECONNECTED if self.good_run > 0 else st
            self.was_bad = False
        return st

    @property
    def usable(self):
        """Whether the current reading reaches the model (honours constant_handling)."""
        return reaches_model(self.state, self.constant_handling)


def calibrate_noise(codes):
    """Raw-code noise variance of a calibration window, from first differences with a robust
    scale (1.4826 * MAD / sqrt 2), so a slow drift or a single step in the window does not
    inflate it. Floored at the quantisation variance of an ideal ADC (1/12 code^2)."""
    n = len(codes)
    if n < 10:
        raise ValueError("calibration window too short")
    d = sorted(b - a for a, b in zip(codes, codes[1:]))
    med = d[len(d) // 2]
    mad = sorted(abs(x - med) for x in d)[len(d) // 2]
    sd = 1.4826 * mad / 2 ** 0.5
    return max(sd * sd, 1.0 / 12.0)
