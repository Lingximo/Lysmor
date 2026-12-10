"""initiative_bridge 动作放行规则测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

import initiative_bridge as bridge  # noqa: E402


def record(kind, *, awake=True, potential=True):
    return {
        "potential_action": potential,
        "drives": {"asleep": not awake},
        "chosen_intent": {"intent_kind": kind},
        "intents": [{"intent_kind": kind}],
    }


class AllowedActionsTests(unittest.TestCase):
    def test_chat_intent_allows_activity(self):
        self.assertIn("activity", bridge.allowed_actions(record("continue_topic")))

    def test_need_intent_does_not_allow_activity(self):
        actions = bridge.allowed_actions(record("seek_food"))
        self.assertIn("eat", actions)
        self.assertNotIn("activity", actions)

    def test_thirst_intent_does_not_allow_activity(self):
        actions = bridge.allowed_actions(record("seek_water"))
        self.assertIn("drink", actions)
        self.assertNotIn("activity", actions)

    def test_rest_intent_does_not_allow_activity(self):
        actions = bridge.allowed_actions(record("rest"))
        self.assertIn("rest", actions)
        self.assertNotIn("activity", actions)

    def test_asleep_or_no_potential_allows_nothing(self):
        self.assertEqual(bridge.allowed_actions(record("continue_topic", awake=False)), set())
        self.assertEqual(bridge.allowed_actions(record("continue_topic", potential=False)), set())


if __name__ == "__main__":
    unittest.main()
