"""manifest.py - configuration manifests and run provenance for the APGI apps.

Master plan rule 3: every run names one manifest. A manifest is a JSON file in
common/manifests/ with

    id, version, status, base (another manifest id or null), params, notes,
    params_sha256   (sha256 of the canonical JSON of the *merged* parameter set)

`load(id)` merges base -> params over apgi_ref.CORE_DEFAULTS, recomputes
params_sha256 and refuses the file if it does not match (a corrupted or
hand-edited configuration is caught here, mutation "corrupted configuration").

Status values
    defined-by-ssot     CFG-CORE, OP-V12: usable
    pending-approval    ENG-1-UNIT: usable only with allow_pending=True; every
                        run header then says PENDING
    undefined           ENG-1-CLOSED/ABLATIONS/STRESS, CFG-CORE-R: refuse to load
                        until their values are set

Input-map files (INPUT-*.json) use the same hashing but carry an `inputs`
section instead of params: which raw channel feeds x_e and x_i, the scale,
the dial role, gap limit and frozen-run length.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST_DIR = os.path.join(HERE, "manifests")
sys.path.insert(0, HERE)
import apgi_ref as R  # noqa: E402

# The pinned reference (SSOT v1.2 minimal core). A0_verification_bench/apgi_ref.py
# must be byte-identical; tests/test_common.py checks both.
REF_SHA256 = "3bf6e598875616db4ce71a09da97406522479b32b5eede53c41784450f842f91"


class ManifestError(ValueError):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def canonical_sha256(obj):
    """sha256 of JSON with sorted keys and repr-exact floats."""
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check_reference():
    got = sha256_file(R.__file__)
    if got != REF_SHA256:
        raise ManifestError(f"apgi_ref.py hash {got[:12]}... does not match the pinned {REF_SHA256[:12]}...; "
                            "the reference was changed. Restore it or re-pin deliberately.")
    return got


def _read(name):
    path = name if os.path.isfile(name) else os.path.join(MANIFEST_DIR, name + ".json")
    if not os.path.isfile(path):
        raise ManifestError(f"no manifest {name!r} (looked in {MANIFEST_DIR})")
    with open(path) as f:
        try:
            return json.load(f), path
        except json.JSONDecodeError as e:
            raise ManifestError(f"{path}: not valid JSON ({e})") from e


def merged_params(name, _seen=()):
    m, path = _read(name)
    if m["id"] in _seen:
        raise ManifestError(f"manifest cycle at {m['id']}")
    base = dict(R.CORE_DEFAULTS) if not m.get("base") else merged_params(m["base"], _seen + (m["id"],))[0]
    unknown = set(m.get("params", {})) - set(R.CORE_DEFAULTS)
    if unknown:
        raise ManifestError(f"{m['id']}: unknown parameter(s) {sorted(unknown)}")
    base.update(m.get("params", {}))
    return base, m, path


class Manifest:
    def __init__(self, params, meta, path, file_sha):
        self.params, self.meta, self.path, self.file_sha256 = params, meta, path, file_sha
        self.id, self.status = meta["id"], meta["status"]

    @property
    def pending(self):
        return self.status == "pending-approval"

    def header(self):
        d = {"manifest": self.id, "manifest_version": self.meta.get("version"),
             "manifest_status": self.status.upper() if self.pending else self.status,
             "manifest_file_sha256": self.file_sha256, "params_sha256": self.meta["params_sha256"]}
        if self.pending:
            d["manifest_warning"] = "PENDING: values not approved; engineering choices, not fitted values"
        return d


def load(name, allow_pending=False):
    check_reference()
    params, meta, path = merged_params(name)
    if meta["status"] == "undefined":
        raise ManifestError(f"{meta['id']} is not defined yet: {meta.get('notes', '')}")
    if meta["status"] == "pending-approval" and not allow_pending:
        raise ManifestError(f"{meta['id']} is pending approval; pass --allow-pending to use it for a test run")
    if any(v is None for v in params.values()):
        raise ManifestError(f"{meta['id']}: parameters without values: {[k for k, v in params.items() if v is None]}")
    if canonical_sha256(params) != meta.get("params_sha256"):
        raise ManifestError(f"{meta['id']}: params_sha256 mismatch - the file is corrupted or was edited "
                            "without re-hashing (python3 common/manifest.py --rehash)")
    for k, v in params.items():
        if isinstance(v, float) and not math.isfinite(v):
            raise ManifestError(f"{meta['id']}: {k} is not finite")
    taus = [params["tau_S"], params["tau_theta"]] + ([params["tau_ref"]] if params["delta_ref"] else [])
    if not R.step_rule(params["dt"], *taus):
        raise ManifestError(f"{meta['id']}: dt={params['dt']} breaks EQ-STEP-1 for taus {taus}")
    return Manifest(params, meta, path, sha256_file(path))


class InputMap:
    def __init__(self, meta, path, file_sha):
        self.meta, self.path, self.file_sha256 = meta, path, file_sha
        self.id = meta["id"]
        self.inputs = meta["inputs"]

    def header(self):
        return {"input_map": self.id, "input_map_sha256": self.file_sha256,
                "dial_role": self.inputs.get("dial_role", "logged_only")}


def load_inputs(name):
    m, path = _read(name)
    if canonical_sha256(m["inputs"]) != m.get("inputs_sha256"):
        raise ManifestError(f"{m['id']}: inputs_sha256 mismatch - file corrupted or edited without re-hashing")
    return InputMap(m, path, sha256_file(path))


def git_or_hash(path):
    """Code identity: sha256 of every .py/.ino/.h/.json under path (sorted)."""
    h = hashlib.sha256()
    for root, _, files in sorted(os.walk(path)):
        if "logs" in root or "__pycache__" in root or "reports" in root:
            continue
        for fn in sorted(files):
            if fn.endswith((".py", ".ino", ".h", ".json", ".sh")):
                p = os.path.join(root, fn)
                h.update(os.path.relpath(p, path).encode())
                h.update(open(p, "rb").read())
    return h.hexdigest()


def board_identity():
    """Which physical board ran this: read on the Linux side, never invented."""
    def read(path):
        try:
            with open(path, "rb") as f:
                return f.read().replace(b"\x00", b"").decode(errors="replace").strip()
        except OSError:
            return ""
    serial = read("/sys/firmware/devicetree/base/serial-number") or read("/proc/device-tree/serial-number")
    model = read("/sys/firmware/devicetree/base/model") or read("/proc/device-tree/model")
    return {"board_serial": serial or "unknown (no device-tree serial-number: not a UNO Q?)",
            "board_model": model or "unknown", "hostname": platform.node() or "unknown"}


def provenance(app, firmware=None, extra=None):
    """Run-header provenance (plan rule 9). Fields the host cannot know are marked."""
    pkg = os.path.dirname(HERE)
    os_image = "unknown"
    try:
        with open("/etc/os-release") as f:
            os_image = dict(l.strip().split("=", 1) for l in f if "=" in l).get("PRETTY_NAME", "?").strip('"')
    except OSError:
        pass
    d = {"app": app, "package_sha256": git_or_hash(pkg), "reference": "apgi_ref.py SSOT v1.2",
         "reference_sha256": check_reference(), "python": platform.python_version(),
         "numpy": __import__("numpy").__version__, "os_image": os_image, "kernel": platform.release(),
         "firmware": firmware or "none"}
    fw = {}
    if firmware and firmware.startswith("H,"):
        fw = dict(kv.split("=", 1) for kv in firmware[2:].split(",") if "=" in kv)
    core = fw.get("core", "unknown")
    d["board_core"] = core if core != "unknown" else (
        "unknown: firmware built without APGI_CORE_VERSION (record the IDE's arduino:zephyr version by hand)")
    d["board_zephyr"] = fw.get("zephyr", "unknown")
    d["firmware_built"] = fw.get("built", "unknown")
    d.update(board_identity())
    try:
        d["board_os_build"] = subprocess.run(["cat", "/etc/buildinfo"], capture_output=True, text=True,
                                             timeout=2).stdout.strip()[:80] or "n/a"
    except Exception:  # noqa: BLE001
        d["board_os_build"] = "n/a"
    d.update(extra or {})
    return d


def rehash_all():
    for fn in sorted(os.listdir(MANIFEST_DIR)):
        if not fn.endswith(".json"):
            continue
        path = os.path.join(MANIFEST_DIR, fn)
        with open(path) as f:
            m = json.load(f)
        if "inputs" in m:
            m["inputs_sha256"] = canonical_sha256(m["inputs"])
        else:
            try:
                m["params_sha256"] = canonical_sha256(merged_params(path)[0])
            except ManifestError as e:
                print("skip", fn, e)
                continue
        with open(path, "w") as f:
            json.dump(m, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print("hashed", fn)


if __name__ == "__main__":
    if "--rehash" in sys.argv:
        rehash_all()
    else:
        for fn in sorted(os.listdir(MANIFEST_DIR)):
            name = fn[:-5]
            try:
                m = load(name, allow_pending=True) if not fn.startswith("INPUT") else load_inputs(name)
                print(f"{name:16s} OK   {getattr(m, 'status', 'input map')}")
            except ManifestError as e:
                print(f"{name:16s} --   {e}")
