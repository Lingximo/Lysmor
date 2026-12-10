# -*- coding: utf-8 -*-
"""主动性引擎 → 自主任务适配层（Phase 3 第一步）。

当前阶段只做只读判断，不直接执行任何动作。
未来 persona_autonomy 通过本模块决定 eat/drink/rest 是否放行，
但必须显式开启 feature flag，默认不启用。
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lifekernel import initiative_engine as ie  # noqa: E402

# 自主任务动作 → 引擎 intent（可多个）
ACTION_TO_INTENTS = {
    "eat": ("seek_food",),
    "drink": ("seek_water",),
    "rest": ("rest",),
}
# activity 没有独立 intent：只在引擎有 potential、醒着、且没有未满足需求时允许。
ACTIVITY_REQUIRES_POTENTIAL = True
NEED_INTENTS = frozenset({"seek_food", "seek_water", "rest"})

PAUSE_FILE = os.path.join(ROOT, "state", "persona", "INITIATIVE_PAUSE")


def _pause_file():
    return os.environ.get("LYSMOR_INITIATIVE_PAUSE_FILE") or PAUSE_FILE


def paused():
    return os.path.isfile(_pause_file())



def read_decision(now=None, state_path=None, chat_db=None):
    """只读计算一次当前意图，供适配层使用。"""
    inp = ie.build_input(state_path=state_path, chat_db=chat_db)
    return ie.evaluate(inp, now=now)


def allowed_actions(record):
    """从影子记录中提取允许放行的自主动作。

    条件：
      - potential_action 为真
      - 存在对应 intent（不要求它是最高的 chosen）
      - activity 只要求 potential + 醒着，且没有 seek_food/seek_water/rest
        这类未满足需求；有需求时只允许对应的 eat/drink/rest。
    """
    if not record or not record.get("potential_action"):
        return set()
    kinds = {x.get("intent_kind") for x in (record.get("intents") or [])}
    out = set()
    for act, wanted in ACTION_TO_INTENTS.items():
        if any(k in kinds for k in wanted):
            out.add(act)
    drives = record.get("drives") or {}
    if (ACTIVITY_REQUIRES_POTENTIAL and drives and not drives.get("asleep")
            and not (kinds & NEED_INTENTS)):
        out.add("activity")
    return out


def decide(now=None):
    rec = read_decision(now=now)
    return {"record": rec, "allowed": sorted(allowed_actions(rec))}


def takeover_enabled():
    return os.environ.get("LYSMOR_INITIATIVE_TAKEOVER", "").strip().lower() in ("1", "gate")


def gate(action, record, mode):
    """Return (allowed, reason) for one autonomy action.

    mode:
      off / unset -> allowed (old behavior)
      dry         -> allowed, but reason='dry'
      gate / 1    -> only allowed when the engine permits this action
    """
    mode = str(mode or "").strip().lower()
    if mode not in ("dry", "gate", "1"):
        return True, "off"
    if mode == "dry":
        return True, "dry"
    if paused():
        return True, "paused"
    action = str(action or "")
    if action not in ACTION_TO_INTENTS and action != "activity":
        return True, "not_gated"
    age = (record or {}).get("state_age_sec")
    if age is not None and float(age) > 300.0:
        return True, "bypass_stale_state"
    if not record or not record.get("potential_action"):
        return False, "no_potential_action"
    return action in allowed_actions(record), "initiative_allowed" if action in allowed_actions(record) else "initiative_blocked"


if __name__ == "__main__":
    import json
    print(json.dumps(decide(), ensure_ascii=False, indent=1, default=str))
