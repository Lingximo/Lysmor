# -*- coding: utf-8 -*-
"""Video 文本处理的纯函数切片。

从 server.py 抽出，不依赖 aiohttp/网络/状态文件。
"""
from __future__ import annotations

import re

SENTENCE_BREAK = "。！？!?\n；;…"

_STAGE_RE = re.compile(r"^\s*[（(【\[].{0,40}[）)】\]]\s*$")
_SPEECH_META = (
    "提示词", "系统提示", "设定里", "旁白", "动作描写", "括号", "回复要",
    "这句话", "语气", "口吻", "用户", "首先", "分析", "总结",
    "回他", "回她", "说一句", "接一句",
)


def clean_speech(text: str) -> str:
    """Remove stage directions and meta lines that should not be spoken."""
    if not text:
        return ""
    kept = []
    for line in str(text).replace("\r", "").split("\n"):
        raw = line.strip()
        if not raw:
            continue
        if _STAGE_RE.match(raw):
            continue
        if any(word in raw for word in _SPEECH_META):
            continue
        if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", raw):
            continue
        kept.append(raw)
    return "\n".join(kept).strip()


def take_sentence(buf: str, first: bool = False) -> tuple[str, str]:
    """Split the first speakable sentence from *buf*.

    Returns ``(sentence, remainder)``. At least 4 chars are required
    (6 when ``first`` allows a comma), or 48 chars are hard-cut.
    """
    marks = SENTENCE_BREAK + ("，" if first else "")
    need = 6 if first else 4
    for i, ch in enumerate(buf):
        if ch in marks and i >= need - 1:
            return buf[: i + 1], buf[i + 1:]
    if len(buf) >= 48:
        return buf[:48], buf[48:]
    return "", buf


def char_grams(text: str, n: int = 2) -> set[str]:
    """Return n-char windows for lexical memory scoring, skipping stop grams."""
    cleaned = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", text or "")
    stop = {"你", "家人", "今天", "现在", "什么", "怎么", "可以", "我们", "你们",
            "这个", "那个", "一下", "时候", "然后", "还是", "就是", "没有", "知道"}
    out = set()
    for i in range(len(cleaned) - n + 1):
        gram = cleaned[i:i + n]
        if gram in stop:
            continue
        out.add(gram)
    return out
