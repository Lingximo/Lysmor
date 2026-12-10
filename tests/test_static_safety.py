"""静态文件路径边界的回归测试。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "code" / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from static_safety import StaticPathError, safe_file, safe_join  # noqa: E402


class StaticSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lysmor-static-test-")
        self.root = os.path.join(self.tmp.name, "static")
        os.makedirs(os.path.join(self.root, "sub"), exist_ok=True)
        self.good = os.path.join(self.root, "sub", "good.txt")
        with open(self.good, "w", encoding="utf-8") as f:
            f.write("ok")
        self.outside = os.path.join(self.tmp.name, "secret.txt")
        with open(self.outside, "w", encoding="utf-8") as f:
            f.write("secret")

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_file(self):
        self.assertEqual(safe_file(self.root, "sub/good.txt"), os.path.realpath(self.good))

    def test_dotdot_escape_is_rejected(self):
        with self.assertRaises(StaticPathError):
            safe_join(self.root, "../secret.txt")

    def test_encoded_like_dotdot_is_rejected(self):
        with self.assertRaises(StaticPathError):
            safe_join(self.root, r"sub\..\..\secret.txt")

    def test_absolute_path_is_rejected(self):
        with self.assertRaises(StaticPathError):
            safe_join(self.root, self.outside)

    def test_missing_file_raises_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            safe_file(self.root, "missing.txt")

    def test_prefix_sibling_is_not_treated_as_root(self):
        sibling = self.root + "_evil"
        os.makedirs(sibling, exist_ok=True)
        with open(os.path.join(sibling, "x.txt"), "w", encoding="utf-8") as f:
            f.write("evil")
        with self.assertRaises(StaticPathError):
            safe_join(self.root, "../static_evil/x.txt")


if __name__ == "__main__":
    unittest.main()
