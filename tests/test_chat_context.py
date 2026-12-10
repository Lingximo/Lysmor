"""chat_context 深模块的行为测试。"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

import chat_context  # noqa: E402


class ChatContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lysmor-chatctx-")

    def tearDown(self):
        self.tmp.cleanup()

    def test_history_reads_existing_store(self):
        path = os.path.join(self.tmp.name, "chat.db")
        con = sqlite3.connect(path)
        con.execute("create table messages(id integer primary key, role text, content text, ts real)")
        con.execute("insert into messages(role,content,ts) values('user','hi',1)")
        con.execute("insert into messages(role,content,ts) values('assistant','hello',2)")
        con.commit()
        con.close()
        rows = chat_context.load_history(path)
        self.assertEqual([r["content"] for r in rows], ["hi", "hello"])

    def test_missing_store_raises(self):
        with self.assertRaises(FileNotFoundError):
            chat_context.load_history(os.path.join(self.tmp.name, "missing.db"))

    def test_identity_anchor_prefers_anchor_file(self):
        root = self.tmp.name
        persona = os.path.join(root, "state", "persona")
        os.makedirs(persona)
        with open(os.path.join(persona, "identity_anchor.txt"), "w", encoding="utf-8") as f:
            f.write("anchor")
        with open(os.path.join(persona, "identity.txt"), "w", encoding="utf-8") as f:
            f.write("fallback")
        self.assertEqual(chat_context.load_identity_anchor(root), "anchor")

    def test_kernel_notice_appends_jsonl(self):
        queue = os.path.join(self.tmp.name, "events.jsonl")
        rec = chat_context.append_kernel_notice(queue, "hi", now=123.0)
        self.assertEqual(rec["source"], "webchat")
        with open(queue, encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline())["event"]["text"], "hi")


if __name__ == "__main__":
    unittest.main()
