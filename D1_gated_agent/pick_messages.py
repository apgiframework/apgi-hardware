#!/usr/bin/env python3
"""Pick your own messages from a chat export, ready for label_turns.py. Everything stays on this machine.

    python3 D1_gated_agent/pick_messages.py EXPORT [EXPORT ...]   # .zip, folder or .json, Claude or ChatGPT

Writes D1_gated_agent/data/private/messages.txt, which git ignores. Half of the messages are picked at
random and half from those that say "I", "me" or "my", because distress is rare in ordinary messages.
The extractor's distress, request and safety rules play no part in the choice.
"""
import argparse
import json
import os
import random
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from extractor import own_voice  # noqa: E402

OUT = os.path.join(HERE, "data", "private", "messages.txt")
_ME = re.compile(r"\b(i|i'm|i've|im|me|my|myself)\b", re.I)


def documents(path):
    """Every JSON file in a .zip, a folder or a single .json."""
    def wanted(name):
        return name.endswith(".json") and not os.path.basename(name).startswith(".")
    if os.path.isdir(path):
        for root, _, names in os.walk(path):
            for n in sorted(filter(wanted, names)):
                with open(os.path.join(root, n), encoding="utf-8") as f:
                    yield json.load(f)
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:                   # read in memory, nothing is unpacked
            for n in sorted(filter(wanted, z.namelist())):
                yield json.loads(z.read(n).decode("utf-8"))
    else:
        with open(path, encoding="utf-8") as f:
            yield json.load(f)


def _text(parts):
    return "\n".join(p if isinstance(p, str) else p.get("text") or "" for p in parts or []
                     if isinstance(p, str) or (isinstance(p, dict) and p.get("type", "text") == "text"))


def own_messages(doc):
    """The user's messages in a Claude or ChatGPT export."""
    for conv in doc if isinstance(doc, list) else [doc]:
        if not isinstance(conv, dict):
            continue                                       # some other file of the export
        for m in conv.get("chat_messages") or []:          # Claude
            if m.get("sender") == "human":
                yield _text(m.get("content")) or m.get("text") or ""
        mapping = conv.get("mapping")                      # ChatGPT
        for node in mapping.values() if isinstance(mapping, dict) else ():
            m = node.get("message") or {}
            if (m.get("author") or {}).get("role") == "user":
                yield _text((m.get("content") or {}).get("parts"))


def usable(text):
    """The message on one line, or None. Only short English-script messages in the user's own words."""
    voice = own_voice(text)
    letters = [c for c in voice if c.isalpha()]
    if not 2 <= len(voice.split()) <= 60 or not letters or sum(c.isascii() for c in letters) < .9 * len(letters):
        return None
    # the extractor must see what you label, so code and quotes that it would skip are left out here too
    return " ".join(voice.split())


def pick(messages, n, seed=1):
    pool = list(dict.fromkeys(messages))
    rng = random.Random(seed)
    rng.shuffle(pool)
    me = [m for m in pool if _ME.search(m)][:n // 2]
    chosen = me + [m for m in pool if m not in set(me)][:n - len(me)]
    rng.shuffle(chosen)
    return chosen


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("export", nargs="+")
    ap.add_argument("-n", type=int, default=200)
    a = ap.parse_args()
    if os.path.exists(OUT):
        sys.exit(f"{OUT} already exists. Delete it first if you want a new selection.")
    try:
        found = [m for path in a.export for d in documents(path) for m in own_messages(d)]
    except (OSError, ValueError, AttributeError, zipfile.BadZipFile) as e:
        sys.exit(f"could not read the export: {e}")
    good = [u for u in map(usable, found) if u]
    chosen = pick(good, a.n)
    if not chosen:
        sys.exit(f"found {len(found)} of your messages, none usable (2 to 60 English words)")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with os.fdopen(os.open(OUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write("\n".join(chosen) + "\n")
    print(f"found {len(found)} of your messages, {len(good)} usable, picked {len(chosen)}")
    print("next: python3 D1_gated_agent/label_turns.py D1_gated_agent/data/private/messages.txt")


if __name__ == "__main__":
    main()
