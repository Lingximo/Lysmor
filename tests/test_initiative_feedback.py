"""initiative_feedback 的摄入所有权测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

from initiative_feedback import apply_to_state  # noqa: E402


class IntakeOwnershipTests(unittest.TestCase):
    def test_default_ate_reduces_hunger(self):
        out = apply_to_state({"hunger": 0.8}, "ate")
        self.assertLess(out["hunger"], 0.8)

    def test_metabolism_owner_keeps_hunger(self):
        out = apply_to_state({"hunger": 0.8}, "ate", metabolism_owns_intake=True)
        self.assertEqual(out["hunger"], 0.8)

    def test_metabolism_owner_keeps_thirst(self):
        out = apply_to_state({"thirst": 0.8}, "drank", metabolism_owns_intake=True)
        self.assertEqual(out["thirst"], 0.8)

    def test_non_intake_deltas_still_apply(self):
        out = apply_to_state({"loneliness": 0.5}, "replied", metabolism_owns_intake=True)
        self.assertLess(out["loneliness"], 0.5)


if __name__ == "__main__":
    unittest.main()
