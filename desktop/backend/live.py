# -*- coding: utf-8 -*-
"""Read-only adapters for the existing local Lysmor services.

The desktop shell must not write to her state, memory, persona or services.
These helpers only GET fixed localhost endpoints and return small, displayable
views for the new UI.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from . import services

HUB = "http://127.0.0.1:9440"
VIDEO = "http://127.0.0.1:8770"
VIDEO_CANDIDATES = ("http://127.0.0.1:8770", "http://127.0.0.1:8003")
TIMEOUT = 4.0


def _hub() -> str:
    return services.pick_hub_url().rstrip("/")


def _video() -> str:
    for url in VIDEO_CANDIDATES:
        try:
            _get_json(url + "/api/companion/state")
            return url.rstrip("/")
        except Exception:  # noqa: BLE001
            continue
    return VIDEO

LIFE_LABELS = (
    ("hunger", "饥饿"),
    ("energy", "精力"),
    ("dopamine", "多巴胺"),
    ("oxytocin", "催产素"),
    ("serotonin", "血清素"),
    ("cortisol", "皮质醇"),
    ("noradrenaline", "去甲肾上腺素"),
    ("curiosity", "好奇"),
)


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Lysmor-Desktop/0.1"})
    with _opener().open(req, timeout=TIMEOUT) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    if not isinstance(data, dict):
        raise ValueError("unexpected JSON")
    return data


def life() -> dict:
    raw = _get_json(_hub() + "/api/life")
    values = []
    for key, label in LIFE_LABELS:
        val = raw.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            values.append({
                "id": key,
                "label": label,
                "value": round(float(val), 2),
                "max": 1.0,
            })
    texts = {
        "hunger": str(raw.get("hunger_text") or ""),
        "effect": str(raw.get("hunger_effect") or ""),
    }
    return {"ok": True, "values": values, "texts": texts, "source": "read-only"}


def status() -> dict:
    raw = _get_json(_hub() + "/api/status")
    services = []
    for item in raw.get("services") or []:
        if isinstance(item, dict):
            services.append({
                "name": str(item.get("name") or ""),
                "port": item.get("port"),
                "ok": bool(item.get("ok")),
            })
    her = raw.get("her") if isinstance(raw.get("her"), dict) else {}
    memory = raw.get("memory") if isinstance(raw.get("memory"), dict) else {}
    safe_her = {}
    for key in ("emotion_level", "energy", "hunger", "thirst", "asleep", "sleep_kind",
                "valence", "happiness", "sadness"):
        if key in her:
            val = her.get(key)
            if isinstance(val, (int, float, str, bool)) or val is None:
                safe_her[key] = val
    return {
        "ok": True,
        "services": services,
        "her": safe_her,
        "memory_documents": memory.get("documents"),
        "art": raw.get("art"),
        "now": raw.get("now"),
        "source": "read-only",
    }


def gallery(limit: int = 24) -> dict:
    raw = _get_json(_hub() + "/api/art")
    items = []
    for item in (raw.get("items") or [])[:limit]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("doodle") or "")
        if not name:
            continue
        items.append({
            "time": str(item.get("time") or ""),
            "kind": str(item.get("kind") or "art"),
            "name": name,
            "url": _hub() + "/artimg?name=" + urllib.parse.quote(name),
        })
    return {"ok": True, "items": items, "total": len(raw.get("items") or []), "source": "read-only"}


def video_state() -> dict:
    raw = _get_json(_video() + "/api/companion/state")
    return {
        "ok": True,
        "on": bool(raw.get("on")),
        "play": bool(raw.get("play")),
        "input": str(raw.get("input") or ""),
        "activity": str(raw.get("activity") or ""),
        "video_clients": int(raw.get("video_clients") or 0),
        "source": "read-only",
    }


if __name__ == "__main__":
    print(json.dumps({"life": life(), "status": status(), "gallery": gallery(2),
                      "video": video_state()}, ensure_ascii=False, indent=2)[:4000])
