"""OutcomeTracker 行为测试（临时目录，不碰真实状态）。"""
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

from outcome_tracker import OutcomeTracker  # noqa: E402


class OutcomeTrackerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lysmor-outcome-")
        self.pending = os.path.join(self.tmp.name, "pending.json")
        self.log = os.path.join(self.tmp.name, "outcome.jsonl")
        self.events = os.path.join(self.tmp.name, "events.jsonl")
        self.tracker = OutcomeTracker(self.pending, self.log, self.events, enabled=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mark_then_user_reply_resolves_and_clears(self):
        self.tracker.mark_pending("continue_topic", 1000.0)
        self.assertTrue(os.path.exists(self.pending))
        self.tracker.on_user(1001.0)
        self.assertFalse(os.path.exists(self.pending))
        with open(self.log, encoding="utf-8") as f:
            row = json.loads(f.readline())
        self.assertEqual(row["action"], "resolved")
        self.assertEqual(row["result"]["status"], "replied")

    def test_expire_after_window_is_ignored(self):
        self.tracker.mark_pending("seek_connection", 1000.0)
        self.tracker.expire(1700.0)
        self.assertFalse(os.path.exists(self.pending))
        with open(self.log, encoding="utf-8") as f:
            row = json.loads(f.readline())
        self.assertEqual(row["action"], "expired")
        self.assertEqual(row["result"]["status"], "ignored")

    def test_disabled_does_not_write(self):
        tracker = OutcomeTracker(self.pending, self.log, self.events, enabled=False)
        tracker.mark_pending("x", 1000.0)
        self.assertFalse(os.path.exists(self.pending))

    def test_expire_before_window_keeps_pending(self):
        self.tracker.mark_pending("x", 1000.0)
        self.tracker.expire(1100.0)
        self.assertTrue(os.path.exists(self.pending))

    def test_reads_last_status_and_ignored_streak(self):
        rows = [
            {"action": "resolved", "result": {"status": "replied"}},
            {"action": "expired", "result": {"status": "ignored"}},
            {"action": "expired", "result": {"status": "ignored"}},
        ]
        with open(self.log, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        self.assertEqual(self.tracker.last_status(), "ignored")
        self.assertEqual(self.tracker.recent_ignored_count(), 2)

    def test_no_log_means_no_status(self):
        self.assertEqual(self.tracker.last_status(), "")
        self.assertEqual(self.tracker.recent_ignored_count(), 0)


if __name__ == "__main__":
    unittest.main()
