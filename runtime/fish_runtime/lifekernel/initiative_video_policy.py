# -*- coding: utf-8 -*-
"""Phase 5/7 video proactive decision (pure).

The old event loop remains the expression/audio transport, but speaking is
now gated by the unified engine + arbiter. No I/O.
"""
from __future__ import annotations

import logging

LOG = logging.getLogger(__name__)

import os
import time

VIDEO_EVENTS = {"death", "victory", "low_hp"}
MAX_AGE = 30.0
THROTTLE = 90.0


def video_candidate(event, now, last_spoke_at=0.0):
    if not event:
        return {"would_speak": False, "reason": "no_event"}
    age = float(now) - float(event.get("time") or 0)
    if age > MAX_AGE:
        return {"would_speak": False, "reason": "stale_event", "age_sec": round(age, 1)}
    kind = str(event.get("event") or "")
    if kind not in VIDEO_EVENTS:
        return {"would_speak": False, "reason": "not_key_event", "event": kind}
    if last_spoke_at and now - float(last_spoke_at) < THROTTLE:
        return {"would_speak": False, "reason": "throttle", "event": kind}
    return {"would_speak": True, "reason": "fresh_key_event", "event": kind,
            "age_sec": round(age, 1)}


def decide(record, event, now=None, last_spoke_at=0.0):
    now = time.time() if now is None else float(now)
    cand = video_candidate(event, now, last_spoke_at)
    if not cand["would_speak"]:
        return {"allow": False, "reason": cand["reason"], "candidate": cand}
    try:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from lifekernel import initiative_phase5_arbiter as arb
        candidates = arb.collect(engine=record, video=cand)
        decision = arb.arbitrate(candidates, engine=record or {}, now=now)
    except Exception as exc:  # noqa: BLE001
        LOG.debug("suppressed exception at %s:%d: %s", __name__, 47, exc)
        return {"allow": False, "reason": "arbiter_error", "error": str(exc)[:120]}
    selected = decision.get("selected") or {}
    if selected.get("source") == "video":
        return {"allow": True, "reason": "video_selected",
                "candidate": cand, "decision": decision}
    return {"allow": False,
            "reason": decision.get("reason") or "engine_priority",
            "selected_source": selected.get("source"),
            "candidate": cand,
            "decision": decision}
