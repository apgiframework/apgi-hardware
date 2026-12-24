"""Streams a short answer from an OpenAI-compatible server such as llama.cpp's. Standard library only."""
import http.client
import json
import re
import time
from urllib.parse import urlsplit

LOOPBACK = ("localhost", "127.0.0.1", "::1")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")   # a reply must not be able to drive the terminal


class ModelError(Exception):
    """The message is safe to show and to log: it never contains the conversation."""


class _NoThinking:
    """Drops <think>...</think>, also when a tag is split between chunks."""

    def __init__(self):
        self.buf, self.inside = "", False

    def feed(self, piece, end=False):
        self.buf += piece
        out = ""
        while True:
            tag = "</think>" if self.inside else "<think>"
            i = self.buf.find(tag)
            if i < 0:
                break
            if not self.inside:
                out += self.buf[:i]
            self.buf, self.inside = self.buf[i + len(tag):], not self.inside
        keep = 0 if end else next((n for n in range(len(tag) - 1, 0, -1) if self.buf.endswith(tag[:n])), 0)
        cut = len(self.buf) - keep
        if not self.inside:
            out += self.buf[:cut]
        self.buf = self.buf[cut:]
        return out


class Model:
    def __init__(self, url="http://127.0.0.1:9999/v1", name=None, allow_remote=False,
                 first_token_s=60.0, total_s=120.0, max_tokens=120):
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError(f"not an http(s) address: {url}")
        if u.hostname not in LOOPBACK and not allow_remote:
            raise ValueError(f"{u.hostname} is another computer; your messages would leave this one. "
                             "Pass --allow-remote if you want that")
        self.u, self.name = u, name
        self.first_token_s, self.total_s, self.max_tokens = first_token_s, total_s, max_tokens

    def _connect(self, timeout):
        cls = http.client.HTTPSConnection if self.u.scheme == "https" else http.client.HTTPConnection
        return cls(self.u.hostname, self.u.port, timeout=timeout)

    def find(self):
        """Name of the served model, or None when no server answers."""
        conn = self._connect(3)
        try:
            conn.request("GET", self.u.path.rstrip("/") + "/models")
            r = conn.getresponse()
            names = [m["id"] for m in json.loads(r.read())["data"]] if r.status == 200 else []
            self.name = self.name or (str(names[0]) if names else None)
            return self.name if r.status == 200 else None
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
            return None
        finally:
            conn.close()

    def stream(self, messages, stats):
        """Yield pieces of the answer; fill stats with first_s, total_s, chunks and finish."""
        body = {"messages": messages, "stream": True, "max_tokens": self.max_tokens, "temperature": 0.3,
                "chat_template_kwargs": {"enable_thinking": False}}
        if self.name:
            body["model"] = self.name
        t0 = time.monotonic()
        conn, think = self._connect(self.first_token_s), _NoThinking()
        stats.update(first_s=None, total_s=None, chunks=0, finish=None)
        try:
            conn.request("POST", self.u.path.rstrip("/") + "/chat/completions", json.dumps(body),
                         {"Content-Type": "application/json"})
            sock = conn.sock
            r = conn.getresponse()
            if r.status != 200:
                raise ModelError(f"the model server answered with error {r.status}")
            while True:
                limit = self.total_s if stats["chunks"] else min(self.first_token_s, self.total_s)
                left = limit - (time.monotonic() - t0)
                if left <= 0:
                    raise TimeoutError
                sock.settimeout(left)
                line = r.readline()
                if not line:
                    break
                line = line.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                msg = json.loads(data)
                if "error" in msg:
                    raise ModelError("the model server reported an error")
                for c in msg.get("choices") or []:
                    stats["finish"] = c.get("finish_reason") or stats["finish"]
                    piece = (c.get("delta") or {}).get("content")
                    if piece:
                        stats["chunks"] += 1
                        text = _CONTROL.sub("", think.feed(piece))
                        if text:
                            stats["first_s"] = stats["first_s"] or time.monotonic() - t0
                            yield text
            tail = _CONTROL.sub("", think.feed("", end=True))
            if tail:
                stats["first_s"] = stats["first_s"] or time.monotonic() - t0
                yield tail
            if stats["finish"] is None:
                raise ModelError("the answer broke off")
            if stats["first_s"] is None:
                raise ModelError("the model gave an empty answer")
        except TimeoutError:
            raise ModelError("the model took too long") from None
        except ConnectionRefusedError:
            raise ModelError("no model server is running") from None
        except (OSError, http.client.HTTPException):
            raise ModelError("the connection to the model failed") from None
        except (ValueError, AttributeError, TypeError):
            raise ModelError("the model server sent something unreadable") from None
        finally:
            stats["total_s"] = time.monotonic() - t0
            conn.close()
