# -*- coding: utf-8 -*-
"""kernel 事件队列：显式 append/read JSONL；不自动创建目录以外的副作用。"""
from __future__ import annotations

import json
import os


class EventQueueError(RuntimeError):
    pass


def append_event(path: str, event: dict, *, source: str = "unknown",
                 now: float | None = None) -> dict:
    if not isinstance(event, dict):
        raise EventQueueError("event 必须是 dict")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    rec = {"at": float(now if now is not None else 0.0),
           "source": str(source), "event": event}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_new(path: str, offset: int = 0) -> dict:
    if offset < 0:
        raise EventQueueError("offset 不能为负")
    if not os.path.exists(path):
        return {"records": [], "offset": 0}
    with open(path, "rb") as f:
        f.seek(int(offset))
        data = f.read()
        new_offset = f.tell()
    records = []
    for line in data.decode("utf-8").splitlines():
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if isinstance(obj, dict):
            records.append(obj)
    return {"records": records, "offset": new_offset}
