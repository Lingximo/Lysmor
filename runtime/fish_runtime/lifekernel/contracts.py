# -*- coding: utf-8 -*-
"""LifeKernel 契约校验（M0，纯函数，无 I/O）。"""
from __future__ import annotations

import math
import re
import time
import uuid

EVENT_KINDS = {"fact", "interpretation", "decision", "feedback", "incident", "recovery"}

FACT_TYPES = {
    "message_observed", "physiology_sampled", "vision_observed",
    "screen_observed", "activity_observed", "game_event_observed",
    "action_attempted", "reaction_observed", "human_correction",
}
INTERPRETATION_TYPES = {
    "appraisal_made", "memory_recalled", "need_conflict_detected",
}
DECISION_TYPES = {
    "intention_committed", "behavior_scheduled", "expression_delivered",
    "feedback_recorded",
}
INCIDENT_TYPES = {"kernel_failure", "state_corrupt", "layer_failure", "expression_failure"}
RECOVERY_TYPES = {"recovery_completed"}

EVENT_ID_RE = re.compile(r"^evt_[0-9a-f]{8,32}$")
TRACE_ID_RE = re.compile(r"^trace_[0-9a-f]{8,32}$")
INTENTION_ID_RE = re.compile(r"^int_[0-9a-f]{8,32}$")
COMMAND_ID_RE = re.compile(r"^cmd_[0-9a-f]{8,32}$")
EXPRESSION_ID_RE = re.compile(r"^exp_[0-9a-f]{8,32}$")
MEMORY_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")

BEHAVIORS = {
    "idle", "observe", "speak_short", "speak_long", "ask_for_care",
    "seek_food", "seek_water", "rest", "play", "game_banter",
}

STATE_MODES = {"awake", "asleep", "groggy"}
ACTIVITIES = {"idle", "companion", "game", "video", "chatting", "auto_look"}


class ContractError(ValueError):
    pass


def _uuid(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:16]


def new_event(*, kind: str, source: str, type: str, payload: dict | None = None,
              trace_id: str = "", confidence: float = 1.0,
              provenance: dict | None = None, schema_version: int = 1) -> dict:
    return {
        "event_id": _uuid("evt_"),
        "seq": 0,
        "trace_id": trace_id or _uuid("trace_"),
        "ts": time.time(),
        "kind": kind,
        "source": source,
        "type": type,
        "schema_version": int(schema_version),
        "confidence": float(confidence),
        "provenance": dict(provenance or {}),
        "payload": dict(payload or {}),
    }


def _require(cond, msg):
    if not cond:
        raise ContractError(msg)


def _id(pat, value, label):
    _require(isinstance(value, str) and bool(pat.match(value)),
             "%s 格式非法: %r" % (label, value))


def validate_event(ev: dict) -> dict:
    _require(isinstance(ev, dict), "event 必须是 dict")
    _id(EVENT_ID_RE, ev.get("event_id"), "event_id")
    _id(TRACE_ID_RE, ev.get("trace_id"), "trace_id")
    _require(isinstance(ev.get("seq"), int) and ev["seq"] >= 0, "seq 必须是非负整数")
    _require(isinstance(ev.get("ts"), (int, float)) and math.isfinite(float(ev["ts"])), "ts 非法")
    kind = ev.get("kind")
    _require(kind in EVENT_KINDS, "kind 非法: %r" % (kind,))
    _require(isinstance(ev.get("source"), str) and ev["source"].strip(), "source 不能为空")
    typ = ev.get("type")
    _require(isinstance(typ, str) and typ, "type 不能为空")
    allowed = {
        "fact": FACT_TYPES, "interpretation": INTERPRETATION_TYPES,
        "decision": DECISION_TYPES, "incident": INCIDENT_TYPES,
        "recovery": RECOVERY_TYPES, "feedback": DECISION_TYPES,
    }[kind]
    _require(typ in allowed, "kind=%s 不允许 type=%r" % (kind, typ))
    _require(isinstance(ev.get("schema_version"), int) and ev["schema_version"] >= 1,
             "schema_version 非法")
    c = ev.get("confidence")
    _require(isinstance(c, (int, float)) and 0.0 <= float(c) <= 1.0, "confidence 越界")
    _require(isinstance(ev.get("provenance"), dict), "provenance 必须是 dict")
    _require(isinstance(ev.get("payload"), dict), "payload 必须是 dict")
    return ev


