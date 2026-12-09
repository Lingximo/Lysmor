# -*- coding: utf-8 -*-
"""代谢资源预算参考实现（开源参考层，不默认接入 runtime）。

这不是医疗/生物仿真；只演示有限资源、基础消耗、活动成本和
outcome 后才允许补充资源的设计。默认不会被 fish runtime 导入。

单位均为 0.0–1.0 的归一化量，时间单位为小时。
"""
from __future__ import annotations

DEFAULT = {"energy": 0.70, "water": 0.80, "glucose": 0.65}
BASAL_ENERGY_DAY = 0.30
BASAL_WATER_DAY = 0.55
GLUCOSE_USE_DAY = 0.30
SLEEP_BASAL_FACTOR = 0.60
ACTIVITY_ENERGY_DAY = 0.10
ACTIVITY_WATER_DAY = 0.12
STRESS_ENERGY_DAY = 0.06
IMMUNE_ENERGY_DAY = 0.06
FOOD_ENERGY = 0.11
FOOD_GLUCOSE = 0.09
WATER_INTAKE = 0.15

ACTION_COST = {
    "chat": {"energy": 0.004, "water": 0.001},
    "contact": {"energy": 0.006, "water": 0.001},
    "self_play": {"energy": 0.012, "water": 0.004},
    "food": {"energy": 0.002, "water": 0.0},
    "water": {"energy": 0.001, "water": 0.0},
    "rest": {"energy": 0.0, "water": 0.0},
    "silent": {"energy": 0.0, "water": 0.0},
}


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(v)))


def step(state: dict, *, dt_hours: float, activity: float = 0.0,
         stress: float = 0.0, immune: float = 0.0, asleep: bool = False,
         food: float = 0.0, water: float = 0.0) -> dict:
    """推进一个时间步，返回 {state, ledger}；不修改入参。"""
    if dt_hours < 0:
        raise ValueError("dt_hours 不能为负")
    out = dict(state)
    dt = float(dt_hours) / 24.0
    e0 = _clamp(out.get("energy", DEFAULT["energy"]))
    w0 = _clamp(out.get("blood_volume", DEFAULT["water"]))
    g0 = _clamp(out.get("glucose", DEFAULT["glucose"]))

    food = _clamp(food)
    water = _clamp(water)
    e_in = food * FOOD_ENERGY
    g_in = food * FOOD_GLUCOSE
    w_in = water * WATER_INTAKE

    basal = BASAL_ENERGY_DAY * (SLEEP_BASAL_FACTOR if asleep else 1.0) * dt
    e_out = (basal + ACTIVITY_ENERGY_DAY * _clamp(activity) * dt
             + STRESS_ENERGY_DAY * _clamp(stress) * dt
             + IMMUNE_ENERGY_DAY * _clamp(immune) * dt)
    w_out = (BASAL_WATER_DAY * dt
             + ACTIVITY_WATER_DAY * _clamp(activity) * dt)
    g_out = GLUCOSE_USE_DAY * dt * (1.0 + 0.5 * _clamp(activity))

    e = _clamp(e0 + e_in - e_out)
    w = _clamp(w0 + w_in - w_out)
    g = _clamp(g0 + g_in - g_out)

    out["energy"] = round(e, 6)
    out["blood_volume"] = round(w, 6)
    out["glucose"] = round(g, 6)
    out["hunger"] = round(_clamp(
        0.80 * max(0.0, (0.70 - e) / 0.70)
        + 0.40 * max(0.0, (0.50 - g) / 0.50)), 6)
    out["thirst"] = round(_clamp(max(0.0, (0.80 - w) / 0.80)), 6)
    return {
        "state": out,
        "ledger": {
            "energy": {"start": e0, "in": e_in, "out": e_out, "end": e},
            "water": {"start": w0, "in": w_in, "out": w_out, "end": w},
            "glucose": {"start": g0, "in": g_in, "out": g_out, "end": g},
        },
    }


def intake_amounts(state: dict) -> dict:
    """按当前缺口计算一次 outcome 最多补多少，防止过食顶格。"""
    e = _clamp(state.get("energy", DEFAULT["energy"]))
    w = _clamp(state.get("blood_volume", DEFAULT["water"]))
    g = _clamp(state.get("glucose", DEFAULT["glucose"]))
    return {
        "food": round(min(1.0, max(max(0.0, 0.70 - e) / FOOD_ENERGY,
                                  max(0.0, 0.50 - g) / FOOD_GLUCOSE)), 6),
        "water": round(min(1.0, max(0.0, 0.80 - w) / WATER_INTAKE), 6),
    }
