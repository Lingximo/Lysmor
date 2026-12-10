# -*- coding: utf-8 -*-
"""Chat proactive policy (pure rules, wired via proactive_state).

Defines when the engine would be allowed to replace the old 30-minute timer.
No I/O, no messages, no LLM, no state writes.
"""
from __future__ import annotations

import time

QUIET_START = 23
QUIET_END = 8
MIN_PROACTIVE_GAP = 1800.0
MAX_PER_DAY = 4
MIN_USER_ACTIVE_GAP = 300.0
MAX_STATE_AGE = 300.0
CHAT_INTENTS = {"continue_topic", "seek_connection"}


def _quiet(now, start=QUIET_START, end=QUIET_END):
    hour = time.localtime(float(now)).tm_hour
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


def decide(record, *, now, last_proactive_at=0.0, last_user_at=0.0,
           daily_count=0, min_gap=MIN_PROACTIVE_GAP,
           max_per_day=MAX_PER_DAY, quiet_start=QUIET_START,
           quiet_end=QUIET_END, max_state_age=MAX_STATE_AGE):
    """Return {'allow': bool, 'reason': str, 'intent': str|None}.

    Wired through standalone_webchat._engine_proactive_decision; pure rules,
    no I/O, no messages, no state writes.
    """
    now = float(now)
    age = (record or {}).get("state_age_sec")
    if age is not None:
        try:
            if float(age) > float(max_state_age):
                return {"allow": False, "reason": "state_stale", "intent": None}
        except (TypeError, ValueError):
            return {"allow": False, "reason": "state_age_invalid", "intent": None}
    if not record or record.get("drives", {}).get("asleep"):
        return {"allow": False, "reason": "asleep", "intent": None}
    if _quiet(now, quiet_start, quiet_end):
        return {"allow": False, "reason": "quiet_hours", "intent": None}
    if int(daily_count or 0) >= int(max_per_day):
        return {"allow": False, "reason": "daily_budget", "intent": None}
    if last_proactive_at and now - float(last_proactive_at) < float(min_gap):
        return {"allow": False, "reason": "min_gap", "intent": None}
    if last_user_at and now - float(last_user_at) < float(MIN_USER_ACTIVE_GAP):
        return {"allow": False, "reason": "user_just_spoke", "intent": None}
    if not record.get("potential_action"):
        return {"allow": False, "reason": "below_action_threshold", "intent": None}
    chosen = record.get("chosen_intent") or {}
    kind = chosen.get("intent_kind")
    if kind not in CHAT_INTENTS:
        return {"allow": False, "reason": "not_chat_intent", "intent": kind}
    return {"allow": True, "reason": "state_driven", "intent": kind}
