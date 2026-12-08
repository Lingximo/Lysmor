# -*- coding: utf-8 -*-
"""Read-only Lysmor runtime state check.

No writes, no network exposure. Paths are supplied by the caller so this tool
never hardcodes private data locations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PORTS = (8788, 8770, 8786, 8781, 9440)


def sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def port_open(port, timeout=1.0):
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def http_json(url, timeout=3.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return {"status": r.status, "body": json.loads(r.read().decode("utf-8"))}
    except Exception as exc:  # noqa: BLE001
        return {"status": None, "error": str(exc)[:160]}


def ps_json(command):
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                           capture_output=True, text=True, timeout=20)
        if not p.stdout.strip():
            return []
        data = json.loads(p.stdout)
        return data if isinstance(data, list) else [data]
    except Exception:  # noqa: BLE001
        return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=os.environ.get("LYSMOR_SOURCE", ""))
    ap.add_argument("--install", default=os.environ.get("LYSMOR_INSTALL", ""))
    ap.add_argument("--data", default=os.environ.get("LYSMOR_DATA", ""))
    args = ap.parse_args()
    if not args.source or not args.install or not args.data:
        print("need --source/--install/--data (or LYSMOR_SOURCE/LYSMOR_INSTALL/LYSMOR_DATA)",
              file=sys.stderr)
        return 2
    source = Path(args.source)
    install = Path(args.install)
    data = Path(args.data)
    report = {"at": time.strftime("%Y-%m-%d %H:%M:%S %z"), "source": str(source),
              "install": str(install), "data": str(data)}

    # source baseline
    def git(*a):
        try:
            return subprocess.run(["git", "-C", str(source), *a], capture_output=True,
                                  text=True, timeout=20).stdout.strip()
        except Exception:  # noqa: BLE001
            return ""
    report["source_commit"] = git("rev-parse", "HEAD")
    report["source_status"] = git("status", "--short")
    report["source_tag"] = git("describe", "--tags", "--exact-match")

    # installed shell + binding
    exe = install / "Lysmor.exe"
    report["install_exe_sha256"] = sha256(exe)
    binding_path = install / "data" / "fish_binding.json"
    try:
        binding = json.loads(binding_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        binding = {}
    report["binding"] = binding
    report["shell_processes"] = ps_json(
        "Get-Process Lysmor -ErrorAction SilentlyContinue | "
        "Select-Object Id,ProcessName,Responding,MainWindowTitle | ConvertTo-Json")

    # services / health
    report["ports"] = {str(p): port_open(p) for p in PORTS}
    report["webchat_health"] = http_json("http://127.0.0.1:8788/api/health")
    report["hub_status"] = http_json("http://127.0.0.1:9440/api/status")

    # fish state / identity
    state_path = data / "lifekernel" / "state" / "life_state.json"
    try:
        st = json.loads(state_path.read_text(encoding="utf-8-sig"))
        report["fish"] = {
            "asleep": st.get("asleep"),
            "activity": st.get("activity"),
            "energy": st.get("energy"),
            "thirst": st.get("thirst"),
            "last_update": st.get("last_update"),
            "state_age_sec": round(time.time() - float(st.get("last_update") or 0), 1),
        }
    except Exception as exc:  # noqa: BLE001
        report["fish"] = {"error": str(exc)[:160]}
    report["identity_sha256"] = sha256(data / "state" / "persona" / "identity.txt")

    # duplicate suites / launchers
    report["duplicate_procs"] = ps_json(
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match 'LysmorSuite|portable_launcher' } | "
        "Select-Object ProcessId,Name,CommandLine | ConvertTo-Json")

    # legacy path scan over active python files (best-effort)
    # 开源包不内置旧架构名称；需要时通过环境变量传入检测词。
    pats = tuple(x for x in (os.environ.get("LYSMOR_LEGACY_PATH_PATTERNS") or "").split(",") if x)
    hits = []
    skip = ("backups", "__pycache__", "legacy_quarantine", "tests", "vendor", "FISH_SOFTWARE_EVIDENCE")
    for base in (data / "tools", data / "lifekernel", data / "video", data / "houseviz", data / "lifeviz"):
        if not base.is_dir():
            continue
        for p in base.rglob("*.py"):
            if any(x in p.parts for x in skip):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if any(x in text for x in pats):
                hits.append(str(p.relative_to(data)))
    report["oldpath_hits"] = hits

    report["ok"] = (not report["source_status"] and bool(report["shell_processes"])
                    and all(report["ports"].values()) and not report["duplicate_procs"]
                    and not report["oldpath_hits"])
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
