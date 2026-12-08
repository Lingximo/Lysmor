# -*- coding: utf-8 -*-
"""Find likely local fish-data roots and .fishpack files.

This is a bounded, local-only discovery. It never reads memory/persona content
and never uploads paths. The UI must ask the user before staging anything.
"""
from __future__ import annotations

import os
import time

SKIP_DIRS = {
    "Windows", "Program Files", "Program Files (x86)", "ProgramData",
    "AppData", "node_modules", ".git", "__pycache__", "site-packages",
    "backups", "$Recycle.Bin", "System Volume Information",
}
MAX_DEPTH = 3
MAX_RESULTS = 30


def _markers(path):
    out = []
    checks = (
        ("state/persona/identity.txt", "identity"),
        ("state/persona/identity_anchor.txt", "identity_anchor"),
        ("lifekernel/state/life_state.json", "life_state"),
        ("livingmemory/livingmemory.db", "memory_db"),
        ("state/relationship.json", "relationship"),
    )
    for rel, kind in checks:
        if os.path.isfile(os.path.join(path, rel.replace("/", os.sep))):
            out.append(kind)
    return out


def _roots():
    roots = []
    home = os.path.expanduser("~")
    for rel in ("Desktop", "Documents", "Downloads"):
        p = os.path.join(home, rel)
        if os.path.isdir(p):
            roots.append(p)
    for p in (r"D:\Lysmor\data\fish_runtime", r"C:\LysmorSuite\data\fish_runtime"):
        if os.path.isdir(p):
            roots.append(p)
    for letter in "CDEFGH":
        drive = letter + ":\\"
        if os.path.isdir(drive):
            roots.append(drive)
    return list(dict.fromkeys(roots))


def discover():
    results = []
    seen = set()

    def add(path, kind, confidence):
        path = os.path.abspath(path)
        if path in seen:
            return
        seen.add(path)
        try:
            mtime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(path)))
        except OSError:
            mtime = ""
        results.append({
            "path": path,
            "kind": kind,
            "confidence": round(confidence, 2),
            "mtime": mtime,
        })

    for root in _roots():
        base_depth = root.rstrip("\\/").count(os.sep)
        for cur, dirs, files in os.walk(root):
            depth = cur.rstrip("\\/").count(os.sep) - base_depth
            if depth > MAX_DEPTH:
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            markers = _markers(cur)
            if "life_state" in markers and ("identity" in markers or "identity_anchor" in markers):
                add(cur, "fish_root", 0.95 if "memory_db" in markers else 0.85)
                dirs[:] = []
                continue
            for name in files:
                low = name.lower()
                if low.endswith(".fishpack") or low.endswith(".fishpack.enc"):
                    add(os.path.join(cur, name), "fishpack", 0.8)
            if len(results) >= MAX_RESULTS:
                break
        if len(results) >= MAX_RESULTS:
            break
    results.sort(key=lambda x: (-x["confidence"], x["path"]))
    return {"ok": True, "count": len(results[:MAX_RESULTS]), "candidates": results[:MAX_RESULTS]}
