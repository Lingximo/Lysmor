"""Lysmor Desktop 本机配置（``desktop_data/config.json``）。

约定：

- 数据目录默认是 ``desktop/desktop_data``，可用环境变量
  ``LYSMOR_DATA_DIR`` 覆盖（测试用）。
- 字段 ``api_base`` 默认 ``https://api.deepseek.com``。
- DeepSeek API Key 只以 ``secure_store``（Windows DPAPI）加密后的 base64
  形式保存到 ``deepseek_key_enc``；本模块任何情况下都不保存、不打印明文
  Key，也不把 Key 拼进异常消息。
- ``secure_store.py`` 由应用的安全存储模块提供，约定接口为
  ``protect_text(text) -> bytes`` / ``unprotect_text(data) -> str``；
  同时兼容其底层 bytes 接口 ``protect(data) -> bytes`` / ``unprotect(data) -> bytes``。
  本模块不复制 DPAPI 实现；模块缺失或加密失败时抛 ``ConfigError``。
- 写入采用同目录临时文件 + ``os.replace`` 原子替换，并保留上一版 ``.bak``。
"""

from __future__ import annotations

import base64
import binascii
import importlib
import importlib.util
import json
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

DATA_DIR_ENV = "LYSMOR_DATA_DIR"
CONFIG_FILENAME = "config.json"
DEFAULT_API_BASE = "https://api.deepseek.com"

DEFAULT_CONFIG: dict[str, Any] = {
    "api_base": DEFAULT_API_BASE,
    "deepseek_key_enc": "",
    # auto: 有本机 standalone webchat 时直接复用本机现有后端；没有才要求自己的 Key。
    # own: 强制使用用户自己的 DeepSeek Key；local: 强制使用本机 standalone webchat。
    "backend_mode": "auto",
}

SECURE_STORE_TEXT_FUNCS = ("protect_text", "unprotect_text")
SECURE_STORE_BYTES_FUNCS = ("protect", "unprotect")

_LOCK = threading.RLock()
_SECURE_STORE_LOCK = threading.RLock()
_SECURE_STORE: Any | None = None


class ConfigError(RuntimeError):
    """配置读写 / 加解密失败。

    消息面向用户，可直接展示在 UI；不会包含任何明文 Key。
    """


def _normalize_api_base(value: Any) -> str:
    """补全 http(s) 前缀并去掉末尾斜杠；空值回退默认。"""
    text = str(value or "").strip() or DEFAULT_API_BASE
    if "://" not in text:
        text = "https://" + text
    return text.rstrip("/") or DEFAULT_API_BASE


def data_dir() -> Path:
    """返回配置目录；每次调用都重新读取环境变量（便于测试）。"""
    override = (os.environ.get(DATA_DIR_ENV) or "").strip()
    if override:
        return Path(override).expanduser()
    # backend/config.py -> desktop/desktop_data
    return Path(__file__).resolve().parent.parent / "desktop_data"


def config_path() -> Path:
    """配置文件完整路径。"""
    return data_dir() / CONFIG_FILENAME


def load_config() -> dict[str, Any]:
    """读取本机配置。

    文件不存在、损坏或不可读时回退默认值，不抛异常、不打印文件内容
    （配置里可能有加密字段）。
    """
    cfg: dict[str, Any] = dict(DEFAULT_CONFIG)
    path = config_path()
    try:
        with _LOCK:
            raw = path.read_text(encoding="utf-8")
        if raw.strip():
            data = json.loads(raw)
            if isinstance(data, dict):
                cfg.update(data)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, UnicodeError):
        # 配置损坏：回退默认值；不记录内容，避免日志里出现敏感字段。
        pass
    cfg["api_base"] = _normalize_api_base(cfg.get("api_base"))
    enc = cfg.get("deepseek_key_enc")
    cfg["deepseek_key_enc"] = enc.strip() if isinstance(enc, str) else ""
    return cfg


