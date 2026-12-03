"""Lysmor Desktop —— 本机安全存储（纯 Python 3.12 标准库）。

本模块提供两类基础能力：

1. Windows DPAPI 加解密：``ctypes`` 调用 ``crypt32!CryptProtectData`` /
   ``crypt32!CryptUnprotectData``，供本地账号自动登录令牌、DeepSeek API Key
   等敏感字段使用；
2. 原子文件写入：同目录临时文件 + ``os.replace``，避免写入过程中断电/崩溃
   留下半个文件。

安全底线
--------
* 只在 Windows 上提供 DPAPI。非 Windows（或 crypt32 调用失败）时
  :class:`SecureStoreError` 会被明确抛出，**不会**静默退化为明文存储；
* DPAPI 失败时的错误信息只包含平台 / Win32 错误码，绝不包含被加密的数据；
* 本模块不写日志、不打印任何明文。

用法::

    from backend import secure_store

    blob = secure_store.protect(b"secret")       # -> 密文 bytes
    plain = secure_store.unprotect(blob)         # -> 原文 bytes

    secure_store.protect_to_file("secret.bin", b"secret")
    plain = secure_store.unprotect_from_file("secret.bin")
"""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
from ctypes import wintypes
from functools import lru_cache

__all__ = [
    "SecureStoreError",
    "dpapi_available",
    "protect",
    "unprotect",
    "protect_text",
    "unprotect_text",
    "protect_to_file",
    "unprotect_from_file",
    "atomic_write_bytes",
    "atomic_write_text",
    "read_bytes",
]

_IS_WINDOWS = sys.platform == "win32"

# CryptProtectData / CryptUnprotectData 的 dwFlags：禁止弹出任何 UI。
_CRYPTPROTECT_UI_FORBIDDEN = 0x01

# 原子写入的临时文件后缀（测试会检查没有残留）。
_TMP_SUFFIX = ".part-tmp"


class SecureStoreError(RuntimeError):
    """安全存储不可用或加解密失败。

    异常消息只描述失败原因（平台 / 错误码），不包含任何明文或密文。
    """


class _DATA_BLOB(ctypes.Structure):
    """对应 Windows 的 ``DATA_BLOB``。"""

    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


@lru_cache(maxsize=1)
def _dpapi_libraries():
    """懒加载并配置 crypt32 / kernel32。只缓存成功结果。"""
    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except OSError as exc:  # pragma: no cover - 仅异常环境
        raise SecureStoreError(
            f"无法加载 Windows DPAPI 组件（crypt32）：{exc}"
        ) from exc

    try:
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DATA_BLOB),
        ]
        crypt32.CryptProtectData.restype = wintypes.BOOL

        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DATA_BLOB),
        ]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL

        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
    except AttributeError as exc:  # pragma: no cover - 仅异常环境
        raise SecureStoreError(
            "当前系统缺少 DPAPI 接口（CryptProtectData/CryptUnprotectData）"
        ) from exc

    return crypt32, kernel32


def _require_windows() -> None:
    """非 Windows 时明确报错，绝不回退到明文存储。"""
    if not _IS_WINDOWS:
        raise SecureStoreError(
            f"DPAPI 加密仅支持 Windows（当前平台：{sys.platform}）。"
            "为避免凭据明文落盘，本模块拒绝降级为明文存储。"
        )


def dpapi_available() -> bool:
    """当前环境 DPAPI 是否可用（Windows 且 crypt32 可加载）。

    不可用时调用 :func:`protect` / :func:`unprotect` 会抛
    :class:`SecureStoreError`，调用方应显式处理（例如关闭自动登录并提示），
    不允许把明文直接写盘。
    """
    if not _IS_WINDOWS:
        return False
    try:
        _require_windows()
        _dpapi_libraries()
    except SecureStoreError:
        return False
    return True


def _make_blob(data: bytes):
    """把 bytes 包装成 DATA_BLOB，返回 (blob, 保持存活的 buffer)。"""
    raw = bytes(data)
    size = len(raw)
    # 空数据也要分配 1 字节，避免 pbData 为 NULL 引起 ctypes 异常。
    buffer = ctypes.create_string_buffer(raw, max(size, 1))
    blob = _DATA_BLOB(
        size, ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
    )
    return blob, buffer


def _local_free(kernel32, blob: _DATA_BLOB) -> None:
    """释放 DPAPI 分配的 DATA_BLOB 内存。"""
    if blob.pbData:
        try:
            kernel32.LocalFree(ctypes.cast(blob.pbData, ctypes.c_void_p))
        except OSError:  # pragma: no cover - 释放失败无从补救
            pass
        blob.pbData = None
        blob.cbData = 0


