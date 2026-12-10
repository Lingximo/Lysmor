# -*- coding: utf-8 -*-
"""Video 文本处理的纯函数切片。

从 server.py 抽出，不依赖 aiohttp/网络/状态文件。
"""
from __future__ import annotations

import difflib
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


def vision_intent(text: str) -> bool:
    """True only when the user explicitly asks her to look."""
    t = (text or "").strip()
    keys = ("看看", "看一下", "瞧瞧", "看下", "帮我看看", "帮我看一下",
            "你看看", "你看一下", "看看这个", "看看那个", "看眼")
    return any(k in t for k in keys)


def clean_caption(text: str, limit: int = 60) -> str:
    """Strip qwen3-vl thinking preamble and keep scene-bearing sentences."""
    text = (text or "").replace("<think>", " ").replace("</think>", " ")
    text = text.replace("\n", " ").strip()
    if not text:
        return ""
    meta_head = re.match(
        r"^\s*(用户|首先|让我|我(?:现在)?(?:需要|得|应该)|根据|这是一张|接下来|然后|最后|下面)"
        r"[^。！？，]{0,60}[，。！？]\s*",
        text,
    )
    if meta_head:
        rest = text[meta_head.end():].strip()
        if len(rest) >= 8:
            text = rest
    meta = ("用户", "要求", "我需要", "首先", "让我", "提示词", "不能编", "有谁",
            "在做什么", "应该", "可能", "需要", "观察", "判断", "描述这张",
            "根据", "所以", "这道", "图片中的人", "包括")
    scene = ("画面", "照片", "镜头", "穿", "头", "眼", "坐", "站", "手",
             "背景", "桌", "床", "笑", "表情", "颜色", "房间", "电脑",
             "墙", "窗", "门", "屏幕", "游戏", "界面", "截图", "椅子")
    pieces = [p.strip() for p in text.replace("！", "。").replace("？", "。").split("。")]
    scored = []
    for i, piece in enumerate(pieces):
        if not piece:
            continue
        score = 0
        if any(k in piece for k in scene):
            score += 2
        if any(k in piece for k in meta):
            score -= 3
        if len(piece) < 6:
            score -= 1
        scored.append((score, i, piece))
    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen = [p for s, _, p in scored if s > 0][:2]
    if not chosen:
        chosen = [p for _, _, p in scored[:1]]
    out = "。".join(chosen).strip("。 ")
    if not out:
        out = text
    if len(out) > limit:
        cut = max(out.rfind(ch, 0, limit) for ch in "。，、；,;")
        out = out[: cut + 1] if cut >= 12 else out[:limit]
    out = out.strip()
    if any(w in out for w in ("用户", "首先", "我需要", "提示词", "分析", "判断", "要求我")):
        return ""
    return out


def clean_vision_caption(text: str, limit: int = 220) -> str:
    """Remove model instructions/meta from a vision caption."""
    t = clean_caption(text or "", limit)
    if not t:
        return ""
    t = (t.replace("只列画面内容", "")
          .replace("一句中文", "")
          .replace("照片里有什么", "")
          .replace("图片内容", "")
          .replace("不要分析", "")
          .replace("不要复述", "")
          .replace("不要复述题目", "")
          .strip(" ，。；;：:"))
    if not t:
        return ""
    bad = ("只列", "一句中文", "复述", "不要分析", "提示词", "用户要求",
           "看图", "照片里", "图片内容", "画面内容")
    parts = [x.strip(" ，。；;：:") for x in t.replace("\\n", "。").split("。") if x.strip()]
    keep = [x for x in parts if not any(b in x for b in bad)]
    return "。".join(keep).strip("。")[:limit]


def looks_like_echo(text: str, last_reply: str) -> bool:
    """True when *text* duplicates or closely echoes the previous reply."""
    last = (last_reply or "").strip()
    t = (text or "").strip()
    if not last or len(t) < 2:
        return False
    if t in last or last in t:
        return True
    return difflib.SequenceMatcher(None, t, last).ratio() > 0.62
