# -*- coding: utf-8 -*-
"""M4 记忆召回只读接口。

只负责把查询变成 memory_refs；不写记忆库，不改 mood state。
真实记忆库适配器后续接入，本模块先定义协议和静态测试实现。
"""
from __future__ import annotations

import logging

LOG = logging.getLogger(__name__)

import os
import sqlite3
from dataclasses import dataclass
from typing import Iterable, Protocol


class MemoryRecallError(RuntimeError):
    pass


def _fts_score(weight: float, rank: float) -> float:
    """Map FTS5 negative-BM25 rank to a 0..1 relevance score.

    SQLite FTS5 exposes ``rank`` as negative BM25: more relevant rows have
    a *more negative* rank.  ``abs(rank)`` would invert relevance.
    """
    relevance = max(0.0, -float(rank or 0.0))
    return max(0.0, min(1.0, float(weight) * relevance / (1.0 + relevance)))


@dataclass(frozen=True)
class MemoryRef:
    memory_id: str
    text: str
    score: float = 0.0
    source: str = "memory"

    def __post_init__(self):
        if not self.memory_id or not isinstance(self.memory_id, str):
            raise MemoryRecallError("memory_id 不能为空")
        if not (0.0 <= float(self.score) <= 1.0):
            raise MemoryRecallError("score 必须在 0..1")


class MemoryProvider(Protocol):
    def recall(self, query: str, *, limit: int = 5) -> list[MemoryRef]:
        ...


class StaticMemoryProvider:
    """测试/离线用：只读固定记忆。"""

    def __init__(self, memories: Iterable[MemoryRef]):
        self._memories = list(memories)

    def recall(self, query: str, *, limit: int = 5) -> list[MemoryRef]:
        q = str(query or "").strip()
        if not q:
            raise MemoryRecallError("query 不能为空")
        hits = [m for m in self._memories if q in m.text]
        hits.sort(key=lambda m: -float(m.score))
        return hits[:max(0, int(limit))]


def recall_refs(provider: MemoryProvider, query: str, *,
                limit: int = 5) -> tuple[list[str], list[MemoryRef]]:
    if not isinstance(query, str) or not query.strip():
        raise MemoryRecallError("query 不能为空")
    if not isinstance(limit, int) or limit < 1:
        raise MemoryRecallError("limit 必须 >= 1")
    refs = provider.recall(query, limit=limit)
    if not isinstance(refs, list):
        raise MemoryRecallError("provider 必须返回 list")
    ids = []
    for ref in refs:
        if not isinstance(ref, MemoryRef):
            raise MemoryRecallError("provider 返回了非 MemoryRef")
        ids.append(ref.memory_id)
    if len(set(ids)) != len(ids):
        raise MemoryRecallError("memory_refs 不能重复")
    return ids, refs


class HybridMemoryProvider:
    """只读多路召回：memories + graph entries + atoms，FTS + CJK 子串补召回。"""

    def __init__(self, path: str):
        self._db = SqliteMemoryProvider(path)

    def recall(self, query: str, *, limit: int = 5) -> list[MemoryRef]:
        return self._db.recall(query, limit=limit, mode="hybrid")

    def close(self):
        self._db.close()


