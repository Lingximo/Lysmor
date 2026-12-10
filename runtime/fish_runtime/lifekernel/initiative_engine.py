# -*- coding: utf-8 -*-
"""主动性 Phase 1 只读影子引擎。

只读：
  - lifekernel/state/life_state.json（当前扁平真值）
  - state/persona/traits.json
  - state/relationship.json
  - lifekernel/state/standalone_chat.db（最近消息）

只做：
  - 计算驱力/未完成话题/意图/urgency
  - 用 contracts.validate_intention 校验意图结构
  - 输出 shadow 日志

不做：
  - 发消息 / 开陪玩 / 开视频 / 自由玩
  - 调用 LLM
  - 写 life_state / 记忆 / 人设 / 日记
"""
from __future__ import annotations

import logging

LOG = logging.getLogger(__name__)

import argparse
import json
import math
import os
import sqlite3
import sys
import time
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "lifekernel", "state", "life_state.json")
CHAT_DB = os.path.join(ROOT, "lifekernel", "state", "standalone_chat.db")
TRAITS = os.path.join(ROOT, "state", "persona", "traits.json")
RELATION = os.path.join(ROOT, "state", "relationship.json")
SHADOW_LOG = os.path.join(ROOT, "logs", "initiative_shadow.jsonl")

sys.path.insert(0, ROOT)
from lifekernel import contracts  # noqa: E402

BEHAVIOR_FOR_INTENT = {
    "continue_topic": "speak_short",
    "seek_connection": "ask_for_care",
    "seek_water": "seek_water",
    "seek_food": "seek_food",
    "rest": "rest",
}

# Phase 2 校准参数（先固定值，后续用影子回放调）
ACTION_THRESHOLD = 0.60
CONTINUE_TENSION_THRESHOLD = 0.20
CONNECTION_THRESHOLD = 0.48
WATER_THRESHOLD = 0.65
FOOD_THRESHOLD = 0.70
REST_ENERGY_THRESHOLD = 0.30


def _load_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception as exc:  # noqa: BLE001
        LOG.debug("suppressed exception at %s:%d: %s", __name__, 66, exc)
        return default


def _num(value, default=0.0):
    try:
        x = float(value)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, float(x)))


def recent_messages(limit=16, db_path=None):
    """只读最近消息；不返回原文正文，只返回角色/长度/时间。"""
    out = []
    try:
        path = db_path or os.environ.get("LYSMOR_INITIATIVE_CHAT_DB") or CHAT_DB
        con = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
        try:
            rows = con.execute(
                "select role, content, ts from messages order by id desc limit ?",
                (int(limit),),
            ).fetchall()
        finally:
            con.close()
    except Exception as exc:  # noqa: BLE001
        LOG.debug("suppressed exception at %s:%d: %s", __name__, 95, exc)
        return out
    for role, content, ts in reversed(rows):
        role = str(role or "")
        text = str(content or "")
        out.append({
            "role": role,
            "length": len(text),
            "ts": _num(ts, 0.0),
            "is_question": text.rstrip().endswith(("？", "?", "吗", "呢")),
        })
    return out


def derive_open_loop(messages, now):
    """从最近消息派生未完成话题；只返回结构，不含原文。"""
    if not messages:
        return None
    last = messages[-1]
    if last["role"] in ("assistant", "bot", "model"):
        if not last["is_question"]:
            return None
        kind = "her_question"
        start = last["ts"]
    elif last["role"] == "user":
        # 用户已经回了最后一句；这不是未完成话题。
        return None
    else:
        return None
    age = max(0.0, float(now) - float(start or now))
    importance = 0.55 if kind == "her_question" else 0.70
    tension = _clamp((age / 1800.0) * importance, 0.0, 1.0)
    return {
        "kind": kind,
        "age_sec": round(age, 1),
        "importance": importance,
        "tension": round(tension, 4),
    }


def build_input(state=None, messages=None, traits=None, relationship=None,
                state_path=None, chat_db=None):
    if state is None:
        path = state_path or os.environ.get("LYSMOR_INITIATIVE_STATE_PATH") or STATE
        state = _load_json(path)
    traits = traits if traits is not None else _load_json(TRAITS)
    relationship = relationship if relationship is not None else _load_json(RELATION)
    messages = messages if messages is not None else recent_messages(
        db_path=chat_db or os.environ.get("LYSMOR_INITIATIVE_CHAT_DB"))
    state_ok = isinstance(state, dict) and bool(state)
    return {
        "now": time.time(),
        "state": state or {},
        "state_ok": state_ok,
        "traits": traits or {},
        "relationship": relationship or {},
        "messages": messages or [],
    }


