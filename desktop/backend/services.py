# -*- coding: utf-8 -*-
"""Read-only local service probes for the Lysmor desktop shell.

No service is started, stopped, or modified here. Every request is a local
HTTP GET with a short timeout; failures are returned as plain status text.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

TIMEOUT = 1.8

# 开发机（现役栈）和开源包默认端口并存；运行时自动选第一个可用的。
HUB_CANDIDATES = ("http://127.0.0.1:9440/", "http://127.0.0.1:8009/")
WEBCHAT_CANDIDATES = ("http://127.0.0.1:8788/", "http://127.0.0.1:8001/")
ASTRBOT_CANDIDATES = ("http://127.0.0.1:15769/", "http://127.0.0.1:8011/")

SERVICES = (
    {"id": "hub", "name": "Hub 总入口", "url": HUB_CANDIDATES[0]},
    {"id": "astrbot", "name": "AstrBot", "url": ASTRBOT_CANDIDATES[0]},
    {"id": "webchat", "name": "网页聊天", "url": WEBCHAT_CANDIDATES[0]},
    {"id": "video", "name": "视频 / 陪伴", "url": "http://127.0.0.1:8770/"},
    {"id": "ollama", "name": "Ollama", "url": "http://127.0.0.1:11434/"},
)


def _opener() -> urllib.request.OpenerDirector:
    # 本机服务不应走系统代理。
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _probe(url: str) -> dict:
    started = time.time()
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Lysmor-Desktop/0.1"})
        with _opener().open(req, timeout=TIMEOUT) as resp:
            code = int(getattr(resp, "status", 200) or 200)
            body = resp.read(256)
            _ = body
            return {
                "ok": 200 <= code < 500,
                "detail": "HTTP %d" % code,
                "latency_ms": int((time.time() - started) * 1000),
            }
    except urllib.error.HTTPError as exc:
        # 4xx/5xx 也说明端口有服务在响应，但状态异常。
        return {"ok": False, "detail": "HTTP %d" % int(exc.code),
                "latency_ms": int((time.time() - started) * 1000)}
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", None)
        text = str(reason) if reason else "无法连接"
        return {"ok": False, "detail": text[:100], "latency_ms": int((time.time() - started) * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": str(exc)[:100], "latency_ms": int((time.time() - started) * 1000)}


def _pick(candidates: tuple[str, ...], fallback: str) -> str:
    for url in candidates:
        if _probe(url)["ok"]:
            return url
    return fallback


def pick_hub_url() -> str:
    return _pick(HUB_CANDIDATES, HUB_CANDIDATES[0])


def has_hub() -> bool:
    return any(_probe(url)["ok"] for url in HUB_CANDIDATES)


def pick_webchat_url() -> str:
    return _pick(WEBCHAT_CANDIDATES, WEBCHAT_CANDIDATES[0])


def pick_astrbot_url() -> str:
    return _pick(ASTRBOT_CANDIDATES, ASTRBOT_CANDIDATES[0])


def check_services() -> dict:
    selected = {
        "hub": pick_hub_url(),
        "astrbot": pick_astrbot_url(),
        "webchat": pick_webchat_url(),
    }
    items = []
    for service in SERVICES:
        url = selected.get(service["id"], service["url"])
        result = _probe(url)
        items.append({
            "id": service["id"],
            "name": service["name"],
            "url": url,
            "ok": bool(result["ok"]),
            "detail": result["detail"],
            "latency_ms": result["latency_ms"],
        })
    up = sum(1 for item in items if item["ok"])
    return {"ok": True, "items": items, "up": up, "total": len(items)}


if __name__ == "__main__":
    print(json.dumps(check_services(), ensure_ascii=False, indent=2))
