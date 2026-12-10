# -*- coding: utf-8 -*-
"""Phase 6 feedback rules (pure).

Maps an outcome of an initiative action to bounded state deltas.
Does NOT apply them; callers decide later.
"""
from __future__ import annotations

OUTCOMES = {"replied", "ignored", "rejected", "busy", "self_play_success",
            "rested", "ate", "drank"}


def _clamp(v, lo=-1.0, hi=1.0):
    return max(lo, min(hi, float(v)))


def _scale(value, resilience):
    """Low resilience amplifies negative affect; high resilience dampens it."""
    r = _clamp(resilience, 0.0, 1.0)
    if value < 0:
        return value * (1.30 - 0.60 * r)
    return value * (0.70 + 0.60 * r)


def deltas(outcome, *, resilience=0.5, ignored_streak=0):
    """Return bounded deltas for a canonical subset of life_state fields.

    ignored_streak is the number of consecutive ignored initiatives;
    repeated ignoring first increases sadness then adapts (smaller deltas).
    """
    outcome = str(outcome or "")
    if outcome not in OUTCOMES:
        raise ValueError("unknown outcome: %r" % outcome)
    d = {}
    if outcome == "replied":
        d = {"loneliness": -0.12, "clinginess": -0.08, "oxytocin": 0.05,
             "valence": 0.04, "sadness": -0.03, "cortisol": -0.02}
    elif outcome == "ignored":
        factor = max(0.25, 1.0 - 0.18 * max(0, int(ignored_streak) - 1))
        d = {"loneliness": _scale(0.04 * factor, resilience),
             "sadness": _scale(0.04 * factor, resilience),
             "cortisol": _scale(0.02 * factor, resilience),
             "valence": _scale(-0.02 * factor, resilience)}
    elif outcome == "rejected":
        d = {"sadness": _scale(0.06, resilience),
             "loneliness": _scale(0.02, resilience),
             "valence": _scale(-0.03, resilience),
             "cortisol": _scale(0.01, resilience)}
    elif outcome == "busy":
        d = {"loneliness": 0.01, "sadness": 0.01}
    elif outcome == "self_play_success":
        d = {"dopamine": 0.05, "serotonin": 0.02, "valence": 0.03}
    elif outcome == "rested":
        d = {"energy": 0.10, "cortisol": -0.04}
    elif outcome == "ate":
        d = {"hunger": -0.25}
    elif outcome == "drank":
        d = {"thirst": -0.30}
    return {k: round(float(v), 4) for k, v in d.items()}


def apply_to_state(state, outcome, *, metabolism_owns_intake=False, **kw):
    """Pure helper that returns a new dict; the input is not mutated.

    When the metabolism budget is active it is the single writer for
    hunger/thirst; callers pass ``metabolism_owns_intake=True`` so this
    feedback layer does not overwrite the recomputed intake state.
    """
    if not isinstance(state, dict):
        raise ValueError("state must be dict")
    out = dict(state)
    for key, delta in deltas(outcome, **kw).items():
        if metabolism_owns_intake and key in ("hunger", "thirst"):
            continue
        cur = float(out.get(key) or 0.0)
        # valence 是 -1..1；其余 life_state 驱力/需要是 0..1
        if key == "valence":
            lo, hi = -1.0, 1.0
        else:
            lo, hi = 0.0, 1.0
        out[key] = round(_clamp(cur + delta, lo, hi), 4)
    return out
