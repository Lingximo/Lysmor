# -*- coding: utf-8 -*-
"""Phase 4 非语言行为原型。

输入 life_state，输出非语言动作候选/选择。
不读写状态、不发消息、不调用 LLM、不接 UI。

用途：之后由 House/Live2D 消费；当前只做纯函数和模拟。
"""
from __future__ import annotations

import math
import random
from typing import Any

ACTIONS = (
    "look_phone",
    "pace",
    "curl_up",
    "look_out_window",
    "drink_water",
    "snack",
    "idle",
)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(value)))


def _gumbel(rng: random.Random) -> float:
    u = max(1e-9, min(1.0 - 1e-9, rng.random()))
    return -math.log(-math.log(u))


def _softmax(scores: dict[str, float], temperature: float) -> dict[str, float]:
    if not scores:
        return {}
    t = max(0.05, float(temperature))
    top = max(scores.values())
    exps = {k: math.exp((v - top) / t) for k, v in scores.items()}
    total = sum(exps.values()) or 1.0
    return {k: exps[k] / total for k in scores}


def candidate_weights(state: dict, *, last_action: str = "") -> dict[str, float]:
    if not isinstance(state, dict):
        raise TypeError("state must be dict")
    lonely = _clamp(_num(state.get("loneliness")))
    clingy = _clamp(_num(state.get("clinginess")))
    sad = _clamp(_num(state.get("sadness")))
    energy = _clamp(_num(state.get("energy"), 0.5))
    thirst = _clamp(_num(state.get("thirst")))
    hunger = _clamp(_num(state.get("hunger")))
    fatigue = _clamp(1.0 - energy)
    cortisol = _clamp(_num(state.get("cortisol")))
    irritability = _clamp(_num(state.get("irritability")))

    w = {
        "look_phone": 0.20 + 0.55 * lonely + 0.45 * clingy,
        "pace": 0.15 + 0.50 * irritability + 0.35 * cortisol + 0.20 * fatigue,
        "curl_up": 0.15 + 0.60 * sad + 0.35 * fatigue,
        "look_out_window": 0.15 + 0.45 * lonely + 0.20 * (1.0 - _clamp(_num(state.get("valence"), 0.0))) + 0.20 * sad,
        "drink_water": 0.10 + 0.80 * thirst,
        "snack": 0.10 + 0.80 * hunger,
        "idle": 0.45 + 0.25 * fatigue,
    }
    if last_action in w:
        w[last_action] = max(0.05, w[last_action] * 0.60)
    return w


def choose(state: dict, *, seed: int | None = None,
           last_action: str = "", temperature: float = 0.50) -> dict:
    base = candidate_weights(state, last_action=last_action)
    rng = random.Random(seed)
    scores = {k: base[k] + temperature * _gumbel(rng) for k in base}
    selected = max(scores, key=scores.get)
    probs = _softmax(base, temperature)
    return {
        "selected": selected,
        "weights": {k: round(v, 4) for k, v in base.items()},
        "probabilities": {k: round(v, 4) for k, v in probs.items()},
        "seed": seed,
        "temperature": float(temperature),
        "last_action": str(last_action or ""),
    }


def simulate(state: dict, *, draws: int = 1000, seed: int = 20261209,
             last_action: str = "") -> dict:
    n = max(1, int(draws))
    counts = {}
    for i in range(n):
        d = choose(state, seed=seed + i, last_action=last_action)
        counts[d["selected"]] = counts.get(d["selected"], 0) + 1
    return {
        "draws": n,
        "seed": seed,
        "counts": dict(sorted(counts.items())),
        "fractions": {k: round(v / n, 4) for k, v in sorted(counts.items())},
    }
