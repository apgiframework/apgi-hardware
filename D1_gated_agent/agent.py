#!/usr/bin/env python3
"""D1 terminal agent. The regulator picks the tone, fixed text carries it, a local model answers the question.

    python3 D1_gated_agent/agent.py                        # model at http://127.0.0.1:9999/v1 (App Lab)
    python3 D1_gated_agent/agent.py --replay LOG.jsonl     # do the logged signals give the same decisions?

Commands: /support asks for support in any language, /wrong marks the last decision as wrong, /quit ends.
The log holds signals, rule names, decisions and timings, never what you or the model wrote.
"""
import argparse
import codecs
import hashlib
import json
import os
import re
import select
import sys
import time
import unicodedata
from dataclasses import asdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import extractor as X  # noqa: E402
import regulator as G  # noqa: E402
import replies as R  # noqa: E402
from model_client import Model, ModelError  # noqa: E402
from pipeline import Pipeline  # noqa: E402

LOG_DIR = os.path.join(HERE, "data", "private", "logs")    # git ignores data/private/
HISTORY = 3                                                # earlier exchanges the model sees; kept in memory only
_UNITS = re.compile(r"(```.*?(?:```|\Z))", re.S)


def code_sha256():
    h = hashlib.sha256()
    for name in ("regulator.py", "extractor.py", "pipeline.py"):
        with open(os.path.join(HERE, name), "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def question_in(text):
    """What is left for the model in a message that also asks for support; '' when nothing is a question."""
    keep = []
    for i, unit in enumerate(_UNITS.split(text)):
        parts = [unit] if i % 2 else re.split(r"(?<=[.!?])\s+|\n+", unit)
        keep += [p for p in parts if p.strip() and (i % 2 or not X.signals(p)[0]["request"])]
    left = "\n".join(keep)
    return left if "?" in left or "```" in left else ""


def mem_available_mb():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            return next(int(line.split()[1]) // 1024 for line in f if line.startswith("MemAvailable"))
    except (OSError, StopIteration):
        return None                                        # not Linux


class Log:
    def __init__(self, path, header):
        self.f = None
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            self.f = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8")
            self.write(header)

    def write(self, row):
        if self.f:
            self.f.write(json.dumps(row, allow_nan=False) + "\n")
            self.f.flush()

    def close(self):
        if self.f:
            self.f.close()


class Agent:
    def __init__(self, model, say, log_path=None, check_ins=False):
        self.model, self.say = model, say
        self.pipe = Pipeline(check_ins)
        self.history, self.supports, self.noted, self.turn = [], 0, False, 0
        self.log = Log(log_path, dict(
            type="header", app="D1", started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            policy_sha256=G.params_sha256(asdict(self.pipe.p)), code_sha256=code_sha256(),
            extractor=X.VERSION, replies=R.VERSION, check_ins=check_ins, model=model.name if model else None))

    def support_text(self):
        self.supports += 1
        return R.SUPPORT[(self.supports - 1) % len(R.SUPPORT)]

    def ask(self, text):
        """Let the model answer. Returns timings for the log."""
        if self.model is None:
            self.say(R.NO_MODEL.format(reason="no model is connected") + "\n")
            return dict(error="no model")
        stats, out = {}, ""
        messages = [{"role": "system", "content": R.SYSTEM_PROMPT}]
        for q, a in self.history:
            messages += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        stream = self.model.stream(messages + [{"role": "user", "content": text}], stats)
        try:
            for piece in stream:
                piece = piece if out else piece.lstrip()
                out += piece
                self.say(piece)
            self.say(" [cut short]\n" if stats["finish"] == "length" else "\n")
            self.history = (self.history + [(text, out)])[-HISTORY:]
        except ModelError as e:
            stats["error"] = str(e)
            self.say(("\n" if out else "") + R.NO_MODEL.format(reason=e) + "\n")
        except KeyboardInterrupt:
            stats["error"] = "stopped by the user"
            self.say(" [stopped]\n")
        finally:
            stream.close()
        return dict(stats, mem_available_mb=mem_available_mb())

    def handle(self, text, latency_s=None):
        """One user entry. Returns the mode, None for /wrong, or False to end."""
        cmd = text.strip().lower()
        if cmd == "/quit":
            return False
        if cmd == "/wrong":
            self.log.write(dict(type="wrong", about_turn=self.turn))
            self.say("Noted: the last decision was wrong.\n" if self.turn else "There is no decision yet.\n")
            return None
        if cmd == "/support":                              # not a message, so it never touches the regulator
            self.turn += 1
            self.log.write(dict(type="support_command", turn=self.turn, mode="SUPPORT"))
            self.say(self.support_text() + "\n")
            return "SUPPORT"
        mode, row = self.pipe.handle(text, latency_s)
        self.turn += 1
        row = dict(type="turn", turn=self.turn, **row)
        question = text
        if mode == "SAFETY":                               # the model never sees this message
            question = ""
            self.say(R.SAFETY + "\n")
        elif mode == "SUPPORT":
            question = question_in(text)
            self.say(self.support_text() + "\n")
        elif mode == "CHECK_IN":
            self.say(R.CHECK_IN + "\n")
        if row["why"]["unsupported_language"] and not self.noted:
            self.noted = True
            self.say(R.UNSUPPORTED + "\n")
        try:
            row["model"] = self.ask(question) if question else None
        finally:
            self.log.write(row)
        return mode


def replay(path):
    """Re-decide every turn from the logged signals. Returns a list of problems."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    rows, bad = [], []
    for i, line in enumerate(lines, 1):
        try:
            rows.append(json.loads(line))
        except ValueError:
            bad.append(f"line {i} is not complete JSON")
    if not rows or rows[0].get("type") != "header":
        return bad + ["no header"], 0
    head, p = rows[0], G.load_params()
    if head["policy_sha256"] != G.params_sha256(asdict(p)):
        return bad + ["recorded with a different POLICY-V0.json"], 0
    if head["code_sha256"] != code_sha256():
        print("note: the code changed since this log was recorded")
    state, clock, expected, n = G.State(), X.Extractor(), 1, 0
    for r in rows[1:]:
        if r["type"] == "wrong":
            continue
        if r["turn"] != expected:
            bad.append(f"turn {expected} is missing")
        expected = r["turn"] + 1
        n += 1
        if r["type"] == "support_command":
            continue
        if clock.latency(r["latency_s"]) != r["signals"]["latency"]:
            bad.append(f"turn {r['turn']}: latency signal differs")
        state, mode, log = G.step(state, G.Turn(**r["signals"]), p)
        withheld = int(mode == "CHECK_IN" and not head["check_ins"])
        log.update(mode="NEUTRAL" if withheld else mode, withheld=withheld)
        diff = [k for k, v in log.items() if r[k] != v]
        if diff:
            bad.append(f"turn {r['turn']}: {', '.join(diff)} differ")
    return bad, n


class Keyboard:
    """Reads messages and times the first key press after the reply has finished displaying.

    A small line reader of its own, because an ordinary prompt only reports Enter. Backspace, Ctrl+U,
    Ctrl+D and pasted blocks work; the arrow keys do nothing.
    """

    def __init__(self):
        self.tty, self.old = sys.stdin.isatty() and sys.stdout.isatty(), None
        if self.tty:
            import termios
            self.termios, self.fd = termios, sys.stdin.fileno()
            self.dec = codecs.getincrementaldecoder("utf-8")("replace")
            self.old = termios.tcgetattr(self.fd)
            new = termios.tcgetattr(self.fd)
            new[3] &= ~(termios.ICANON | termios.ECHO)     # Ctrl+C still interrupts
            new[6][termios.VMIN], new[6][termios.VTIME] = 1, 0
            termios.tcsetattr(self.fd, termios.TCSADRAIN, new)
            say("\x1b[?2004h")                             # ask the terminal to mark pasted blocks

    def close(self):
        if self.old:
            say("\x1b[?2004l")
            self.termios.tcsetattr(self.fd, self.termios.TCSADRAIN, self.old)

    def _waiting(self, seconds):
        return bool(select.select([self.fd], [], [], seconds)[0])

    def _key(self):
        """One character, or a whole escape sequence."""
        while True:
            b = os.read(self.fd, 1)
            if not b:
                raise EOFError
            ch = self.dec.decode(b)
            if ch != "\x1b" or not self._waiting(.02):
                if ch:
                    return ch
                continue
            ch += os.read(self.fd, 1).decode("latin-1")
            while ch[1] in "[O" and (len(ch) == 2 or not "@" <= ch[-1] <= "~"):
                ch += os.read(self.fd, 1).decode("latin-1")
            return ch

    def read(self):
        """(message, seconds to the first key or None when unknown)"""
        if not self.tty:
            line = sys.stdin.readline()
            if not line:
                raise EOFError
            return line.rstrip("\n"), None
        say("> ")
        shown, first = time.monotonic(), None
        early = self._waiting(0)                           # typed while the reply was still appearing
        text, paste = [], False
        while True:
            k = self._key()
            if k in ("\x1b[200~", "\x1b[201~"):
                paste = k == "\x1b[200~"
                continue
            if k in "\r\n":
                # more input at once means an unmarked paste, so the line break belongs to the message
                if paste or (text and self._waiting(.03)):
                    text.append("\n")
                    say("\n")
                    continue
                if not "".join(text).strip():
                    continue
                say("\n")
                return "".join(text), None if early else first - shown
            if k == "\x04" and not text:
                raise EOFError
            if k in "\x7f\x08\x15":
                for _ in range(len(text) if k == "\x15" else 1):
                    if text and text[-1] != "\n":
                        wide = unicodedata.east_asian_width(text[-1]) in "WF"
                        say("\b \b" * (0 if unicodedata.combining(text.pop()) else 1 + wide))
                continue
            k = "    " if k == "\t" else k
            if k.isprintable():
                first = first or time.monotonic()
                text += k
                say(k)


def say(text):
    sys.stdout.write(text)
    sys.stdout.flush()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="http://127.0.0.1:9999/v1", help="OpenAI-compatible server (default: %(default)s)")
    ap.add_argument("--model", help="model name, if the server offers several")
    ap.add_argument("--allow-remote", action="store_true", help="allow a server on another computer; it will see your messages")
    ap.add_argument("--check-ins", action="store_true", help="allow unsolicited check-ins (the extractor is not good enough yet)")
    ap.add_argument("--no-log", action="store_true")
    ap.add_argument("--replay", metavar="LOG")
    a = ap.parse_args()
    if a.replay:
        bad, n = replay(a.replay)
        print("\n".join(bad + [f"{n} decisions replayed, {len(bad)} problems"]))
        sys.exit(1 if bad or not n else 0)
    try:
        model = Model(a.url, a.model, a.allow_remote)
    except ValueError as e:
        ap.error(str(e))
    found = model.find()
    path = None if a.no_log else os.path.join(LOG_DIR, time.strftime("d1_%Y%m%dT%H%M%S.jsonl"))
    print("I'm a small program, not a person, and I can miss a crisis. Type /support, /wrong or /quit.")
    print(f"Model: {found or 'none found at ' + a.url + '; support and safety replies still work'}")
    print(f"Log (no message text): {path or 'off'}")
    agent, keys = Agent(model, say, path, a.check_ins), Keyboard()
    try:
        while True:
            text, delay = keys.read()
            if text.strip() and agent.handle(text, delay) is False:
                break
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        keys.close()
        agent.log.close()


if __name__ == "__main__":
    main()
