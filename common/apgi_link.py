"""apgi_link.py - shared Linux-side helpers for the APGI UNO Q apps.

Transport: raw internal UART /dev/ttyHS1 with arduino-router stopped (tools/link.sh take).
The master plan makes this the benchmark mode and Arduino's Bridge the routine mode; a Bridge
transport is not implemented yet (decision pending), so every app currently runs in raw mode.

Provides:
  require_router_stopped()  refuse to start while arduino-router owns the UART
  Link                      non-blocking line reader / command writer
  CsvLog                    CSV writer with a metadata header, 1 s flush, clean stop
  install_stop_handler()    Ctrl+C / SIGTERM set a flag instead of killing the run
"""
import os
import signal
import subprocess
import sys
import time

DEFAULT_PORT = "/dev/ttyHS1"
DEFAULT_BAUD = 115200          # must match LINK_BAUD in the sketch

_stop = False


def install_stop_handler():
    def _handler(signum, frame):
        global _stop
        _stop = True
    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)


def stop_requested():
    return _stop


def require_router_stopped():
    """Exit with a clear message if arduino-router still holds /dev/ttyHS1."""
    try:
        state = subprocess.run(["systemctl", "is-active", "arduino-router"],
                               capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        return  # not on the board (e.g. simulator on a laptop)
    if state == "active":
        sys.exit("arduino-router is running and owns the UART.\n"
                 "Run:  ../tools/link.sh take   then start this app again.")


class Link:
    """Line-oriented link to the MCU. read_lines() never blocks for long."""

    def __init__(self, port=DEFAULT_PORT, baud=DEFAULT_BAUD):
        import serial  # python3-serial
        self.ser = serial.Serial(port, baud, timeout=0.02)
        self.ser.reset_input_buffer()
        self._buf = b""

    def read_lines(self):
        """Return the complete lines received so far (may be empty)."""
        chunk = self.ser.read(self.ser.in_waiting or 1)
        if not chunk:
            return []
        self._buf += chunk
        *lines, self._buf = self._buf.split(b"\n")
        out = []
        for raw in lines:
            line = raw.strip(b"\r").decode("ascii", errors="replace").strip()
            if line:
                out.append(line)
        if len(self._buf) > 512:      # garbage without newline: drop it
            self._buf = b""
        return out

    def send(self, cmd):
        self.ser.write((cmd + "\n").encode("ascii"))

    def wait_for(self, prefix, timeout_s=3.0, resend=None):
        """Wait for a line starting with prefix; optionally resend a command each 0.5 s."""
        t0 = time.time()
        last = 0.0
        while time.time() - t0 < timeout_s:
            if resend and time.time() - last > 0.5:
                self.send(resend)
                last = time.time()
            for line in self.read_lines():
                if line.startswith(prefix):
                    return line
        return None

    def close(self):
        self.ser.close()


class CsvLog:
    """CSV file with '# key=value' metadata lines, flushed every second."""

    def __init__(self, path, columns, meta=None):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.f = open(path, "w", buffering=1 << 16)
        self.f.write(f"# created={time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n")
        for k, v in (meta or {}).items():
            self.f.write(f"# {k}={v}\n")
        self.f.write(",".join(columns) + "\n")
        self.ncol = len(columns)
        self.path = path
        self._last_flush = time.time()

    def row(self, values):
        if len(values) != self.ncol:
            raise ValueError(f"expected {self.ncol} values, got {len(values)}")
        self.f.write(",".join(_fmt(v) for v in values) + "\n")
        if time.time() - self._last_flush >= 1.0:
            self.f.flush()
            self._last_flush = time.time()

    def close(self):
        self.f.flush()
        os.fsync(self.f.fileno())
        self.f.close()


def _fmt(v):
    if isinstance(v, float):
        return repr(v)            # round-trip precision (master plan rule 8)
    return str(v)


def timestamped(name, ext="csv", folder="logs"):
    return os.path.join(folder, f"{name}_{time.strftime('%Y%m%d_%H%M%S')}.{ext}")
