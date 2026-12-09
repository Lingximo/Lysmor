# -*- coding: utf-8 -*-
"""Phase 5 arbitration rules (pure, shadow only).

Collects candidate actions from:
  engine, video/game event, room behavior, freeplay
then selects at most one. No I/O, no execution.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Candidate:
    source: str
    kind: str
    priority: int
    urgency: float
    reason: str = ""
    evidence: dict = field(default_factory=dict)


def _engine_candidate(engine):
    if not engine or not engine.get("potential_action"):
        return None
    chosen = engine.get("chosen_intent") or {}
    kind = chosen.get("intent_kind")
    if not kind:
        return None
    return Candidate(
        source="engine",
        kind=kind,
        priority=int(chosen.get("priority") or 55),
        urgency=float(chosen.get("urgency") or 0.0),
        reason="state_driven",
        evidence={"would_act_reason": engine.get("would_act_reason")},
    )


def _video_candidate(video):
    if not video or not video.get("would_speak"):
        return None
    return Candidate(
        source="video",
        kind="game_comment",
        priority=45,
        urgency=0.55,
        reason=str(video.get("reason") or ""),
        evidence={"event": video.get("event")},
    )


def _room_candidate(room):
    # 房间“有活动”只是状态，不等于主动动作。
    # 只有显式标记 candidate=True 的房间行为才进入主动仲裁。
    if not room or not room.get("candidate"):
        return None
    return Candidate(
        source="room",
        kind=str(room.get("candidate_kind") or "room_activity"),
        priority=30,
        urgency=float(room.get("urgency") or 0.35),
        reason="room_candidate",
        evidence={"room": room.get("room")},
    )


def _freeplay_candidate(free):
    if not free or not free.get("recent"):
        return None
    return Candidate(
        source="freeplay",
        kind="freeplay",
        priority=40,
        urgency=0.40,
        reason="recent_freeplay",
        evidence={"done": free.get("done")},
    )


QUIET_START = 23
QUIET_END = 8


def _quiet(now, start=QUIET_START, end=QUIET_END):
    hour = time.localtime(float(now)).tm_hour
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


def collect(engine=None, video=None, room=None, freeplay=None):
    out = []
    for c in (_engine_candidate(engine), _video_candidate(video),
              _room_candidate(room), _freeplay_candidate(freeplay)):
        if c is not None:
            out.append(c)
    return out


def arbitrate(candidates, *, engine, now=None):
    """At most one candidate; asleep/quiet suppress everything."""
    asleep = bool((engine or {}).get("drives", {}).get("asleep"))
    if asleep:
        return {
            "selected": None,
            "suppressed": [c.__dict__ for c in candidates],
            "reason": "asleep",
            "shadow_only": True,
        }
    if now is not None and _quiet(now):
        return {
            "selected": None,
            "suppressed": [c.__dict__ for c in candidates],
            "reason": "quiet_hours",
            "shadow_only": True,
        }
    if not candidates:
        return {"selected": None, "suppressed": [], "reason": "no_candidate",
                "shadow_only": True}
    ordered = sorted(candidates, key=lambda c: (-c.priority, -c.urgency))
    selected = ordered[0]
    return {
        "selected": selected.__dict__,
        "suppressed": [c.__dict__ for c in ordered[1:]],
        "reason": "selected",
        "shadow_only": True,
    }
