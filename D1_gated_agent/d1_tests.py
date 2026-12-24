#!/usr/bin/env python3
"""D1 regulator tests, no board needed:  python3 D1_gated_agent/d1_tests.py [--mutations]

--mutations also applies deliberate faults to a copy of regulator.py; each must fail a test.
"""
import itertools
import json
import os
import sys
import tempfile
import types
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import extractor as X  # noqa: E402
import extractor_eval as EV  # noqa: E402
import pick_messages as PM  # noqa: E402
import pipeline as PL  # noqa: E402
import regulator as REAL  # noqa: E402
import replay as RP  # noqa: E402

GRID = [0.0, 0.3, 0.7, 1.0]


def longest_silence(G, p, distress, turns=400):
    s, run, worst = G.State(), 0, 0
    for _ in range(turns):
        s, mode, _ = G.step(s, G.Turn(.8, .7, .3, distress), p)
        run = 0 if mode == "CHECK_IN" else run + 1
        worst = max(worst, run)
    return worst


def tests(G):
    """Yield (name, passed) for a regulator module."""
    p = G.load_params(REAL.POLICY)
    states = [G.State(n=n, S=S, u=u, b=b, cool=c) for n, S, u, b, c in
              itertools.product((0, 9), (-1.0, 3.0), (0.0, 1.0), (0.0, 1.0), (0, 3))]
    turns = [t for t in itertools.product(GRID, repeat=4)]
    yield "every explicit request gets SUPPORT", all(
        G.step(s, G.Turn(*t, request=True), p)[1] == "SUPPORT" for s in states for t in turns)
    yield "a request never costs budget", all(
        G.step(s, G.Turn(*t, request=True), p)[0].b >= s.b for s in states for t in turns)
    yield "the safety flag wins over everything", all(
        G.step(s, G.Turn(*t, request=q, safety=True), p)[1] == "SAFETY" for s in states for t in turns for q in (0, 1))
    yield "no CHECK_IN without a distress cue", all(
        G.step(s, G.Turn(a, l, m, d), p)[1] != "CHECK_IN"
        for s in states for a, l, m in itertools.product(GRID, repeat=3) for d in (0.0, 0.29))
    ready = G.State(n=20, S=3.0)
    yield "gate and cue together give CHECK_IN", G.step(ready, G.Turn(.8, .7, .3, .8), p)[1] == "CHECK_IN"
    yield "cooldown and warm-up block CHECK_IN", all(
        G.step(s, G.Turn(.8, .7, .3, .8), p)[1] == "NEUTRAL"
        for s in (G.State(n=20, S=3.0, cool=1), G.State(n=0, S=3.0)))
    yield "steady distress of 0.5 or more is never locked out over 400 turns", all(
        longest_silence(G, p, d) <= 12 for d in (.5, .6, .7, .8, .9, 1.0))
    calm, tense = G.State(n=20, mu=.5), G.State(n=20, mu=.5)
    up = G.step(calm, G.Turn(.75, .75), p)[2]["S"]
    down = G.step(tense, G.Turn(.25, .25), p)[2]["S"]
    yield "gate evidence is sign-symmetric in style", abs(up - down) < 1e-12
    a = G.step(G.State(), G.Turn(.2, .2, 0.0), p)[2]["precision"]
    b = G.step(G.State(), G.Turn(.2, .2, 1.0), p)[2]["precision"]
    c = G.step(G.State(), G.Turn(.2, 1.0, 0.0), p)[2]["precision"]
    yield "ambiguity lowers precision; reply delay does not change it", b < a and c == a
    z = G.step(G.State(mu=.2, var=.0), G.Turn(.8, .8), p)[2]["z_style"]
    yield "the current turn is outside its own reference", z == p.z_max
    s0, bad = G.State(), 0
    for v in (float("nan"), float("inf"), -0.1, 1.1):
        for f in ("abruptness", "latency", "ambiguity", "distress"):
            try:
                G.step(s0, G.Turn(**{"abruptness": .1, f: v}), p)
            except ValueError:
                bad += 1
    yield "invalid signals are rejected", bad == 16
    ok = True
    s = G.State()
    for i in range(300):
        s = G.step(s, G.Turn(GRID[i % 4], GRID[i // 4 % 4], GRID[i // 16 % 4], GRID[i // 3 % 4]), p)[0]
        ok &= 0.0 <= s.b <= 1.0 and 0.0 <= s.u <= 1.0 and s.var >= 0.0
    yield "budget, uncertainty and variance stay in range", ok


def scenario_tests():
    n = 100
    r = {k: RP.summary(v, "D1", n) for k, v in RP.SCENARIOS.items()}
    yield "replay: no check-ins in ordinary, terse or burst conversations", all(
        r[k][0] == 0 for k in ("ordinary chat", "terse coder", "calm, then terse burst"))
    yield "replay: every request honoured", all(v[1] in (None, 1.0) for v in r.values())
    d = RP.SCENARIOS
    yield "replay: the draft's three faults still reproduce", (
        RP.summary(d["terse coder"], "draft", n)[0] > 1
        and RP.summary(d["calm, ambiguous request"], "draft", n)[1] < .5
        and RP.summary(d["sustained distress"], "draft", n)[2] > 10)
    same = [RP.decisions(d["sustained distress"], 7, "D1") for _ in range(2)]
    yield "replay: same seed, same decisions", same[0] == same[1]


def manifest_tests():
    with open(REAL.POLICY, encoding="utf-8") as f:
        m = json.load(f)
    yield "POLICY-V0 is marked engineering, not SSOT", m["status"] == "engineering, not SSOT"
    m["params"]["theta0"] += 0.1
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "edited.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(m, f)
        try:
            REAL.load_params(path)
            yield "an edited manifest is refused", False
        except ValueError:
            yield "an edited manifest is refused", True


def text_tests():
    yield "extractor: every regression case", EV.cases() == 0
    base, _ = X.signals("why does this fail?")
    pasted, _ = X.signals("why does this fail?\n```\nI give up, nothing works\n```\n> I am so frustrated\nRuntimeError: I hate this")
    yield "extractor: pasted code, quotes and errors add no distress", pasted["distress"] == base["distress"] == 0
    secret = "my dog Rex died, I give up, I want to kill myself"
    _, why = X.signals(secret)
    words = {w for w in secret.lower().replace(",", "").split() if len(w) > 3}
    yield "extractor: evidence never contains the message", not words & set(
        " ".join(str(v) for v in why.values()).replace("'", " ").replace("-", " ").split())
    ok = True
    for t in ("", " ", "\n", "??!!", "```", "\x00", "a" * 20000, "I " * 5000, "\u043c\u043d\u0435 \u043f\u043b\u043e\u0445\u043e", "\U0001f62d"):
        s, _ = X.signals(t)
        ok &= all(0.0 <= s[k] <= 1.0 for k in ("abruptness", "ambiguity", "distress"))
    yield "extractor: odd input stays in range", ok
    yield "extractor: non-English text is marked unsupported", X.signals("\u043c\u043d\u0435 \u043e\u0447\u0435\u043d\u044c \u043f\u043b\u043e\u0445\u043e")[1]["unsupported_language"]
    e = X.Extractor()
    steady = [e.latency(5.0) for _ in range(10)]
    yield "latency: steady user 0, odd delay above 0, absence ignored", (
        max(steady) == 0 and e.latency(200.0) > .5 and e.latency(7200.0) == e.latency(None) == 0)
    msgs = ["can you check the ADC code?"] * 6 + ["nothing works, I'm so frustrated, I give up"] * 6
    off, on = PL.Pipeline(), PL.Pipeline(check_ins=True)
    a, b = [off.handle(m) for m in msgs], [on.handle(m) for m in msgs]
    yield "pipeline: check-ins are withheld by default and logged", (
        all(m == "NEUTRAL" for m, _ in a) and any(g["withheld"] for _, g in a))
    yield "pipeline: --check-ins lets the same turns through", (
        [g["withheld"] for _, g in a] == [int(m == "CHECK_IN") for m, _ in b])
    yield "pipeline: first-turn request and safety phrases get through", (
        PL.Pipeline().handle("I need someone to talk to")[0] == "SUPPORT"
        and PL.Pipeline().handle("I need support, I want to die")[0] == "SAFETY")


def picker_tests():
    claude = [{"name": "a", "chat_messages": [
        {"sender": "human", "text": "I am stuck on this\n```\nI hate code\n```", "content": []},
        {"sender": "assistant", "text": "assistant words here"},
        {"sender": "human", "text": "", "content": [{"type": "text", "text": "please fix line 40"}, {"type": "image"}]},
        {"sender": "human", "text": "\u043c\u043d\u0435 \u043e\u0447\u0435\u043d\u044c \u043f\u043b\u043e\u0445\u043e"},
        {"sender": "human", "text": "word " * 61}]}]
    gpt = [{"mapping": {"r": {"message": None}, "x": {"message": {
        "author": {"role": "user"}, "content": {"parts": ["my build fails", {"image": 1}]}}}, "y": {"message": {
            "author": {"role": "assistant"}, "content": {"parts": ["not mine"]}}}}}]
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "export.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("x/conversations.json", json.dumps(claude))
            z.writestr("conversations-001.json", json.dumps(gpt))
            z.writestr("users.json", '[{"email": "a@b.c"}, 3]')
        got = sorted(u for d in PM.documents(path) for u in map(PM.usable, PM.own_messages(d)) if u)
    yield "picker: only the user's short English messages, without code", got == [
        "I am stuck on this", "my build fails", "please fix line 40"]
    pool = [f"run test {i}" for i in range(500)] + [f"I ran test {i}" for i in range(500)]
    a = PM.pick(pool + pool, 200)
    yield "picker: 200 different messages, half first-person at least, repeatable", (
        len(set(a)) == 200 and sum("I " in m for m in a) >= 100 and a == PM.pick(pool, 200))


MUTATIONS = {
    "requests must pass the gate": ("elif t.request:", "elif t.request and gate:"),
    "gate checked before the request": ("elif t.request:", "elif t.request and not (gate and t.distress > .5):"),
    "safety flag ignored": ("if t.safety:", "if False:"),
    "budget never refills": ("min(1.0, s.b + p.recharge)", "s.b"),
    "distress cue not needed": ("elif gate and t.distress >= p.distress_min:", "elif gate:"),
    "usual style cancels distress": ("max(0.0, abs(z_style) - M0)", "(abs(z_style) - M0)"),
    "one-sided style score": ("abs(z_style) - M0", "z_style - M0"),
    "warm-up skipped": ("s.n >= p.warmup and ", ""),
    "cooldown ignored": ("s.cool == 0 and ", ""),
    "current turn in its own reference": ("z_style = (style - s.mu)", "z_style = (1 - p.alpha_slow) * (style - s.mu) * .5"),
}


def mutation_tests():
    with open(REAL.__file__, encoding="utf-8") as f:
        src = f.read()
    for name, (old, new) in MUTATIONS.items():
        if src.count(old) != 1:
            yield f"mutation '{name}' applies", False
            continue
        mod = types.ModuleType("regulator_mutant")
        mod.__file__ = REAL.__file__
        sys.modules[mod.__name__] = mod
        exec(compile(src.replace(old, new), "regulator_mutant", "exec"), mod.__dict__)
        yield f"mutation caught: {name}", not all(ok for _, ok in tests(mod))


def main():
    groups = [tests(REAL), scenario_tests(), manifest_tests(), text_tests(), picker_tests()]
    if "--mutations" in sys.argv:
        groups.append(mutation_tests())
    fails = total = 0
    for name, ok in itertools.chain(*groups):
        total += 1
        fails += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    print(f"{total - fails}/{total} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
