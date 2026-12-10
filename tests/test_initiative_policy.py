"""主动聊天策略的状态新鲜度回归测试。"""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

from initiative_chat_policy import decide  # noqa: E402


class ChatPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = time.mktime((2026, 12, 10, 12, 0, 0, 0, 0, -1))
        self.record = {
            "drives": {"asleep": False},
            "potential_action": True,
            "chosen_intent": {"intent_kind": "continue_topic"},
        }

    def test_fresh_state_can_allow(self):
        result = decide(self.record, now=self.now)
        self.assertTrue(result["allow"], result)

    def test_stale_state_is_blocked(self):
        self.record["state_age_sec"] = 301.0
        result = decide(self.record, now=self.now)
        self.assertFalse(result["allow"])
        self.assertEqual(result["reason"], "state_stale")

    def test_fresh_state_age_near_boundary_allows(self):
        self.record["state_age_sec"] = 300.0
        result = decide(self.record, now=self.now)
        self.assertTrue(result["allow"], result)


if __name__ == "__main__":
    unittest.main()