def compute_drives(state):
    return {
        "hunger": _clamp(_num(state.get("hunger"))),
        "thirst": _clamp(_num(state.get("thirst"))),
        "energy": _clamp(_num(state.get("energy"))),
        "pain": _clamp(_num(state.get("pain"))),
        "cramps": _clamp(_num(state.get("cramps"))),
        "oxytocin": _clamp(_num(state.get("oxytocin"))),
        "dopamine": _clamp(_num(state.get("dopamine"))),
        "serotonin": _clamp(_num(state.get("serotonin"))),
        "cortisol": _clamp(_num(state.get("cortisol"))),
        "loneliness": _clamp(_num(state.get("loneliness"))),
        "clinginess": _clamp(_num(state.get("clinginess"))),
        "valence": max(-1.0, min(1.0, _num(state.get("valence")))),
        "happiness": _clamp(_num(state.get("happiness"))),
        "sadness": _clamp(_num(state.get("sadness"))),
        "anger": _clamp(_num(state.get("anger"))),
        "fear": _clamp(_num(state.get("fear"))),
        "worry": _clamp(_num(state.get("worry"))),
        "dread": _clamp(_num(state.get("dread"))),
        "irritability": _clamp(_num(state.get("irritability"))),
        "asleep": bool(state.get("asleep")),
        "activity": str(state.get("activity") or ""),
    }


def _trait_value(traits, name, default=0.5):
    try:
        return _clamp(_num((traits.get("signed") or {}).get(name, {}).get("value"), default))
    except Exception as exc:  # noqa: BLE001
        LOG.debug("suppressed exception at %s:%d: %s", __name__, 184, exc)
        return default


def compute_appraisal(drives, traits, relationship, open_loop):
    warmth = _trait_value(traits, "trait_warmth", 0.45)
    sensitivity = _trait_value(traits, "trait_sensitivity", 0.42)
    dependence = _clamp(_num(relationship.get("dependence"), 0.3))
    social_deficit = _clamp(
        0.42 * drives["loneliness"]
        + 0.28 * drives["clinginess"]
        + 0.12 * (1.0 - drives["valence"])
        + 0.10 * dependence
        + 0.08 * warmth
    )
    unfinished = _clamp(
        (open_loop or {}).get("tension", 0.0) * (0.65 + 0.35 * sensitivity)
    )
    return {
        "social_deficit": round(social_deficit, 4),
        "unfinished_tension": round(unfinished, 4),
        "fatigue": round(_clamp(1.0 - drives["energy"]), 4),
        "pain_load": round(_clamp(max(drives["pain"], drives["cramps"])), 4),
    }


def _new_intent(*, kind, urgency, reasons, now, ttl_sec=300.0, priority=40):
    chosen = BEHAVIOR_FOR_INTENT.get(kind)
    if not chosen:
        raise ValueError("unknown intent kind: %r" % kind)
    options = [chosen, "wait"]
    return {
        "intention_id": "int_" + uuid.uuid4().hex[:16],
        "trace_id": "trace_" + uuid.uuid4().hex[:16],
        "issued_at": float(now),
        "base_state_version": 1,
        "situation_frame": "initiative_engine_phase1_shadow",
        "salient_needs": [],
        "memory_refs": [],
        "options_considered": options,
        "chosen_action": chosen,
        "reasons": reasons,
        "tradeoffs": ["不打扰", "可能错过开口时机"],
        "what_would_change_my_mind": ["用户明确在忙", "进入静默时段", "状态过期"],
        "confidence": float(_clamp(urgency, 0.0, 1.0)),
        "ttl_sec": float(ttl_sec),
        "priority": int(priority),
        "constraints": {"max_chars": 120},
        "intent_kind": kind,
        "urgency": round(float(urgency), 4),
    }


