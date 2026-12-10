"""proactive_state 纯状态/预算测试。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

import proactive_state as ps  # noqa: E402


class ProactiveStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lysmor-proactive-")
        self.state = os.path.join(self.tmp.name, "proactive.json")
        self.push = os.path.join(self.tmp.name, "push.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_load_roundtrip(self):
        ps.save_state(self.state, {"last_at": 123})
        self.assertEqual(ps.load_state(self.state)["last_at"], 123)

    def test_bad_json_raises(self):
        with open(self.state, "w", encoding="utf-8") as f:
            f.write("{bad")
        with self.assertRaises(Exception):
            ps.load_state(self.state)

    def test_daily_count_filters_other_days(self):
        now = time.mktime((2026, 12, 10, 12, 0, 0, 0, 0, -1))
        same = now - 60
        other = now - 2 * 86400
        with open(self.push, "w", encoding="utf-8") as f:
            f.write(json.dumps({"ts": same}) + "\n")
            f.write(json.dumps({"ts": same + 10}) + "\n")
            f.write(json.dumps({"ts": other}) + "\n")
        self.assertEqual(ps.daily_count(self.push, now), 2)

    def test_engine_decision_returns_record_and_policy(self):
        now = time.mktime((2026, 12, 10, 12, 0, 0, 0, 0, -1))
        state = os.path.join(self.tmp.name, "life_state.json")
        with open(state, "w", encoding="utf-8") as f:
            json.dump({"energy": 0.8, "last_update": now}, f)
        traits = os.path.join(self.tmp.name, "traits.json")
        with open(traits, "w", encoding="utf-8") as f:
            json.dump({"signed": {}}, f)
        relation = os.path.join(self.tmp.name, "relationship.json")
        with open(relation, "w", encoding="utf-8") as f:
            json.dump({}, f)
        with open(self.state, "w", encoding="utf-8") as f:
            json.dump({"last_at": 0}, f)
        import initiative_engine as ie
        from lifekernel import initiative_engine as lie
        with mock.patch.object(ie, "TRAITS", traits), \
             mock.patch.object(ie, "RELATION", relation), \
             mock.patch.object(lie, "TRAITS", traits), \
             mock.patch.object(lie, "RELATION", relation), \
             mock.patch.dict(os.environ, {"LYSMOR_INITIATIVE_STATE_PATH": state}, clear=False):
            rec, pol = ps.engine_decision(now, state_path=self.state, push_path=self.push)
        self.assertIsInstance(rec, dict)
        self.assertIsInstance(pol, dict)
        self.assertIn("allow", pol)


if __name__ == "__main__":
    unittest.main()