def save_config(data: dict[str, Any]) -> dict[str, Any]:
    """把 ``data`` 合并进现有配置并原子写盘，返回写后的完整配置。

    - 传入的字段覆盖旧值，未传入的字段（包括已加密的 Key）保留。
    - 写盘前保留一份 ``config.json.bak``（上一版）。
    """
    if not isinstance(data, dict):
        raise ConfigError("配置必须是 dict")
    with _LOCK:
        cfg = load_config()
        for key, value in data.items():
            if isinstance(key, str):
                cfg[key] = value
        cfg["api_base"] = _normalize_api_base(cfg.get("api_base"))
        enc = cfg.get("deepseek_key_enc")
        cfg["deepseek_key_enc"] = enc if isinstance(enc, str) else ""

        path = config_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ConfigError(f"无法创建配置目录：{exc}") from exc

        fd = -1
        tmp_name = ""
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=path.name + ".tmp-", dir=str(path.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fd = -1  # 交给文件对象管理
                json.dump(cfg, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            if path.exists():
                try:
                    shutil.copy2(path, path.with_name(path.name + ".bak"))
                except OSError:
                    pass  # 备份失败不阻塞正式写入
            os.replace(tmp_name, path)
            tmp_name = ""
        except OSError as exc:
            raise ConfigError(f"无法写入本机配置文件：{exc}") from exc
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        return cfg


def _import_secure_store() -> Any:
    """按包导入 / 顶层导入 / 同目录文件 三种方式加载 secure_store。"""
    attempts: list[str] = []
    if __package__:
        try:
            return importlib.import_module(f"{__package__}.secure_store")
        except Exception as exc:  # noqa: BLE001 - 继续尝试其他方式
            attempts.append(f"{__package__}.secure_store: {exc}")
    try:
        return importlib.import_module("secure_store")
    except Exception as exc:  # noqa: BLE001
        attempts.append(f"secure_store: {exc}")

    sibling = Path(__file__).resolve().with_name("secure_store.py")
    if sibling.is_file():
        try:
            spec = importlib.util.spec_from_file_location(
                "_lysmor_secure_store", sibling
            )
            if spec is None or spec.loader is None:
                raise ImportError("无法加载模块规格")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        except Exception as exc:  # noqa: BLE001
            attempts.append(f"{sibling}: {exc}")

    raise ImportError(
        "未找到 desktop/backend/secure_store.py（Windows DPAPI 安全存储模块）。"
        "config.py 不会复制 DPAPI 实现，请先让应用生成/安装该模块后重试。"
        + (f"（已尝试：{'；'.join(attempts[:2])}）" if attempts else "")
    )


def _secure_store() -> Any:
    """返回已加载的 secure_store；缺失时抛可读的 ConfigError。"""
    global _SECURE_STORE
    with _SECURE_STORE_LOCK:
        if _SECURE_STORE is not None:
            return _SECURE_STORE
        try:
            module = _import_secure_store()
            has_text = all(
                callable(getattr(module, name, None))
                for name in SECURE_STORE_TEXT_FUNCS
            )
            has_bytes = all(
                callable(getattr(module, name, None))
                for name in SECURE_STORE_BYTES_FUNCS
            )
            if not has_text and not has_bytes:
                raise ImportError(
                    "secure_store 缺少 protect_text/unprotect_text"
                    "（或底层 protect/unprotect）函数"
                )
        except Exception as exc:  # noqa: BLE001
            raise ConfigError(f"安全存储（secure_store）不可用：{exc}") from exc
        _SECURE_STORE = module
        return module


def _protect_text(store: Any, text: str) -> bytes:
    """优先用 text 接口加密；没有时回退到底层 bytes 接口。"""
    text_func = getattr(store, "protect_text", None)
    try:
        if callable(text_func):
            blob = text_func(text)
        else:
            blob = store.protect(text.encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ConfigError(
            "无法加密 DeepSeek API Key（Windows DPAPI 失败），Key 未保存。"
        ) from exc
    if not isinstance(blob, (bytes, bytearray)) or not bytes(blob):
        raise ConfigError("secure_store 未返回有效的加密 bytes，Key 未保存。")
    return bytes(blob)


def _unprotect_text(store: Any, blob: bytes) -> str:
    """优先用 text 接口解密；没有时回退到底层 bytes 接口再按 UTF-8 解码。"""
    text_func = getattr(store, "unprotect_text", None)
    try:
        if callable(text_func):
            text = text_func(blob)
        else:
            raw = store.unprotect(blob)
            text = bytes(raw) if isinstance(raw, (bytes, bytearray)) else raw
    except Exception as exc:  # noqa: BLE001
        raise ConfigError(
            "无法解密已保存的 DeepSeek API Key（Windows DPAPI 解密失败；"
            "常见于更换了 Windows 账户，或复制了其他机器的配置文件）。"
            "请重新配置 Key。"
        ) from exc
    if isinstance(text, (bytes, bytearray)):
        try:
            return bytes(text).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConfigError(
                "解密结果不是有效的 UTF-8 文本，请重新配置 DeepSeek API Key。"
            ) from exc
    if not isinstance(text, str):
        raise ConfigError("secure_store 解密结果类型异常，请重新配置 DeepSeek API Key。")
    return text


def _reset_secure_store_cache() -> None:
    """清除 secure_store 缓存（仅供测试）。"""
    global _SECURE_STORE
    with _SECURE_STORE_LOCK:
        _SECURE_STORE = None


def _saved_enc() -> str:
    enc = load_config().get("deepseek_key_enc")
    return enc if isinstance(enc, str) else ""


def get_deepseek_key() -> str:
    """解密并返回已保存的 DeepSeek API Key；未配置返回 ``""``。"""
    enc = _saved_enc()
    if not enc:
        return ""
    store = _secure_store()
    try:
        blob = base64.b64decode(enc.encode("ascii"), validate=True)
    except (binascii.Error, ValueError, UnicodeError) as exc:
        raise ConfigError(
            "已保存的 DeepSeek API Key 数据损坏，请重新配置。"
        ) from exc
    text = _unprotect_text(store, blob)
    if not text.strip():
        raise ConfigError("解密得到的 DeepSeek API Key 为空，请重新配置。")
    return text.strip()


def set_deepseek_key(key: str) -> None:
    """加密并保存 DeepSeek API Key；失败时抛 ConfigError 且不落盘。"""
    if not isinstance(key, str):
        raise ConfigError("DeepSeek API Key 必须是文本")
    cleaned = key.strip()
    if not cleaned:
        raise ConfigError("DeepSeek API Key 不能为空")

    store = _secure_store()
    blob = _protect_text(store, cleaned)
    encoded = base64.b64encode(blob).decode("ascii")
    save_config({"deepseek_key_enc": encoded, "backend_mode": "own"})


def has_deepseek_key() -> bool:
    """是否已保存且可解密的 DeepSeek API Key。"""
    if not _saved_enc():
        return False
    try:
        return bool(get_deepseek_key())
    except ConfigError:
        return False
