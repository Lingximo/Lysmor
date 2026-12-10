"""LLM provider 选择回归测试。"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

LK = Path(__file__).resolve().parents[1] / "runtime" / "fish_runtime" / "lifekernel"
if str(LK) not in sys.path:
    sys.path.insert(0, str(LK))

from standalone_llm import default_provider_id, resolve  # noqa: E402


class ProviderSelectionTests(unittest.TestCase):
    def test_uses_configured_first_provider(self):
        cfg = {
            "provider": [{"id": "user-api", "provider_source_id": "user-source",
                          "model": "user-model"}],
            "provider_sources": [{"id": "user-source", "api_base": "https://example.invalid/v1",
                                  "key": []}],
        }
        self.assertEqual(default_provider_id(cfg), "user-api")

    def test_prefers_deepseek_when_present(self):
        cfg = {"provider": [{"id": "other"}, {"id": "deepseek/deepseek-flash"}]}
        self.assertEqual(default_provider_id(cfg), "deepseek/deepseek-flash")

    def test_env_override(self):
        cfg = {"provider": [{"id": "user-api"}]}
        with mock.patch.dict(os.environ, {"LYSMOR_LLM_PROVIDER": "user-api"}, clear=False):
            self.assertEqual(default_provider_id(cfg), "user-api")

    def test_missing_provider_raises(self):
        with self.assertRaises(KeyError):
            default_provider_id({"provider": []})

    def test_generic_open_source_config_resolves(self):
        cfg = {
            "provider": [{"id": "user-api", "provider_source_id": "user-source",
                          "model": "user-model"}],
            "provider_sources": [{"id": "user-source", "api_base": "https://example.invalid/v1",
                                  "key": ["test-key"]}],
        }
        info = resolve(cfg, default_provider_id(cfg))
        self.assertEqual(info["provider_id"], "user-api")
        self.assertEqual(info["source_id"], "user-source")


if __name__ == "__main__":
    unittest.main()
