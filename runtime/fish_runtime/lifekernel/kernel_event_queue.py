# -*- coding: utf-8 -*-
"""kernel 事件队列：显式 append/read JSONL；不自动创建目录以外的副作用。"""
from __future__ import annotations

import logging

LOG = logging.getLogger(__name__)

import json
import os
import time


class EventQueueError(RuntimeError):
    pass


def append_event(path: str, event: dict, *, source: str = "unknown",
                 now: float | None = None) -> dict:
    if not isinstance(event, dict):
        raise EventQueueError("event 必须是 dict")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    rec = {"at": float(time.time() if now is None else now),
           "source": str(source), "event": event}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_new(path: str, offset: int = 0) -> dict:
    if offset < 0:
        raise EventQueueError("offset 不能为负")
    if not os.path.exists(path):
        return {"records": [], "offset": 0}
    size = os.path.getsize(path)
    # 文件被截断/替换后，旧 offset 可能大于 EOF；从头重读比永久卡死安全。
    if int(offset) > size:
        offset = 0
    with open(path, "rb") as f:
        f.seek(int(offset))
        data = f.read()
    # 只消费到最后一个完整换行；没有换行的半行留给下一次读取。
    last_newline = data.rfind(b"\n")
    if last_newline < 0:
        return {"records": [], "offset": int(offset)}
    complete = data[:last_newline + 1]
    records = []
    for line in complete.decode("utf-8", errors="replace").splitlines():
        try:
            obj = json.loads(line)
        except Exception as exc:
            LOG.debug("suppressed exception at %s:%d: %s", __name__, 51, exc)
            continue
        if isinstance(obj, dict):
            records.append(obj)
    return {"records": records, "offset": int(offset) + len(complete)}
