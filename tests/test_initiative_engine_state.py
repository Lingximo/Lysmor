"""主动性引擎：损坏状态必须失败关闭，不能伪装成 energy=0。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

import initiative_engine as ie  # noqa: E402


class StateAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lysmor-state-")
        self.path = os.path.join(self.tmp.name, "life_state.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_corrupt_state_is_marked_unavailable(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken")
        inp = ie.build_input(state_path=self.path, messages=[], traits={}, relationship={})
        self.assertFalse(inp["state_ok"])
        rec = ie.evaluate(inp, now=1_800_000_000.0)
        self.assertFalse(rec["ok"])
        self.assertTrue(rec["state_unavailable"])
        self.assertFalse(rec["potential_action"])
        self.assertEqual(rec["intents"], [])

    def test_valid_state_is_available(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write('{"energy": 0.8, "last_update": 1800000000}')
        inp = ie.build_input(state_path=self.path, messages=[], traits={}, relationship={})
        self.assertTrue(inp["state_ok"])
        rec = ie.evaluate(inp, now=1_800_000_001.0)
        self.assertTrue(rec["ok"])


if __name__ == "__main__":
    unittest.main()
