#!/usr/bin/env python3
"""tools/link.sh and tools/run_raw.sh against fake system commands (no board, no root).

Checks the order of operations (stop router -> hold start gate -> free UART; release the
line before the router restarts), that the router's earlier state is restored, that a
crashing host still gets the link given back, and that a stale take is reported.
The board repeat-tests (reboot, router restart) are in docs/board-checklists.md.
"""
import os
import stat
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKES = {
    "sudo": 'exec "$@"',
    "systemctl": 'echo "systemctl $*" >> "$FAKE_LOG"\n'
                 'case "$1" in is-active) echo "$FAKE_ROUTER"; [ "$FAKE_ROUTER" = active ];; '
                 'is-enabled) echo enabled;; esac',
    "gpioset": 'echo "gpioset $*" >> "$FAKE_LOG"\n'
               'case " $* " in *" -z "*) sleep 300 </dev/null >/dev/null 2>&1 & echo $! > "$FAKE_DIR/holder";; esac',
    "pgrep": 'cat "$FAKE_DIR/holder" 2>/dev/null',
    "pkill": 'echo "pkill $*" >> "$FAKE_LOG"',
    "fuser": '[ "${FAKE_FUSER_BUSY:-0}" = 1 ] && { echo "/dev/ttyHS1: 4242"; exit 0; }; exit 1',
    "stty": 'echo "stty $*" >> "$FAKE_LOG"',
    "gpioinfo": 'echo \'gpiochip1 - 80 lines:\'\n'
                'echo \'        line  37:    "MCU_STATE"   output\'\n'
                'echo \'        line  70:    "LINUX_READY" output\'',
    "sleep": 'exit 0',
}
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def env_with_fakes(d, router="active", **extra):
    b = os.path.join(d, "bin")
    os.makedirs(b, exist_ok=True)
    real_sleep = subprocess.run(["sh", "-c", "command -v sleep"], capture_output=True, text=True).stdout.strip()
    for name, body in FAKES.items():
        p = os.path.join(b, name)
        if name == "gpioset":
            body = body.replace("sleep 300", f"{real_sleep} 300")
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    env = dict(os.environ, PATH=b + os.pathsep + os.environ["PATH"], FAKE_LOG=os.path.join(d, "log"),
               FAKE_DIR=d, FAKE_ROUTER=router, LINK_STATE=os.path.join(d, "state"))
    env.update(extra)
    return env


def sh(env, *args):
    return subprocess.run(["sh", os.path.join(ROOT, "tools", args[0]), *args[1:]], env=env,
                          capture_output=True, text=True, timeout=30)


def log(env):
    try:
        return open(env["FAKE_LOG"]).read().splitlines()
    except OSError:
        return []


def holder_alive(d):
    try:
        with open(os.path.join(d, "holder")) as f:
            pid = int(f.read().strip())

        result = subprocess.run(
            ["/bin/ps", "-p", str(pid), "-o", "stat="],
            capture_output=True,
            text=True,
            timeout=5,
        )
        state = result.stdout.strip()

        # A missing process or a zombie is not holding the line.
        return result.returncode == 0 and bool(state) and not state.startswith("Z")

    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


with tempfile.TemporaryDirectory() as d:
    env = env_with_fakes(d)
    r = sh(env, "link.sh", "take")
    L = log(env)
    check("take succeeds", r.returncode == 0, r.stdout + r.stderr)
    stop = next((i for i, l in enumerate(L) if l.startswith("systemctl stop")), None)
    held = next((i for i, l in enumerate(L) if l.startswith("gpioset") and " -z " in l), None)
    tty = next((i for i, l in enumerate(L) if l.startswith("stty")), None)
    check("order: stop router, then hold the gate, then configure the UART",
          None not in (stop, held, tty) and stop < held < tty, L)
    check("start gate held in one gpioset -z: 37=0 and 70=1", held is not None and "37=0" in L[held] and "70=1" in L[held])
    st = open(env["LINK_STATE"]).read()
    check("state records router_was=active and the holder PID", "router_was=active" in st and "holder_pid=" in st, st)
    check("holder process is running after take", holder_alive(d))
    r2 = sh(env, "link.sh", "take")
    check("second take refuses while taken", r2.returncode != 0)
    r = sh(env, "link.sh", "give")
    L = log(env)
    check("give succeeds", r.returncode == 0, r.stdout + r.stderr)
    check("give releases the line (holder gone)", not holder_alive(d))
    check("give restarts the router (it was active)", any(l.startswith("systemctl start arduino-router") for l in L))
    check("give clears the state file", not os.path.exists(env["LINK_STATE"]))

