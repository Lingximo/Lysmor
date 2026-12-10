"""video 数据根解析测试。"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1] / "code" / "video"
if str(VIDEO) not in sys.path:
    sys.path.insert(0, str(VIDEO))

from paths import DEFAULT_DATA_DIR, data_dir, data_path  # noqa: E402


class VideoPathTests(unittest.TestCase):
    def test_env_override(self):
        with mock.patch.dict(os.environ, {"LYSMOR_DATA_DIR": r"C:\tmp\lysmor-data"}, clear=False):
            self.assertEqual(data_dir(), os.path.abspath(r"C:\tmp\lysmor-data"))
            self.assertEqual(data_path("state", "x.json"),
                             os.path.join(os.path.abspath(r"C:\tmp\lysmor-data"), "state", "x.json"))

    def test_default_is_repo_data(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(data_dir(), os.path.abspath(DEFAULT_DATA_DIR))
            self.assertTrue(DEFAULT_DATA_DIR.endswith("data"))
            self.assertNotIn("\u4f60\u7684\u6570\u636e\u76ee\u5f55", DEFAULT_DATA_DIR)


if __name__ == "__main__":
    unittest.main()
