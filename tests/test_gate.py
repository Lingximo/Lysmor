"""门禁 token 路径回归测试（第一批安全测试）。

约束：
- 不写生产数据目录；
- 用临时目录覆盖 LYSMOR_GATE_TOKEN_FILE；
- 只通过 gate 模块的公共函数观察行为。
"""
from __future__ import annotations

import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

GATE_SOURCE = Path(__file__).resolve().parents[1] / "code" / "tools" / "gate.py"


class _Handler:
    def __init__(self, address="10.0.0.2", path="/", headers=None):
        self.client_address = (address, 12345)
        self.path = path
        self.headers = headers or {}


class _ResponseHandler(_Handler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.status = None
        self.out_headers = []
        self.wfile = io.BytesIO()

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, key, value):
        self.out_headers.append((key, value))

    def end_headers(self):
        pass


class GatePathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="lysmor-gate-test-")
        cls.token_file = os.path.join(cls.tmp.name, "gate_token.txt")
        cls.env = {
            "LYSMOR_GATE_TOKEN_FILE": cls.token_file,
            "LYSMOR_DATA_DIR": os.path.join(cls.tmp.name, "data"),
        }
        with mock.patch.dict(os.environ, cls.env, clear=False):
            spec = importlib.util.spec_from_file_location("gate_under_test", GATE_SOURCE)
            module = importlib.util.module_from_spec(spec)
            assert spec.loader is not None
            spec.loader.exec_module(module)
        cls.gate = module

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_explicit_token_file_wins(self):
        with mock.patch.dict(os.environ, {"LYSMOR_GATE_TOKEN_FILE": self.token_file,
                                          "LYSMOR_DATA_DIR": "ignored"}, clear=False):
            self.assertEqual(os.path.normcase(self.gate.get_token_path()),
                             os.path.normcase(self.token_file))

    def test_data_dir_fallback(self):
        data_dir = os.path.join(self.tmp.name, "other-data")
        with mock.patch.dict(os.environ, {}, clear=True):
            os.environ["LYSMOR_DATA_DIR"] = data_dir
            self.assertEqual(os.path.normcase(self.gate.get_token_path()),
                             os.path.normcase(os.path.join(data_dir, "gate_token.txt")))

    def test_default_is_not_private_absolute_path(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            path = self.gate.get_token_path()
        self.assertTrue(path.endswith(os.path.join("data", "gate_token.txt")))
        self.assertNotIn("\u4f60\u7684\u6570\u636e\u76ee\u5f55", path)

    def test_get_token_creates_and_reuses_file(self):
        with mock.patch.dict(os.environ, self.env, clear=False):
            token = self.gate.get_token()
            self.assertTrue(token)
            self.assertEqual(token, self.gate.get_token())
        with open(self.token_file, encoding="utf-8-sig") as f:
            self.assertEqual(f.read().strip(), token)

    def test_local_address_bypasses_gate(self):
        allowed, need_cookie = self.gate.check(_Handler(address="127.0.0.1"))
        self.assertTrue(allowed)
        self.assertFalse(need_cookie)

    def test_remote_without_token_is_denied(self):
        allowed, need_cookie = self.gate.check(_Handler(address="10.0.0.2", path="/"))
        self.assertFalse(allowed)
        self.assertFalse(need_cookie)

    def test_deny_html_does_not_expose_private_path(self):
        self.assertNotIn("\u4f60\u7684\u6570\u636e\u76ee\u5f55", self.gate.DENY_HTML)
        self.assertNotIn("D:\\", self.gate.DENY_HTML)

    def test_source_has_no_private_fixed_token_path(self):
        source = GATE_SOURCE.read_text(encoding="utf-8")
        self.assertNotIn(r"data\gate_token.txt", source)

    def test_remote_query_token_requires_cookie(self):
        h = _ResponseHandler(path="/?t=" + self.gate.TOKEN)
        allowed, need_cookie = self.gate.check(h)
        self.assertTrue(allowed)
        self.assertTrue(need_cookie)

    def test_remote_cookie_is_allowed(self):
        h = _ResponseHandler(headers={"Cookie": "companion_gate=" + self.gate.TOKEN})
        allowed, need_cookie = self.gate.check(h)
        self.assertTrue(allowed)
        self.assertFalse(need_cookie)

    def test_guard_redirects_query_token_page(self):
        h = _ResponseHandler(path="/?t=" + self.gate.TOKEN)
        self.assertTrue(self.gate.guard(h))
        self.assertEqual(h.status, 302)
        self.assertTrue(any(k.lower() == "set-cookie" for k, _ in h.out_headers))
        self.assertTrue(any(k.lower() == "location" for k, _ in h.out_headers))

    def test_guard_does_not_redirect_api_token(self):
        h = _ResponseHandler(path="/api/state?t=" + self.gate.TOKEN)
        self.assertFalse(self.gate.guard(h))
        self.assertIsNone(h.status)

    def test_guard_denies_remote_without_token(self):
        h = _ResponseHandler(path="/")
        self.assertTrue(self.gate.guard(h))
        self.assertEqual(h.status, 403)
        self.assertIn("需要访问口令", h.wfile.getvalue().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
