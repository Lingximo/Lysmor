"""门禁路径策略回归测试。

防止把本机私有绝对路径重新写回运行期入口。
这不是行为测试，而是污点回归门禁：路径泄露属于安全边界。
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RUNTIME_FILES = (
    "code/tools/gate.py",
    "code/video/server.py",
    "code/video/panel_stream.py",
    "code/lab/hands/hands_server.py",
    "code/lifeviz/server.py",
    "code/houseviz/server.py",
    "code/webchat/standalone_server.py",
)

FORBIDDEN = (
    r"D:\你的数据目录\gate_token.txt",
    "C:" + r"\Users\Administrator",
    "D:" + r"\DafeiyuMemory",
)


class GatePathPolicyTests(unittest.TestCase):
    def test_runtime_files_do_not_embed_private_token_path(self):
        hits = []
        for rel in RUNTIME_FILES:
            path = ROOT / rel
            self.assertTrue(path.is_file(), rel)
            text = path.read_text(encoding="utf-8-sig")
            for needle in FORBIDDEN:
                if needle in text:
                    hits.append((rel, needle))
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
