"""记忆召回排序回归测试。

FTS5 的 rank 是负 BM25：越相关越负。召回分数必须随相关性升高，
不能把 abs(rank) 直接当正分数。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

from memory_recall import SqliteMemoryProvider  # noqa: E402


class RecallOrderingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        con = sqlite3.connect(self.tmp.name)
        con.execute("CREATE VIRTUAL TABLE livingmemory_memories_fts USING fts5(content, doc_id UNINDEXED)")
        con.execute("CREATE VIRTUAL TABLE livingmemory_graph_entries_fts USING fts5(content, entry_id UNINDEXED)")
        con.execute("CREATE VIRTUAL TABLE memory_atoms_fts USING fts5(content, atom_id UNINDEXED)")
        for table, id_col in (
            ("livingmemory_memories_fts", "doc_id"),
            ("livingmemory_graph_entries_fts", "entry_id"),
            ("memory_atoms_fts", "atom_id"),
        ):
            con.execute("INSERT INTO %s(content, %s) VALUES(?, ?)" % (table, id_col),
                        ("strawberry strawberry cake is sweet", "relevant"))
            con.execute("INSERT INTO %s(content, %s) VALUES(?, ?)" % (table, id_col),
                        ("strawberry weather rain today", "noise"))
        con.commit()
        con.close()
        self.provider = SqliteMemoryProvider(self.tmp.name)

    def tearDown(self):
        self.provider.close()
        os.unlink(self.tmp.name)

    def test_more_relevant_fts_hit_ranks_first(self):
        hits = self.provider.recall("strawberry", limit=2)
        self.assertEqual([h.memory_id for h in hits], ["relevant", "noise"])

    def test_scores_are_monotonic_with_fts_rank(self):
        hits = self.provider.recall("strawberry", limit=2)
        self.assertGreater(hits[0].score, hits[1].score)

    def test_hybrid_puts_relevant_memory_before_noise(self):
        hits = self.provider.recall("strawberry", limit=5, mode="hybrid")
        ids = [h.memory_id for h in hits]
        self.assertIn("memory:relevant", ids)
        self.assertIn("memory:noise", ids)
        self.assertLess(ids.index("memory:relevant"), ids.index("memory:noise"))


if __name__ == "__main__":
    unittest.main()