def protect(
    data: bytes,
    *,
    entropy: bytes | None = None,
    description: str | None = None,
) -> bytes:
    """用当前 Windows 用户的 DPAPI 凭据加密 ``data``。

    参数：
        data: 待加密的字节串（token、API Key 等）。
        entropy: 可选附加熵；解密时必须提供相同值，可把密文绑定到本应用。
        description: 可选的 DPAPI 描述（只写进密文头部，不含敏感数据）。

    返回：DPAPI 密文（bytes）。

    异常：
        SecureStoreError: 非 Windows、DPAPI 不可用或加密失败。
        TypeError: ``data`` / ``entropy`` 不是 bytes 类对象。
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data 必须是 bytes")
    if entropy is not None and not isinstance(
        entropy, (bytes, bytearray, memoryview)
    ):
        raise TypeError("entropy 必须是 bytes 或 None")

    _require_windows()
    crypt32, kernel32 = _dpapi_libraries()

    blob_in, _keep_in = _make_blob(data)
    entropy_blob = None
    entropy_ptr = None
    if entropy is not None:
        entropy_blob, _keep_entropy = _make_blob(entropy)
        entropy_ptr = ctypes.byref(entropy_blob)

    blob_out = _DATA_BLOB()
    try:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            description,
            entropy_ptr,
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(blob_out),
        )
    except OSError as exc:  # pragma: no cover - 仅异常环境
        raise SecureStoreError(
            f"调用 DPAPI 加密接口失败：{exc}"
        ) from exc

    if not ok:
        code = ctypes.get_last_error()
        raise SecureStoreError(f"DPAPI 加密失败（Win32 错误码 {code}）")

    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _local_free(kernel32, blob_out)


def unprotect(
    blob: bytes,
    *,
    entropy: bytes | None = None,
) -> bytes:
    """解密 :func:`protect` 生成的 DPAPI 密文。

    异常：
        SecureStoreError: 非 Windows、DPAPI 不可用、密文损坏、
            或不属于当前 Windows 用户 / entropy 不匹配。
    """
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        raise TypeError("blob 必须是 bytes")
    if entropy is not None and not isinstance(
        entropy, (bytes, bytearray, memoryview)
    ):
        raise TypeError("entropy 必须是 bytes 或 None")

    _require_windows()
    crypt32, kernel32 = _dpapi_libraries()

    blob_in, _keep_in = _make_blob(blob)
    entropy_blob = None
    entropy_ptr = None
    if entropy is not None:
        entropy_blob, _keep_entropy = _make_blob(entropy)
        entropy_ptr = ctypes.byref(entropy_blob)

    blob_out = _DATA_BLOB()
    description_out = wintypes.LPWSTR()
    try:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            ctypes.byref(description_out),
            entropy_ptr,
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(blob_out),
        )
    except OSError as exc:  # pragma: no cover - 仅异常环境
        raise SecureStoreError(
            f"调用 DPAPI 解密接口失败：{exc}"
        ) from exc

    try:
        if not ok:
            code = ctypes.get_last_error()
            raise SecureStoreError(f"DPAPI 解密失败（Win32 错误码 {code}）")
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _local_free(kernel32, blob_out)
        if description_out:
            try:
                kernel32.LocalFree(
                    ctypes.cast(description_out, ctypes.c_void_p)
                )
            except OSError:  # pragma: no cover
                pass


def atomic_write_bytes(
    path: str | os.PathLike[str],
    data: bytes,
    *,
    private: bool = True,
) -> None:
    """原子写入字节文件（临时文件 + fsync + ``os.replace``）。

    ``private=True`` 时尽力把权限设为仅当前用户可读写
    （Windows 上 ``os.chmod`` 只能改只读位，主要由 DPAPI 保证机密性）。
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data 必须是 bytes")

    target = os.path.abspath(os.fspath(path))
    directory = os.path.dirname(target)
    os.makedirs(directory, exist_ok=True)

    fd, tmp_path = tempfile.mkstemp(
        prefix=".tmp-", suffix=_TMP_SUFFIX, dir=directory
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(bytes(data))
            handle.flush()
            os.fsync(handle.fileno())
        if private:
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:  # pragma: no cover - Windows 上可能受限
                pass
        os.replace(tmp_path, target)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def atomic_write_text(
    path: str | os.PathLike[str],
    text: str,
    *,
    encoding: str = "utf-8",
) -> None:
    """原子写入文本文件（UTF-8 默认）。"""
    if not isinstance(text, str):
        raise TypeError("text 必须是 str")
    atomic_write_bytes(path, text.encode(encoding))


def read_bytes(path: str | os.PathLike[str]) -> bytes:
    """读取整个文件；文件不存在时抛 ``FileNotFoundError``。"""
    with open(os.fspath(path), "rb") as handle:
        return handle.read()


def protect_text(
    text: str,
    *,
    entropy: bytes | None = None,
    description: str | None = None,
) -> bytes:
    """加密 UTF-8 文本（供配置模块等使用，如 DeepSeek API Key）。"""
    if not isinstance(text, str):
        raise TypeError("text 必须是 str")
    return protect(
        text.encode("utf-8"), entropy=entropy, description=description
    )


def unprotect_text(
    blob: bytes,
    *,
    entropy: bytes | None = None,
) -> str:
    """解密 :func:`protect_text` 生成的密文并还原 UTF-8 文本。"""
    return unprotect(blob, entropy=entropy).decode("utf-8")


def protect_to_file(
    path: str | os.PathLike[str],
    data: bytes,
    *,
    entropy: bytes | None = None,
    description: str | None = None,
) -> None:
    """加密后原子写入文件（不落明文）。"""
    atomic_write_bytes(
        path,
        protect(data, entropy=entropy, description=description),
    )


def unprotect_from_file(
    path: str | os.PathLike[str],
    *,
    entropy: bytes | None = None,
) -> bytes:
    """读取文件并解密；失败抛 :class:`SecureStoreError`。"""
    return unprotect(read_bytes(path), entropy=entropy)
