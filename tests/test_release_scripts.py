"""发布脚本的编码/打包卫生回归测试。"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "desktop" / "release"


class ReleaseScriptTests(unittest.TestCase):
    def test_chinese_powershell_scripts_have_bom(self):
        for path in (ROOT / "desktop").rglob("*.ps1"):
            raw = path.read_bytes()
            if any(byte > 127 for byte in raw):
                self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), str(path))

    def test_package_excludes_runtime_data_and_cache(self):
        source = (ROOT / "desktop" / "package.ps1").read_text(encoding="utf-8")
        self.assertIn("webchat\\data", source)
        self.assertIn("__pycache__", source)
        self.assertIn("*.pyc", source)
        self.assertIn("*.db", source)


if __name__ == "__main__":
    unittest.main()
