"""desktop/backend config.py + checker.py 单元测试。

覆盖：
- 无 Key 时检查项不 ready；
- Key 加密保存/读取往返，配置文件与 .bak 不出现明文 Key；
- test_deepseek 成功 / 失败（mock urllib）/ 超时类错误 / 错误信息不回显 Key；
- 可选项全部缺失不影响 ready；
- 配置损坏、安全存储缺失、检查项抛异常时都转为可读 detail，不抛到 UI。

运行（本机系统 python 是 Windows Store 占位符，请用带依赖的 Python）::

    python -m unittest discover -s desktop/tests -v
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import checker  # noqa: E402
import config  # noqa: E402

TEST_KEY = "sk-test-PLAINTEXT-0123456789abcdef"

OPTIONAL_CHECKS = (
    "_check_watt_toolkit",
    "_check_astrbot",
    "_check_python",
    "_check_ollama",
    "_check_ffmpeg",
    "_check_webview2",
)

OPTIONAL_IDS = ("watt", "astrbot", "python", "ollama", "ffmpeg", "webview2")


def _make_fake_secure_store() -> types.ModuleType:
    """按 auth-dev 约定实现的测试替身（不用于生产）。

    protect_text(text)->bytes / unprotect_text(data)->str。
    """
    module = types.ModuleType("secure_store")
    prefix = b"FAKE_DPAPI:"

    def protect_text(text: str) -> bytes:
        if not isinstance(text, str):
            raise TypeError("text must be str")
        return prefix + base64.b64encode(text.encode("utf-8"))

    def unprotect_text(data: bytes) -> str:
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("data must be bytes")
        data = bytes(data)
        if not data.startswith(prefix):
            raise ValueError("bad secure blob")
        return base64.b64decode(data[len(prefix):]).decode("utf-8")

    module.protect_text = protect_text
    module.unprotect_text = unprotect_text
    return module


class _FakeHTTPResponse:
    """urlopen 返回值的最小替身（支持 with / read / status）。"""

    def __init__(self, body: bytes = b"{}", status: int = 200):
        self._body = body
        self.status = status
        self.headers: dict[str, str] = {}

    def read(self, amount: int | None = None) -> bytes:
        return self._body if amount is None else self._body[:amount]

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False


class _TempDataDirTest(unittest.TestCase):
    """每个用例独立临时配置目录 + mock 版 secure_store。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="lysmor-test-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)

        env_patch = mock.patch.dict(
            os.environ, {"LYSMOR_DATA_DIR": str(self.data_dir)}
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

        self._fake_store = _make_fake_secure_store()
        self._previous_store = sys.modules.get("secure_store")
        sys.modules["secure_store"] = self._fake_store
        config._reset_secure_store_cache()
        self.addCleanup(self._restore_store)

        checker.set_account_ok(False)
        checker.set_consent_ok(False)

    def _restore_store(self) -> None:
        config._reset_secure_store_cache()
        if self._previous_store is None:
            sys.modules.pop("secure_store", None)
        else:
            sys.modules["secure_store"] = self._previous_store


class ConfigTests(_TempDataDirTest):
    def test_defaults_and_env_override(self) -> None:
        cfg = config.load_config()
        self.assertEqual(cfg["api_base"], "https://api.deepseek.com")
        self.assertEqual(cfg["deepseek_key_enc"], "")
        self.assertEqual(config.data_dir(), self.data_dir)
        self.assertEqual(config.config_path(), self.data_dir / "config.json")
        self.assertFalse(config.has_deepseek_key())
        self.assertEqual(config.get_deepseek_key(), "")

    def test_key_roundtrip_and_no_plaintext_on_disk(self) -> None:
        config.set_deepseek_key(TEST_KEY)

        self.assertTrue(config.has_deepseek_key())
        self.assertEqual(config.get_deepseek_key(), TEST_KEY)

        path = self.data_dir / "config.json"
        raw = path.read_bytes()
        self.assertNotIn(TEST_KEY.encode("utf-8"), raw)

        data = json.loads(raw.decode("utf-8"))
        self.assertIn("deepseek_key_enc", data)
        self.assertNotEqual(data["deepseek_key_enc"], TEST_KEY)
        decoded = base64.b64decode(data["deepseek_key_enc"].encode("ascii"))
        self.assertTrue(decoded.startswith(b"FAKE_DPAPI:"))

        # 第二次写入产生 .bak，也不能出现明文 Key；且不残留临时文件。
        config.save_config({"api_base": "https://example.invalid"})
        bak = self.data_dir / "config.json.bak"
        self.assertTrue(bak.exists())
        self.assertNotIn(TEST_KEY.encode("utf-8"), bak.read_bytes())
        self.assertEqual(list(self.data_dir.glob("*.tmp-*")), [])

    def test_set_key_strips_whitespace_and_rejects_empty(self) -> None:
        config.set_deepseek_key("  " + TEST_KEY + "\n")
        self.assertEqual(config.get_deepseek_key(), TEST_KEY)
        for bad in ("", "   ", None, 123):
            with self.assertRaises(config.ConfigError):
                config.set_deepseek_key(bad)  # type: ignore[arg-type]

    def test_save_config_merges_and_normalizes_api_base(self) -> None:
        saved = config.save_config(
            {"api_base": "api.example.com/v1/", "custom_field": 1}
        )
        self.assertEqual(saved["api_base"], "https://api.example.com/v1")
        loaded = config.load_config()
        self.assertEqual(loaded["api_base"], "https://api.example.com/v1")
        self.assertEqual(loaded["custom_field"], 1)

        config.set_deepseek_key(TEST_KEY)
        loaded = config.load_config()
        self.assertEqual(loaded["api_base"], "https://api.example.com/v1")
        self.assertEqual(config.get_deepseek_key(), TEST_KEY)

    def test_corrupt_config_falls_back_without_crash(self) -> None:
        path = config.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ this is not json", encoding="utf-8")

        cfg = config.load_config()
        self.assertEqual(cfg["api_base"], "https://api.deepseek.com")
        self.assertEqual(cfg["deepseek_key_enc"], "")
        self.assertFalse(config.has_deepseek_key())
        self.assertEqual(config.get_deepseek_key(), "")

    def test_bad_encrypted_payload_reports_readable_error(self) -> None:
        config.save_config({"deepseek_key_enc": "not-base64!!"})
        with self.assertRaises(config.ConfigError) as ctx:
            config.get_deepseek_key()
        message = str(ctx.exception)
        self.assertIn("损坏", message)
        self.assertNotIn("not-base64", message)

    def test_encrypt_failure_does_not_leak_key(self) -> None:
        with mock.patch.object(
            self._fake_store, "protect_text", side_effect=RuntimeError("DPAPI 失败")
        ):
            with self.assertRaises(config.ConfigError) as ctx:
                config.set_deepseek_key(TEST_KEY)
        message = str(ctx.exception)
        self.assertNotIn(TEST_KEY, message)
        self.assertIn("DPAPI", message)
        self.assertFalse(config.has_deepseek_key())

    def test_missing_secure_store_reports_clear_error(self) -> None:
        config._reset_secure_store_cache()
        with mock.patch.object(
            config,
            "_import_secure_store",
            side_effect=ImportError("未找到 desktop/backend/secure_store.py"),
        ):
            config._reset_secure_store_cache()
            with self.assertRaises(config.ConfigError) as ctx:
                config.set_deepseek_key(TEST_KEY)
        message = str(ctx.exception)
        self.assertIn("secure_store", message)
        self.assertIn("安全存储", message)
        self.assertNotIn(TEST_KEY, message)

    def test_bytes_only_secure_store_fallback(self) -> None:
        """兼容 secure_store 的底层 bytes 接口 protect/unprotect。"""
        module = types.ModuleType("secure_store")
        prefix = b"FAKE_BYTES:"

        def protect(data: bytes) -> bytes:
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError("data must be bytes")
            return prefix + base64.b64encode(bytes(data))

        def unprotect(data: bytes) -> bytes:
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError("data must be bytes")
            data = bytes(data)
            if not data.startswith(prefix):
                raise ValueError("bad secure blob")
            return base64.b64decode(data[len(prefix):])

        module.protect = protect
        module.unprotect = unprotect
        sys.modules["secure_store"] = module
        config._reset_secure_store_cache()

        config.set_deepseek_key(TEST_KEY)
        self.assertEqual(config.get_deepseek_key(), TEST_KEY)
        raw = (self.data_dir / "config.json").read_bytes()
        self.assertNotIn(TEST_KEY.encode("utf-8"), raw)


class DeepSeekTests(_TempDataDirTest):
    def test_success_mocked_urllib(self) -> None:
        body = (
            b'{"object": "list", "data": '
            b'[{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]}'
        )
        response = _FakeHTTPResponse(body, status=200)
        with mock.patch(
            "urllib.request.urlopen", return_value=response
        ) as mocked_open:
            result = checker.test_deepseek(
                key=TEST_KEY, base_url="https://api.deepseek.com"
            )

        self.assertTrue(result["ok"])
        self.assertIn("连接成功", result["detail"])
        self.assertIn("2 个", result["detail"])
        self.assertNotIn(TEST_KEY, result["detail"])

        request = mocked_open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.deepseek.com/models")
        self.assertEqual(
            request.get_header("Authorization"), f"Bearer {TEST_KEY}"
        )
        self.assertEqual(mocked_open.call_args.kwargs.get("timeout"), 8)

    def test_http_401_is_readable_and_no_key_echo(self) -> None:
        error = urllib.error.HTTPError(
            "https://api.deepseek.com/models",
            401,
            "Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b'{"error": "invalid api key"}'),
        )
        with mock.patch("urllib.request.urlopen", side_effect=error):
            result = checker.test_deepseek(key=TEST_KEY)

        self.assertFalse(result["ok"])
        self.assertIn("401", result["detail"])
        self.assertIn("API Key", result["detail"])
        self.assertNotIn(TEST_KEY, result["detail"])

    def test_network_error_is_readable_and_no_key_echo(self) -> None:
        error = urllib.error.URLError(f"boom while using {TEST_KEY}")
        with mock.patch("urllib.request.urlopen", side_effect=error):
            result = checker.test_deepseek(key=TEST_KEY)

        self.assertFalse(result["ok"])
        self.assertIn("无法连接", result["detail"])
        self.assertNotIn(TEST_KEY, result["detail"])

    def test_no_key_skips_network(self) -> None:
        with mock.patch("urllib.request.urlopen") as mocked_open:
            result = checker.test_deepseek()

        self.assertFalse(result["ok"])
        self.assertIn("未配置", result["detail"])
        mocked_open.assert_not_called()

    def test_uses_saved_api_base(self) -> None:
        config.save_config({"api_base": "https://proxy.example.com/v1/"})
        response = _FakeHTTPResponse(b'{"data": []}', status=200)
        with mock.patch(
            "urllib.request.urlopen", return_value=response
        ) as mocked_open:
            result = checker.test_deepseek(key=TEST_KEY)

        self.assertTrue(result["ok"])
        request = mocked_open.call_args.args[0]
        self.assertEqual(
            request.full_url, "https://proxy.example.com/v1/models"
        )

    def test_rejects_non_http_base(self) -> None:
        with mock.patch("urllib.request.urlopen") as mocked_open:
            result = checker.test_deepseek(
                key=TEST_KEY, base_url="ftp://example.com"
            )
        self.assertFalse(result["ok"])
        self.assertIn("http", result["detail"].lower())
        mocked_open.assert_not_called()


class CheckerTests(_TempDataDirTest):
    def _patch_optional_missing(self) -> None:
        for name in OPTIONAL_CHECKS:
            patcher = mock.patch.object(
                checker,
                name,
                return_value=(False, "可选组件未安装（可选，可跳过）"),
            )
            patcher.start()
            self.addCleanup(patcher.stop)

    def _patch_deepseek(self, ok: bool = True) -> mock.MagicMock:
        patcher = mock.patch.object(
            checker,
            "test_deepseek",
            return_value={
                "ok": ok,
                "detail": "连接成功" if ok else "DeepSeek 请求失败（HTTP 401）",
            },
        )
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    @staticmethod
    def _by_id(result: dict) -> dict[str, dict]:
        return {item["id"]: item for item in result["items"]}

    def test_result_schema(self) -> None:
        self._patch_optional_missing()
        self._patch_deepseek()
        result = checker.check_all()

        self.assertIsInstance(result, dict)
        self.assertEqual(set(result), {"ready", "items"})
        self.assertIsInstance(result["ready"], bool)
        ids = [item["id"] for item in result["items"]]
        for required_id in ("account", "consent", "deepseek"):
            self.assertIn(required_id, ids)
        for optional_id in OPTIONAL_IDS:
            self.assertIn(optional_id, ids)
        for item in result["items"]:
            self.assertEqual(
                set(item),
                {"id", "label", "required", "ok", "detail", "action"},
            )
            self.assertIsInstance(item["id"], str)
            self.assertIsInstance(item["label"], str)
            self.assertIsInstance(item["required"], bool)
            self.assertIsInstance(item["ok"], bool)
            self.assertIsInstance(item["detail"], str)
            self.assertIsInstance(item["action"], str)

    def test_no_key_not_ready(self) -> None:
        self._patch_optional_missing()
        mocked_deepseek = self._patch_deepseek()
        result = checker.check_all(account_ok=True, consent_ok=True)

        self.assertFalse(result["ready"])
        deepseek = self._by_id(result)["deepseek"]
        self.assertFalse(deepseek["ok"])
        self.assertTrue(deepseek["required"])
        self.assertIn("未配置", deepseek["detail"])
        self.assertEqual(deepseek["action"], "deepseek")
        mocked_deepseek.assert_not_called()

    def test_ready_ignores_optional_missing(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()
        mocked_deepseek = self._patch_deepseek(ok=True)

        result = checker.check_all(account_ok=True, consent_ok=True)

        self.assertTrue(result["ready"])
        mocked_deepseek.assert_called_once()
        items = self._by_id(result)
        for optional_id in OPTIONAL_IDS:
            self.assertFalse(items[optional_id]["ok"])
            self.assertFalse(items[optional_id]["required"])
            self.assertTrue(items[optional_id]["detail"])

    def test_account_missing_blocks_ready(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()
        self._patch_deepseek(ok=True)

        result = checker.check_all(account_ok=False, consent_ok=True)

        self.assertFalse(result["ready"])
        self.assertEqual(self._by_id(result)["account"]["action"], "login")
        self.assertTrue(self._by_id(result)["consent"]["ok"])

    def test_consent_missing_blocks_ready(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()
        self._patch_deepseek(ok=True)

        result = checker.check_all(account_ok=True, consent_ok=False)

        self.assertFalse(result["ready"])
        self.assertEqual(self._by_id(result)["consent"]["action"], "consent")

    def test_setters_used_when_kwargs_omitted(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()
        self._patch_deepseek(ok=True)
        checker.set_account_ok(True)
        checker.set_consent_ok(True)

        result = checker.check_all()

        self.assertTrue(result["ready"])

    def test_failed_deepseek_probe_blocks_ready(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()
        self._patch_deepseek(ok=False)

        result = checker.check_all(account_ok=True, consent_ok=True)

        self.assertFalse(result["ready"])
        deepseek = self._by_id(result)["deepseek"]
        self.assertFalse(deepseek["ok"])
        self.assertIn("HTTP 401", deepseek["detail"])
        self.assertEqual(deepseek["action"], "deepseek")

    def test_key_read_error_is_readable_not_raised(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()

        with mock.patch.object(
            config,
            "get_deepseek_key",
            side_effect=config.ConfigError(
                "无法解密已保存的 DeepSeek API Key（Windows DPAPI 失败）"
            ),
        ):
            result = checker.check_all(account_ok=True, consent_ok=True)

        deepseek = self._by_id(result)["deepseek"]
        self.assertFalse(deepseek["ok"])
        self.assertIn("无法解密", deepseek["detail"])
        self.assertNotIn(TEST_KEY, deepseek["detail"])
        self.assertFalse(result["ready"])

    def test_optional_check_exception_is_caught(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()
        self._patch_deepseek(ok=True)

        # 用 side_effect 覆盖掉“全部缺失”的 mock，模拟单项检查内部抛异常。
        with mock.patch.object(
            checker, "_check_ollama", side_effect=RuntimeError("mock boom")
        ):
            result = checker.check_all(account_ok=True, consent_ok=True)

        ollama = self._by_id(result)["ollama"]
        self.assertFalse(ollama["ok"])
        self.assertIn("检查失败", ollama["detail"])
        self.assertIn("mock boom", ollama["detail"])
        self.assertTrue(result["ready"])  # 可选项异常不影响 ready

    def test_astrbot_url_override_passed_to_probe(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        self._patch_optional_missing()
        self._patch_deepseek(ok=True)

        with mock.patch.object(
            checker, "_check_astrbot", return_value=(False, "可选缺失")
        ) as mocked_astrbot:
            result = checker.check_all(
                account_ok=True,
                consent_ok=True,
                astrbot_url="http://127.0.0.1:9999",
            )

        mocked_astrbot.assert_called_once_with("http://127.0.0.1:9999")
        self.assertFalse(self._by_id(result)["astrbot"]["ok"])

    def test_astrbot_url_read_from_config(self) -> None:
        config.set_deepseek_key(TEST_KEY)
        config.save_config({"astrbot_url": "http://127.0.0.1:19999"})
        self._patch_optional_missing()
        self._patch_deepseek(ok=True)

        with mock.patch.object(
            checker, "_check_astrbot", return_value=(False, "可选缺失")
        ) as mocked_astrbot:
            checker.check_all(account_ok=True, consent_ok=True)

        mocked_astrbot.assert_called_once_with("http://127.0.0.1:19999")

    def test_file_optional_checks_return_usable_tuples(self) -> None:
        for func in (
            checker._check_watt_toolkit,
            checker._check_python,
            checker._check_ffmpeg,
            checker._check_webview2,
        ):
            ok, detail = func()
            self.assertIsInstance(ok, bool)
            self.assertIsInstance(detail, str)
            self.assertTrue(detail)


if __name__ == "__main__":
    unittest.main()