def evaluate(inp, now=None, quiet_start=23, quiet_end=8):
    if now is None:
        try:
            now = float(os.environ.get("LYSMOR_INITIATIVE_NOW") or "")
        except ValueError:
            now = time.time()
    now = float(now)
    if inp.get("state_ok", True) is False:
        return {
            "at": now,
            "ok": False,
            "state_unavailable": True,
            "state_updated_at": 0,
            "state_age_sec": None,
            "drives": {},
            "appraisal": {},
            "open_loop": None,
            "intents": [],
            "chosen_intent": None,
            "top_urgency": 0.0,
            "action_threshold": ACTION_THRESHOLD,
            "potential_action": False,
            "would_act": False,
            "would_act_reason": "state_unavailable",
            "shadow_only": True,
        }
    state = inp.get("state") or {}
    drives = compute_drives(state)
    messages = inp.get("messages") or []
    open_loop = derive_open_loop(messages, now)
    appraisal = compute_appraisal(
        drives, inp.get("traits") or {}, inp.get("relationship") or {}, open_loop
    )
    intents = []
    if open_loop and appraisal["unfinished_tension"] >= CONTINUE_TENSION_THRESHOLD:
        urgency = 0.30 + 0.55 * appraisal["unfinished_tension"] + 0.15 * appraisal["social_deficit"]
        intents.append(_new_intent(
            kind="continue_topic",
            urgency=urgency,
            reasons=["未完成话题张力 %.2f" % appraisal["unfinished_tension"]],
            now=now,
            priority=55,
        ))
    if appraisal["social_deficit"] >= CONNECTION_THRESHOLD:
        urgency = 0.25 + 0.65 * appraisal["social_deficit"] + 0.10 * appraisal["unfinished_tension"]
        intents.append(_new_intent(
            kind="seek_connection",
            urgency=urgency,
            reasons=["社交需要 %.2f" % appraisal["social_deficit"]],
            now=now,
            priority=45,
        ))
    if drives["thirst"] >= WATER_THRESHOLD:
        intents.append(_new_intent(
            kind="seek_water",
            urgency=0.35 + 0.55 * drives["thirst"],
            reasons=["口渴 %.2f" % drives["thirst"]],
            now=now,
            priority=60,
        ))
    if drives["hunger"] >= FOOD_THRESHOLD:
        intents.append(_new_intent(
            kind="seek_food",
            urgency=0.35 + 0.55 * drives["hunger"],
            reasons=["饥饿 %.2f" % drives["hunger"]],
            now=now,
            priority=58,
        ))
    if drives["energy"] <= REST_ENERGY_THRESHOLD:
        intents.append(_new_intent(
            kind="rest",
            urgency=0.35 + 0.55 * appraisal["fatigue"],
            reasons=["精力 %.2f" % drives["energy"]],
            now=now,
            priority=50,
        ))

    # 结构校验：影子也必须符合现有 intention 契约
    for it in intents:
        contracts.validate_intention(it)

    top_urgency = max((x["urgency"] for x in intents), default=0.0)
    hour = time.localtime(now).tm_hour
    qs, qe = int(quiet_start), int(quiet_end)
    if qs <= qe:
        quiet = qs <= hour < qe
    else:
        quiet = hour >= qs or hour < qe
    if drives["asleep"]:
        would_act, why = False, "asleep"
    elif quiet:
        would_act, why = False, "quiet_hours"
    elif not intents:
        would_act, why = False, "no_intent_above_threshold"
    elif top_urgency < ACTION_THRESHOLD:
        would_act, why = False, "intent_below_action_threshold"
    else:
        would_act, why = False, "shadow_only"  # Phase 1/2 永不执行

    potential_action = bool(intents and top_urgency >= ACTION_THRESHOLD
                             and not drives["asleep"] and not quiet)
    chosen = None
    if intents:
        chosen = max(intents, key=lambda x: x["urgency"])
        chosen = {
            "intention_id": chosen["intention_id"],
            "intent_kind": chosen["intent_kind"],
            "chosen_action": chosen["chosen_action"],
            "urgency": chosen["urgency"],
            "reasons": chosen["reasons"],
        }
    state_updated_at = _num(state.get("last_update"), 0.0)
    return {
        "at": now,
        "ok": True,
        "state_unavailable": False,
        "state_updated_at": state_updated_at,
        "state_age_sec": round(max(0.0, float(now) - state_updated_at), 1) if state_updated_at else None,
        "state_version": 1,
        "drives": drives,
        "appraisal": appraisal,
        "open_loop": open_loop,
        "intents": intents,
        "chosen_intent": chosen,
        "top_urgency": round(top_urgency, 4),
        "action_threshold": ACTION_THRESHOLD,
        "potential_action": potential_action,
        "would_act": bool(would_act),
        "would_act_reason": why,
        "shadow_only": True,
    }


def append_shadow(record, path=SHADOW_LOG):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    with open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    return path


def main(argv=None):
    global STATE, CHAT_DB
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--interval", type=float, default=60.0)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--state", default=STATE)
    ap.add_argument("--chat-db", default=CHAT_DB)
    ap.add_argument("--log", default=SHADOW_LOG)
    args = ap.parse_args(argv)
    STATE = args.state
    CHAT_DB = args.chat_db
    samples = max(1, int(args.samples or 1))
    interval = max(0.0, float(args.interval or 0.0))
    for i in range(samples):
        inp = build_input()
        rec = evaluate(inp)
        rec["sample_index"] = i
        print(json.dumps({
            "sample_index": i,
            "asleep": rec["drives"]["asleep"],
            "top_intent": (rec.get("chosen_intent") or {}).get("intent_kind"),
            "top_urgency": rec["top_urgency"],
            "potential_action": rec["potential_action"],
            "would_act": rec["would_act"],
            "would_act_reason": rec["would_act_reason"],
        }, ensure_ascii=False))
        if not args.dry:
            append_shadow(rec, args.log)
        if i + 1 < samples and interval > 0:
            time.sleep(interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
