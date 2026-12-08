# -*- coding: utf-8 -*-
"""Local chat bridge to the existing webchat service.

This module only forwards text that the user explicitly submits. It does not
send anything automatically and does not read memory/persona files directly.
"""
from __future__ import annotations

import json
import os

import aiohttp

from . import services


def _webchat_url() -> str:
    override = os.environ.get("LYSMOR_WEBCHAT_URL")
    if override:
        return override
    return services.pick_webchat_url().rstrip("/") + "/api/send"


async def stream_chat(text: str, image_b64: str = ""):
    """Yield the local webchat SSE lines (already JSON lines) as bytes."""
    timeout = aiohttp.ClientTimeout(total=180, sock_read=180)
    payload = {"text": text}
    if image_b64:
        payload["image_b64"] = image_b64
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(_webchat_url(), json=payload) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    yield (json.dumps({
                        "error": "聊天后端返回 HTTP %d：%s" % (resp.status, body[:160])
                    }, ensure_ascii=False) + "\n").encode("utf-8")
                    return
                while True:
                    line = await resp.content.readline()
                    if not line:
                        break
                    yield line
    except aiohttp.ClientError as exc:
        yield (json.dumps({"error": "无法连接本机聊天服务：%s" % str(exc)[:120]},
                          ensure_ascii=False) + "\n").encode("utf-8")
    except Exception as exc:  # noqa: BLE001
        yield (json.dumps({"error": "聊天服务异常：%s" % str(exc)[:120]},
                          ensure_ascii=False) + "\n").encode("utf-8")