def validate_state(st: dict, *, event_seq: int | None = None) -> dict:
    _require(isinstance(st, dict), "state 必须是 dict")
    for k in ("schema_version", "version", "updated_at", "freshness", "interoception",
              "regulation", "motivational", "behavior", "needs", "layer_health"):
        _require(k in st, "state 缺少字段 %s" % k)
    _require(int(st["schema_version"]) >= 1, "state schema_version 非法")
    _require(isinstance(st["version"], int) and st["version"] >= 1, "state version 非法")
    _require(isinstance(st["updated_at"], (int, float)) and math.isfinite(float(st["updated_at"])),
             "updated_at 非法")
    if event_seq is not None:
        _require(int(st.get("last_event_seq", -1)) == int(event_seq),
                 "last_event_seq 不一致")
    for block in ("freshness", "interoception", "regulation", "motivational",
                  "behavior", "needs", "layer_health"):
        _require(isinstance(st[block], dict), "%s 必须是 dict" % block)
    _require(st["behavior"].get("mode") in STATE_MODES,
             "behavior.mode 非法: %r" % (st["behavior"].get("mode"),))
    _require(st["behavior"].get("activity") in ACTIVITIES,
             "behavior.activity 非法: %r" % (st["behavior"].get("activity"),))
    for k, v in (st["needs"] or {}).items():
        _require(isinstance(v, (int, float)) and 0.0 <= float(v) <= 1.0,
                 "need %s 越界" % k)
    for layer in ("L3", "L2", "L0"):
        _require(layer in st["layer_health"], "layer_health 缺少 %s" % layer)
        _require(isinstance(st["layer_health"][layer], dict), "layer_health.%s 必须是 dict" % layer)
    return st


def validate_intention(it: dict, *, current_state_version: int | None = None,
                       memory_ids: set | None = None) -> dict:
    _require(isinstance(it, dict), "intention 必须是 dict")
    _id(INTENTION_ID_RE, it.get("intention_id"), "intention_id")
    _id(TRACE_ID_RE, it.get("trace_id"), "trace_id")
    _require(isinstance(it.get("issued_at"), (int, float)), "issued_at 非法")
    _require(isinstance(it.get("base_state_version"), int) and it["base_state_version"] >= 1,
             "base_state_version 非法")
    if current_state_version is not None:
        _require(int(it["base_state_version"]) == int(current_state_version),
                 "intention 基于旧 state version")
    opts = it.get("options_considered")
    _require(isinstance(opts, list) and len(opts) >= 2, "options_considered 至少 2 个")
    _require(len({str(x) for x in opts}) == len(opts), "options_considered 不能重复")
    chosen = it.get("chosen_action")
    _require(isinstance(chosen, str) and chosen, "chosen_action 不能为空")
    _require(chosen in [str(x) for x in opts], "chosen_action 不在 options 中")
    reasons = it.get("reasons")
    _require(isinstance(reasons, list) and len(reasons) >= 1, "reasons 不能为空")
    _require(isinstance(it.get("tradeoffs"), list), "tradeoffs 必须是 list")
    _require(isinstance(it.get("what_would_change_my_mind"), list) and
             len(it["what_would_change_my_mind"]) >= 1,
             "what_would_change_my_mind 不能为空")
    c = it.get("confidence")
    _require(isinstance(c, (int, float)) and 0.0 <= float(c) <= 1.0, "confidence 越界")
    _require(isinstance(it.get("ttl_sec"), (int, float)) and float(it["ttl_sec"]) > 0,
             "ttl_sec 必须 > 0")
    refs = it.get("memory_refs") or []
    _require(isinstance(refs, list), "memory_refs 必须是 list")
    for ref in refs:
        if isinstance(ref, int):
            key = str(ref)
        else:
            _require(isinstance(ref, str) and bool(MEMORY_ID_RE.match(ref)),
                     "memory_ref 非法: %r" % (ref,))
            key = ref
        if memory_ids is not None:
            _require(ref in memory_ids or key in memory_ids,
                     "memory_ref 不存在: %r" % (ref,))
    _require(isinstance(it.get("constraints"), dict), "constraints 必须是 dict")
    _require(isinstance(it.get("constraints", {}).get("max_chars"), int) and
             int(it["constraints"]["max_chars"]) > 0, "constraints.max_chars 非法")
    return it


