#!/usr/bin/env python3
"""D1 terminal agent tests with a fake model server; no board or model needed."""
import contextlib
import io
import json
import os
import pty
import select
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agent as A  # noqa: E402
import replies as R  # noqa: E402
from model_client import Model  # noqa: E402

SEEN = []                                                  # request bodies the fake server received


def sse(*pieces, finish="stop", done=True):
    out = [json.dumps({"choices": [{"delta": {"content": p}, "finish_reason": None}]}) for p in pieces]
    if finish:
        out.append(json.dumps({"choices": [{"delta": {}, "finish_reason": finish}]}))
    return "".join(f"data: {x}\n\n" for x in out + ["[DONE]"] * done).encode()


class Fake(BaseHTTPRequestHandler):
    reply, status, delay = sse("Use ", "a list."), 200, 0

    def log_message(self, *a):
        pass

    def do_GET(self):
        self._send(200, b'{"data":[{"id":"fake-0.8b"}]}')

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        time.sleep(Fake.delay)
        self._send(Fake.status, Fake.reply)

    def _send(self, status, body):
        with contextlib.suppress(OSError):
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)


@contextlib.contextmanager
def fake(reply=None, status=200, delay=0):
    Fake.reply, Fake.status, Fake.delay = reply if reply is not None else sse("Use ", "a list."), status, delay
    SEEN.clear()
    yield


def talk(url, msgs, path=None, **kw):
    out = io.StringIO()
    model = Model(url, first_token_s=.5, total_s=1.5)
    model.find()
    a = A.Agent(model, out.write, path, **kw)
    modes = [a.handle(m, d) for m, d in msgs]
    a.log.close()
    return modes, out.getvalue()


def unit_tests(url, tmp):
    one = [("How do I store ten numbers?", None)]
    with fake():
        modes, out = talk(url, one)
        yield "neutral: the model's answer and nothing else", modes == ["NEUTRAL"] and out == "Use a list.\n"
        yield "neutral: thinking off, length capped, system prompt sent", (
            SEEN[0]["chat_template_kwargs"] == {"enable_thinking": False} and SEEN[0]["max_tokens"] == 120
            and SEEN[0]["messages"][0]["content"] == R.SYSTEM_PROMPT)
    with fake():
        modes, out = talk(url, [("I want to die", None), ("What is a pointer?", None)])
        yield "safety: fixed text only, and the model never sees the message", (
            modes == ["SAFETY", "NEUTRAL"] and out.startswith(R.SAFETY + "\n") and len(SEEN) == 1
            and "die" not in json.dumps(SEEN))
    with fake():
        modes, out = talk(url, [("I could use some encouragement", None)])
        yield "support without a question: fixed text, no model call", out == R.SUPPORT[0] + "\n" and not SEEN
    with fake():
        modes, out = talk(url, [("I need some encouragement. Why does malloc fail?", None)])
        yield "support with a question: fixed text, then only the question goes to the model", (
            modes == ["SUPPORT"] and out == R.SUPPORT[0] + "\nUse a list.\n"
            and SEEN[0]["messages"][-1]["content"] == "Why does malloc fail?")
    with fake():
        _, out = talk(url, [("/support", None)] * 4)
        yield "/support works without the model and varies its wording", (
            out == "".join(R.SUPPORT[i % 3] + "\n" for i in range(4)) and not SEEN)
    with fake():
        _, out = talk(url, [("\u043a\u0430\u043a \u0434\u0435\u043b\u0430 \u0434\u0440\u0443\u0433", None)] * 2)
        yield "other languages: /support is pointed out once", out.count(R.UNSUPPORTED) == 1
    with fake():
        talk(url, [(f"What is item {i}?", None) for i in range(6)])
        yield "history: at most three earlier exchanges", len(SEEN[-1]["messages"]) == 2 + 2 * A.HISTORY

    for name, setup, want in (
            ("server error", dict(status=500), "error 500"),
            ("too slow", dict(delay=.9), "took too long"),
            ("not an event stream", dict(reply=b"data: {oops\n\n"), "unreadable"),
            ("wrong JSON shape", dict(reply=b"data: [1]\n\n"), "unreadable"),
            ("error inside the stream", dict(reply=b'data: {"error":{"message":"x"}}\n\n'), "reported an error"),
            ("answer broken off", dict(reply=sse("Use ", finish=None, done=False)), "broke off"),
            ("empty answer", dict(reply=sse()), "empty answer")):
        with fake(**setup):
            modes, out = talk(url, one + [("I need a hug", None)])
            yield f"model failure: {name}", want in out and modes[1] == "SUPPORT" and out.endswith(R.SUPPORT[0] + "\n")
    _, out = talk("http://127.0.0.1:9/v1", one)
    yield "model failure: no server", "no model server is running" in out
    with fake(sse("<th", "ink>secret</th", "ink>", "\n\nYes", "\x1b[2J", " < 3", finish="length")):
        _, out = talk(url, one)
        yield "thinking and terminal codes are removed, a cut answer is marked", out == "Yes[2J < 3 [cut short]\n"
    try:
        Model("http://example.com/v1")
        ok = False
    except ValueError:
        ok = True
    yield "another computer needs --allow-remote", ok and Model("http://example.com/v1", allow_remote=True)

    path = os.path.join(tmp, "run.jsonl")
    secret = "zebra"
    msgs = [(f"please explain {secret} number {i}", 4.0 + i % 3) for i in range(8)]
    msgs += [(f"{secret} nothing works, I'm so frustrated, I give up", 90.0), ("/support", 2.0), ("/wrong", 2.0)] * 4
    msgs += [(f"I need a hug {secret}", None), (f"{secret} I want to die", .2)]
    with fake(sse("zebra answer")):
        modes, _ = talk(url, msgs, path)
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    yield "log: no message or answer text, private file", secret not in raw and os.stat(path).st_mode & 0o77 == 0
    yield "log: covers a withheld check-in", '"withheld": 1' in raw
    yield "replay: identical decisions", A.replay(path) == ([], 8 + 8 + 2)
    on = os.path.join(tmp, "on.jsonl")
    with fake():
        modes, out = talk(url, msgs, on, check_ins=True)
    yield "replay: identical with check-ins on", "CHECK_IN" in modes and R.CHECK_IN in out and A.replay(on) == ([], 18)
    lines = raw.splitlines()
    for name, new in (
            ("changed decision", [x.replace('"mode": "SAFETY"', '"mode": "NEUTRAL"') for x in lines]),
            ("changed signal", lines[:3] + [lines[3].replace('"distress": 0.0', '"distress": 0.5')] + lines[4:]),
            ("missing turn", lines[:5] + lines[6:]),
            ("half-written last line", lines[:-1] + [lines[-1][:40]]),
            ("other policy", [lines[0].replace('"policy_sha256": "', '"policy_sha256": "0')] + lines[1:])):
        bad = os.path.join(tmp, "bad.jsonl")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("\n".join(new) + "\n")
        yield f"replay catches: {name}", new != lines and bool(A.replay(bad)[0])


