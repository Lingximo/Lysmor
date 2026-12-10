# -*- coding: utf-8 -*-
"""Proactive state, daily budget and engine decision.

The long-running loop lives in standalone_webchat because it needs reply and
push side effects; this module owns the read-only policy decision.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time

LOG = logging.getLogger(__name__)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def load_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else {}
    except Exception as exc:  # noqa: BLE001
        LOG.warning("proactive state load failed: %s", exc)
        return {}


def save_state(path: str, data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("proactive state save failed: %s", exc)


def daily_count(push_path: str, now: float) -> int:
    day = time.strftime("%Y-%m-%d", time.localtime(float(now)))
    n = 0
    try:
        with open(push_path, encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                    ts = float(rec.get("ts") or 0)
                except Exception as exc:  # noqa: BLE001
                    LOG.debug("suppressed exception at %s:%d: %s", __name__, 50, exc)
                    continue
                if time.strftime("%Y-%m-%d", time.localtime(ts)) == day:
                    n += 1
    except Exception as exc:  # noqa: BLE001
        LOG.warning("proactive daily count failed: %s", exc)
    return n


def engine_decision(now: float, *, state_path: str, push_path: str,
                    last_user_at: float = 0.0) -> tuple[dict | None, dict]:
    try:
        from lifekernel import initiative_bridge, initiative_chat_policy
        rec = initiative_bridge.read_decision(now=now)
        st = load_state(state_path)
        pol = initiative_chat_policy.decide(
            rec, now=now,
            last_proactive_at=float(st.get("last_at") or 0),
            last_user_at=float(last_user_at or 0),
            daily_count=daily_count(push_path, now),
        )
        return rec, pol
    except Exception as exc:  # noqa: BLE001
        LOG.warning("proactive engine decision failed: %s", exc)
        return None, {"allow": False, "reason": "engine_error"}
