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
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, dict):
        raise ValueError("proactive state 不是 object")
    return obj


def save_state(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def daily_count(push_path: str, now: float) -> int:
    day = time.strftime("%Y-%m-%d", time.localtime(float(now)))
    n = 0
    if not os.path.exists(push_path):
        return n
    with open(push_path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            ts = float(rec.get("ts") or 0)
            if time.strftime("%Y-%m-%d", time.localtime(ts)) == day:
                n += 1
    return n


def engine_decision(now: float, *, state_path: str, push_path: str,
                    last_user_at: float = 0.0) -> tuple[dict, dict]:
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