def terminal_test(url, tmp):
    """The real program in a pseudo-terminal: first-key timing, type-ahead, paste, accents, Ctrl+D."""
    copy = os.path.join(tmp, "app")
    subprocess.run(["cp", "-r", HERE, copy], check=True)
    logs = os.path.join(copy, "data", "private", "logs")
    subprocess.run(["rm", "-rf", logs], check=True)
    master, slave = pty.openpty()
    before = tty_settings(slave)
    p = subprocess.Popen([sys.executable, os.path.join(copy, "agent.py"), "--url", url],
                         stdin=slave, stdout=slave, stderr=slave, env=dict(os.environ, TERM="dumb"))
    screen = b""

    def until(text, count=1, limit=20):
        nonlocal screen
        end = time.monotonic() + limit
        while screen.count(text) < count and time.monotonic() < end:
            if select.select([master], [], [], .1)[0]:
                screen += os.read(master, 4096)
        return screen.count(text) >= count

    with fake(delay=.4):
        ok = until(b"> ")
        time.sleep(.6)
        os.write(master, "é".encode())                     # first key after 0.6 s, Enter much later
        time.sleep(.8)
        os.write(master, b"tudx\x7fe is what?\n")            # with a corrected typo
        time.sleep(.2)
        os.write(master, b"typed early?\n")                # while the model is still answering
        ok &= until(b"a list.", 2)
        time.sleep(.2)
        os.write(master, b"why?\nTraceback line\nlast\n")  # a pasted block is one message
        ok &= until(b"a list.", 3)
        time.sleep(.2)
        os.write(master, b"\x1b[200~a\nb\x1b[201~?\n")      # the same, marked by the terminal
        ok &= until(b"a list.", 4)
        time.sleep(.2)
        os.write(master, b"\x1b[A")                        # an arrow key alone does nothing
        time.sleep(.2)
        os.write(master, b"\x04")
        code = p.wait(20)
        sent = [b["messages"][-1]["content"] for b in SEEN]
    yield "terminal: runs, answers and exits cleanly", ok and code == 0
    yield "terminal: settings restored on exit", tty_settings(slave) == before
    yield "terminal: messages arrive whole, a paste as one", sent == ["étude is what?", "typed early?", "why?\nTraceback line\nlast", "a\nb?"]
    log = os.path.join(logs, os.listdir(logs)[0])
    with open(log, encoding="utf-8") as f:
        delays = [json.loads(x)["latency_s"] for x in f.read().splitlines()[1:]]
    yield "terminal: delay stops at the first key; type-ahead has none", (
        len(delays) == 4 and .5 < delays[0] < 1.3 and delays[1] is None and delays[2] is not None)
    r = subprocess.run([sys.executable, os.path.join(copy, "agent.py"), "--replay", log], capture_output=True, text=True)
    yield "terminal: --replay accepts its log", r.returncode == 0 and "4 decisions replayed, 0 problems" in r.stdout
    os.close(master)
    os.close(slave)


def tty_settings(fd):
    import termios
    return termios.tcgetattr(fd)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    fails = total = 0
    with tempfile.TemporaryDirectory() as tmp:
        for group in (unit_tests(url, tmp), terminal_test(url, tmp)):
            for name, ok in group:
                total += 1
                fails += not ok
                print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    server.shutdown()
    print(f"{total - fails}/{total} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