class SqliteMemoryProvider:
    """只读 memory DB 搜索；绝不写库。

    依赖 livingmemory.db 的 livingmemory_memories_fts(content, doc_id)。
    查询失败显式抛错，不回退到假记忆。
    """

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        if not os.path.exists(self.path):
            raise MemoryRecallError("memory DB 不存在: %s" % self.path)
        uri = "file:%s?mode=ro" % self.path.replace("\\", "/")
        self._conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        self._conn.row_factory = sqlite3.Row

    def close(self):
        try:
            self._conn.close()
        except Exception as exc:
            LOG.debug("suppressed exception at %s:%d: %s", __name__, 117, exc)

    def recall(self, query: str, *, limit: int = 5,
               mode: str = "fts") -> list[MemoryRef]:
        q = str(query or "").strip()
        if not q:
            raise MemoryRecallError("query 不能为空")
        if not isinstance(limit, int) or limit < 1:
            raise MemoryRecallError("limit 必须 >= 1")
        if mode not in ("fts", "substring", "hybrid"):
            raise MemoryRecallError("不支持 recall mode: %r" % mode)
        if mode == "hybrid":
            # 只读多路词法召回：memories / graph entries / atoms。
            # 不是“语义模型”，但比单路 FTS 覆盖更多结构化记忆。
            specs = (
                ("livingmemory_memories_fts", "doc_id", "memory", 1.0),
                ("livingmemory_graph_entries_fts", "entry_id", "graph", 0.9),
                ("memory_atoms_fts", "atom_id", "atom", 0.8),
            )
            hits = {}
            phrase = '"' + q.replace('"', '""') + '"'
            for table, id_col, source, weight in specs:
                try:
                    rows = self._conn.execute(
                        "SELECT %s AS rid, content, rank FROM %s "
                        "WHERE %s MATCH ? ORDER BY rank LIMIT ?" % (
                            id_col, table, table),
                        (phrase, int(limit) * 2)).fetchall()
                except sqlite3.Error as exc:
                    # 表不存在时显式记录到异常；live 库正常都有这三张表
                    raise MemoryRecallError(
                        "hybrid 查询 %s 失败: %s" % (table, exc)) from exc
                for r in rows:
                    rank = float(r["rank"] or 0.0)
                    score = _fts_score(weight, rank)
                    mid = "%s:%s" % (source, r["rid"])
                    if mid not in hits or score > hits[mid].score:
                        hits[mid] = MemoryRef(mid, str(r["content"]), score, source)
                if not rows:
                    # 中文 FTS 分词可能切碎整词；hybrid 明确增加 CJK 子串补召回。
                    try:
                        rows = self._conn.execute(
                            "SELECT %s AS rid, content FROM %s "
                            "WHERE content LIKE ? LIMIT ?" % (id_col, table),
                            ("%" + q + "%", int(limit))).fetchall()
                    except sqlite3.Error as exc:
                        raise MemoryRecallError(
                            "hybrid 子串查询 %s 失败: %s" % (table, exc)) from exc
                    for r in rows:
                        mid = "%s:%s" % (source, r["rid"])
                        score = round(0.4 * weight, 6)
                        if mid not in hits or score > hits[mid].score:
                            hits[mid] = MemoryRef(mid, str(r["content"]), score, source)
            out = sorted(hits.values(), key=lambda x: -x.score)
            return out[:int(limit)]
        if mode == "substring":
            # 显式模式，不是静默回退；只读 LIKE，可能较慢。
            try:
                rows = self._conn.execute(
                    "SELECT doc_id, content FROM livingmemory_memories_fts "
                    "WHERE content LIKE ? LIMIT ?",
                    ("%" + q + "%", int(limit))).fetchall()
            except sqlite3.Error as exc:
                raise MemoryRecallError("memory substring 查询失败: %s" % exc) from exc
            return [MemoryRef(str(r["doc_id"]), str(r["content"]), 0.5) for r in rows]
        # 用短语查询，避免用户文本里的 FTS 操作符改变语义
        phrase = '"' + q.replace('"', '""') + '"'
        try:
            rows = self._conn.execute(
                "SELECT doc_id, content, rank FROM livingmemory_memories_fts "
                "WHERE livingmemory_memories_fts MATCH ? ORDER BY rank LIMIT ?",
                (phrase, int(limit))).fetchall()
        except sqlite3.Error as exc:
            raise MemoryRecallError("memory 查询失败: %s" % exc) from exc
        out = []
        for r in rows:
            rank = float(r["rank"] or 0.0)
            score = _fts_score(1.0, rank)
            out.append(MemoryRef(str(r["doc_id"]), str(r["content"]), score))
        return out
