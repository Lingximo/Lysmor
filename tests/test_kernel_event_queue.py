"""kernel 事件队列的持久化/offset 回归测试。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

import kernel_event_queue as q  # noqa: E402


class EventQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lysmor-events-")
        self.path = os.path.join(self.tmp.name, "events.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_defaults_to_real_timestamp(self):
        before = __import__("time").time()
        rec = q.append_event(self.path, {"kind": "x"})
        self.assertGreaterEqual(rec["at"], before)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline()), rec)

    def test_incomplete_line_is_not_consumed(self):
        with open(self.path, "wb") as f:
            f.write(b'{"at": 1, "source": "a", "event": {"kind": "x"}}')  # no newline
        first = q.read_new(self.path, 0)
        self.assertEqual(first["records"], [])
        self.assertEqual(first["offset"], 0)
        with open(self.path, "ab") as f:
            f.write(b"\n")
        second = q.read_new(self.path, first["offset"])
        self.assertEqual(len(second["records"]), 1)
        self.assertEqual(second["records"][0]["event"]["kind"], "x")

    def test_truncated_file_resets_offset(self):
        q.append_event(self.path, {"kind": "one"})
        q.append_event(self.path, {"kind": "two"})
        first = q.read_new(self.path, 0)
        self.assertEqual(len(first["records"]), 2)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"at": 3, "source": "b", "event": {"kind": "new"}}) + "\n")
        after = q.read_new(self.path, first["offset"])
        self.assertEqual(after["records"][0]["event"]["kind"], "new")
        self.assertLess(after["offset"], first["offset"])

    def test_bad_trailing_json_does_not_hide_next_good_line(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{bad}\n" + json.dumps({"at": 2, "event": {"kind": "ok"}}) + "\n")
        out = q.read_new(self.path, 0)
        self.assertEqual([r["event"]["kind"] for r in out["records"]], ["ok"])


if __name__ == "__main__":
    unittest.main()