def validate_behavior_command(cmd: dict, *, intention: dict | None = None,
                              now: float | None = None,
                              current_state_version: int | None = None) -> dict:
    _require(isinstance(cmd, dict), "command 必须是 dict")
    _id(COMMAND_ID_RE, cmd.get("command_id"), "command_id")
    _id(INTENTION_ID_RE, cmd.get("intention_id"), "intention_id")
    _id(TRACE_ID_RE, cmd.get("trace_id"), "trace_id")
    _require(cmd.get("behavior") in BEHAVIORS, "behavior 非法: %r" % (cmd.get("behavior"),))
    _require(isinstance(cmd.get("priority"), int), "priority 必须是 int")
    _require(isinstance(cmd.get("ttl_sec"), (int, float)) and float(cmd["ttl_sec"]) > 0,
             "ttl_sec 必须 > 0")
    _require(isinstance(cmd.get("created_at"), (int, float)), "created_at 非法")
    now = time.time() if now is None else float(now)
    _require(now - float(cmd["created_at"]) <= float(cmd["ttl_sec"]), "command 已过期")
    if intention is not None:
        _require(cmd["intention_id"] == intention.get("intention_id"), "intention_id 不匹配")
        _require(cmd["behavior"] == intention.get("chosen_action"), "behavior 不是意图选中的动作")
        if current_state_version is not None:
            _require(int(intention.get("base_state_version") or -1) == int(current_state_version),
                     "intention 基于旧 state version")
    return cmd


def validate_expression(exp: dict) -> dict:
    _require(isinstance(exp, dict), "expression 必须是 dict")
    _id(EXPRESSION_ID_RE, exp.get("expression_id"), "expression_id")
    _id(COMMAND_ID_RE, exp.get("command_id"), "command_id")
    _require(isinstance(exp.get("channel"), str) and exp["channel"].strip(), "channel 不能为空")
    _require(isinstance(exp.get("text"), str), "text 必须是 str")
    _require(isinstance(exp.get("audio"), bool), "audio 必须是 bool")
    _require(isinstance(exp.get("idempotency_key"), str) and exp["idempotency_key"],
             "idempotency_key 不能为空")
    return exp


def new_incident(*, component: str, severity: str, symptom: str,
                 root_cause_if_known: str = "", state_before: dict | None = None,
                 state_after: dict | None = None, actions_taken: list | None = None,
                 requires_human: bool = True, trace_id: str = "") -> dict:
    _require(severity in ("degraded", "down", "corrupt"), "severity 非法")
    return new_event(
        kind="incident", source="life_kernel", type="kernel_failure",
        trace_id=trace_id, confidence=1.0,
        payload={
            "component": component,
            "severity": severity,
            "symptom": symptom,
            "root_cause_if_known": root_cause_if_known,
            "state_before": dict(state_before or {}),
            "state_after": dict(state_after or {}),
            "actions_taken": list(actions_taken or []),
            "requires_human": bool(requires_human),
        },
    )