with tempfile.TemporaryDirectory() as d:
    env = env_with_fakes(d, router="inactive")
    sh(env, "link.sh", "take")
    r = sh(env, "link.sh", "give")
    check("router that was stopped before take stays stopped after give",
          not any(l.startswith("systemctl start") for l in log(env)), log(env))

with tempfile.TemporaryDirectory() as d:
    env = env_with_fakes(d, LINK_READY_NAME="LINUX_READY", LINK_READY_LINE="99")
    sh(env, "link.sh", "take")
    check("LINK_READY_NAME is looked up by name (offset 70, not the fallback 99)",
          any("70=1" in l for l in log(env) if l.startswith("gpioset")), log(env))
    sh(env, "link.sh", "give")
    env = env_with_fakes(d, LINK_READY_NAME="NO_SUCH_LINE")
    r = sh(env, "link.sh", "take")
    check("an unknown line name refuses before touching the router",
          r.returncode != 0 and not any("stop" in l for l in log(env)[-3:] if l.startswith("systemctl stop")))

with tempfile.TemporaryDirectory() as d:
    env = env_with_fakes(d, LINK_GPIO_MODE="oneshot")
    sh(env, "link.sh", "take")
    L = [l for l in log(env) if l.startswith("gpioset")]
    check("oneshot mode keeps the 18 Dec method (two gpioset -t0)", len(L) == 2 and all(" -t0 " in l for l in L), L)
    sh(env, "link.sh", "give")

with tempfile.TemporaryDirectory() as d:
    env = env_with_fakes(d)
    r = sh(env, "run_raw.sh", "sh", "-c", "exit 7")
    check("run_raw.sh passes the program's exit code through", r.returncode == 7, r.returncode)
    check("run_raw.sh gives the link back after a failing program",
          not os.path.exists(env["LINK_STATE"]) and not holder_alive(d))
    child_cmd = [sys.executable, "-c", "import time; time.sleep(30)"]     # a real long-running host
    p = subprocess.Popen(["sh", os.path.join(ROOT, "tools", "run_raw.sh"), *child_cmd], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(50):
        if os.path.exists(env["LINK_STATE"]):
            break
        time.sleep(0.1)
    time.sleep(0.3)
    t0 = time.time()
    p.terminate()                               # TERM to the wrapper only, as in the board checklist
    p.wait(timeout=20)
    check("TERM to run_raw.sh alone stops the host promptly (forwarded, not deferred)",
          time.time() - t0 < 10 and p.returncode == 143, f"{time.time() - t0:.1f} s, rc {p.returncode}")
    check("run_raw.sh gives the link back when the run is terminated (TERM)",
          not os.path.exists(env["LINK_STATE"]) and not holder_alive(d), p.returncode)
    left = subprocess.run(["pgrep", "-f", "import time; time.sleep(30)"], capture_output=True, text=True).stdout
    check("the host process was reaped, not orphaned", not left.strip(), left)

with tempfile.TemporaryDirectory() as d:
    env = env_with_fakes(d, FAKE_FUSER_BUSY="1")
    r = sh(env, "run_raw.sh", "true")
    L = log(env)
    check("a take that finds the UART busy fails and rolls itself back",
          r.returncode != 0 and not os.path.exists(env["LINK_STATE"]) and not holder_alive(d)
          and any(l.startswith("systemctl start arduino-router") for l in L)
          and any(l.startswith("systemctl unmask") for l in L), r.stdout + r.stderr)

with tempfile.TemporaryDirectory() as d:
    env = env_with_fakes(d)
    sh(env, "link.sh", "take")
    os.kill(int(open(os.path.join(d, "holder")).read()), 9)      # the holder dies (e.g. killed by hand)
    r = sh(env, "link.sh", "status")
    check("status warns when the start-gate holder is gone", "WARNING: holder PID" in r.stdout, r.stdout)
    r = sh(env, "link.sh", "recover")
    check("recover restores the router and clears the state",
          r.returncode == 0 and not os.path.exists(env["LINK_STATE"])
          and any(l.startswith("systemctl start arduino-router") for l in log(env)))

print("link.sh: all pass" if not fails else f"link.sh: {fails} FAILED")
sys.exit(1 if fails else 0)
