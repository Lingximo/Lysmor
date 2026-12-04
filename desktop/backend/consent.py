# -*- coding: utf-8 -*-
"""Per-account consent record for the Lysmor desktop shell."""
from __future__ import annotations

import json
import os
import time

CONSENT_VERSION = "lysmor-desktop-1.1"


class ConsentStore:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)

    def _path(self, username: str) -> str:
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in (username or "user"))[:80]
        return os.path.join(self.data_dir, "consent-%s.json" % safe)

    def _read(self, username: str) -> dict:
        try:
            with open(self._path(username), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def status(self, username: str) -> dict:
        d = self._read(username)
        return {
            "accepted": bool(d.get("accepted")),
            "version": d.get("version") or CONSENT_VERSION,
            "accepted_at": float(d.get("accepted_at") or 0.0),
        }

    def is_accepted(self, username: str) -> bool:
        d = self.status(username)
        return bool(d["accepted"] and d["version"] == CONSENT_VERSION)

    def set_accepted(self, username: str, accepted: bool) -> dict:
        d = {"version": CONSENT_VERSION, "accepted": bool(accepted),
             "accepted_at": time.time() if accepted else 0.0}
        path = self._path(username)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, path)
        return self.status(username)
