"""Lysmor Desktop 环境检查。

原则：每一项都做真实检测，不允许假绿；所有网络 / 文件异常都转成可读的
``detail``，``check_all()`` 不向 UI 抛异常。

数据来源约定：

- 本地账号 / 免责声明由 app 层通过 ``set_account_ok()`` / ``set_consent_ok()``
  传入，或直接调用 ``check_all(account_ok=..., consent_ok=...)``。
- DeepSeek Key 由 ``backend/config.py`` 提供；网络测试走 ``test_deepseek()``。
- 可选项缺失只标“可选缺失”，不影响 ``ready``。

返回结构::

    {
      "ready": bool,
      "items": [
        {"id": str, "label": str, "required": bool, "ok": bool,
         "detail": str, "action": str}
      ]
    }

``action`` 约定：必需项未通过时为 UI 目标屏名（``login`` / ``consent`` /
``deepseek``）；可选缺失时为官方安装地址；检查通过时为 ``""``。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

try:  # 作为包导入：backend.checker
    from . import config as app_config
    from . import services as local_services
except ImportError:  # 作为顶层模块导入（app.py 把 backend 放进 sys.path）
    import config as app_config
    import services as local_services

DEEPSEEK_DEFAULT_BASE = "https://api.deepseek.com"
DEEPSEEK_TIMEOUT = 8.0
LOCAL_PROBE_TIMEOUT = 2.0
MIN_PYTHON = (3, 10)
WEBCHAT_DEFAULT_BASE = "http://127.0.0.1:8788"
OLLAMA_TAGS_URL = "http://127.0.0.1:11434/api/tags"
USER_AGENT = "LysmorDesktop/0.1 (+local)"

WATT_TOOLKIT_MARKERS = (
    Path(r"C:\Users\Public\Desktop\Watt Toolkit.lnk"),
    Path(r"D:\Steam++\Steam++.exe"),
)
WEBVIEW2_DIRS = (
    Path(r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application"),
    Path(r"C:\Program Files\Microsoft\EdgeWebView\Application"),
)

WATT_TOOLKIT_URL = "https://github.com/BeyondDimension/SteamTools"
PYTHON_URL = "https://www.python.org/downloads/"
OLLAMA_URL = "https://ollama.com/download"
FFMPEG_URL = "https://ffmpeg.org/download.html"
WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"

_ACCOUNT_OK = False
_CONSENT_OK = False

_BEARER_PATTERN = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{6,}")
_API_KEY_PATTERN = re.compile(
    r"(?i)((?:api[_-]?key|authorization)[\"'\s:=]+)[A-Za-z0-9._\-]{6,}"
)


def set_account_ok(ok: bool) -> None:
    """由 app 层通知：本地账号是否已登录。"""
    global _ACCOUNT_OK
    _ACCOUNT_OK = bool(ok)


def set_consent_ok(ok: bool) -> None:
    """由 app 层通知：版权/免责声明是否已同意。"""
    global _CONSENT_OK
    _CONSENT_OK = bool(ok)


# 兼容 app 层可能使用的命名。
set_disclaimer_ok = set_consent_ok


def _redact(text: Any, secret: str = "") -> str:
    """去掉文本中可能出现的 Key，保证 detail 不回显。"""
    out = str(text or "")
    if secret:
        out = out.replace(secret, "***")
    out = _BEARER_PATTERN.sub(r"\1***", out)
    out = _API_KEY_PATTERN.sub(r"\1***", out)
    return out


def _readable_error(exc: Any) -> str:
    """把异常转成面向用户的一句话，不抛二次异常。"""
    try:
        if isinstance(exc, urllib.error.HTTPError):
            return f"HTTP {exc.code} {exc.reason}".strip()
        if isinstance(exc, urllib.error.URLError):
            return "无法连接服务：" + _readable_error(exc.reason)
        if isinstance(exc, (TimeoutError, socket.timeout)):
            return "请求超时"
        if isinstance(exc, ssl.SSLError):
            return "TLS 握手失败（检查系统时间 / 证书 / 代理）"
        message = str(exc).strip()
        return message[:200] if message else exc.__class__.__name__
    except Exception:  # noqa: BLE001 - 异常处理本身也绝不抛
        return "未知错误"


def _with_scheme(value: Any, default_scheme: str = "https") -> str:
    text = str(value or "").strip()
    if "://" not in text:
        text = f"{default_scheme}://" + text
    return text.rstrip("/")


def _is_http_url(url: str) -> bool:
    return bool(re.match(r"^https?://[^\s/]+", url, re.IGNORECASE))


def _config_api_base() -> str:
    try:
        value = app_config.load_config().get("api_base")
        return str(value or DEEPSEEK_DEFAULT_BASE)
    except Exception:  # noqa: BLE001
        return DEEPSEEK_DEFAULT_BASE


def _count_models(body: bytes) -> int | None:
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if isinstance(data, dict):
        for key in ("data", "models"):
            value = data.get(key)
            if isinstance(value, list):
                return len(value)
    return None


def _local_opener() -> urllib.request.OpenerDirector:
    """本机探测绕过系统代理，避免代理把 127.0.0.1 请求转走。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_deepseek(
    key: str | None = None, base_url: str | None = None
) -> dict[str, Any]:
    """真实请求 ``GET {base_url}/models`` 验证 DeepSeek Key。

    返回 ``{"ok": bool, "detail": str}``；detail 绝不包含 Key。
    任何异常都被捕获成可读 detail，不向外抛。
    """
    secret = ""
    try:
        if key is None:
            try:
                secret = app_config.get_deepseek_key()
            except Exception as exc:  # noqa: BLE001 - 配置/解密失败转 detail
                return {
                    "ok": False,
                    "detail": _redact(
                        "读取已保存的 DeepSeek API Key 失败：" + _readable_error(exc),
                        secret,
                    ),
                }
        else:
            secret = str(key)
        secret = secret.strip() if isinstance(secret, str) else ""
        if not secret:
            return {"ok": False, "detail": "未配置 DeepSeek API Key"}

        base = _with_scheme(
            base_url if base_url is not None else _config_api_base(), "https"
        )
        if not _is_http_url(base):
            return {
                "ok": False,
                "detail": "API 地址必须以 http:// 或 https:// 开头",
            }
        url = base + "/models"
        request = urllib.request.Request(
            url,
            method="GET",
            headers={
                "Authorization": f"Bearer {secret}",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )

        try:
            with urllib.request.urlopen(
                request, timeout=DEEPSEEK_TIMEOUT
            ) as response:
                status = getattr(response, "status", None)
                if status is None:
                    status = response.getcode()
                status = int(status or 0)
                body = response.read(256 * 1024)
                count = _count_models(body)
                if 200 <= status < 300:
                    detail = f"DeepSeek API 连接成功（HTTP {status}"
                    if count is not None:
                        detail += f"，可用模型 {count} 个"
                    detail += "）"
                    result: dict[str, Any] = {"ok": True, "detail": detail}
                else:
                    result = {
                        "ok": False,
                        "detail": f"DeepSeek API 返回异常状态（HTTP {status}）",
                    }
        except urllib.error.HTTPError as exc:
            code = int(getattr(exc, "code", 0) or 0)
            reason = {
                401: "API Key 无效或已失效",
                402: "账户余额不足",
                403: "API Key 无权限",
                404: "接口地址不正确（检查 api_base）",
                429: "请求过于频繁或额度受限",
            }.get(code, "接口返回错误")
            try:
                exc.close()
            except Exception:  # noqa: BLE001
                pass
            result = {
                "ok": False,
                "detail": f"DeepSeek 请求失败（HTTP {code}）：{reason}",
            }
        except urllib.error.URLError as exc:
            reason = _readable_error(exc.reason)
            if "timed out" in str(reason).lower() or "超时" in reason:
                detail = "连接 DeepSeek API 超时（8 秒），请检查网络或代理"
            else:
                detail = f"无法连接 DeepSeek API：{reason}"
            result = {"ok": False, "detail": detail}
        except (TimeoutError, socket.timeout):
            result = {
                "ok": False,
                "detail": "连接 DeepSeek API 超时（8 秒），请检查网络或代理",
            }
        except ssl.SSLError:
            result = {
                "ok": False,
                "detail": "DeepSeek API TLS 握手失败（检查系统时间 / 证书 / 代理）",
            }
        except Exception as exc:  # noqa: BLE001
            result = {
                "ok": False,
                "detail": "检查 DeepSeek API 时出错：" + _readable_error(exc),
            }
        result["detail"] = _redact(result.get("detail", ""), secret)
        return result
    except Exception as exc:  # noqa: BLE001 - 兜底：绝不让 UI 收到异常
        return {
            "ok": False,
            "detail": _redact("检查 DeepSeek API 时出错：" + _readable_error(exc), secret),
        }


def _check_watt_toolkit() -> tuple[bool, str]:
    for marker in WATT_TOOLKIT_MARKERS:
        try:
            if marker.exists():
                return True, f"已检测到 Watt Toolkit（{marker}）"
        except OSError:
            continue
    return False, "未检测到 Watt Toolkit（可选，可跳过）"


def _check_webchat(base_url: str | None = None) -> tuple[bool, str]:
    base = _with_scheme(base_url or WEBCHAT_DEFAULT_BASE, "http")
    if not _is_http_url(base):
        return False, f"webchat 地址无效：{base}"
    probe = base + "/api/health"
    request = urllib.request.Request(
        probe,
        method="GET",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with _local_opener().open(request, timeout=LOCAL_PROBE_TIMEOUT) as response:
            status = getattr(response, "status", None) or response.getcode()
            body = response.read(64 * 1024)
        ok = bool(200 <= int(status) < 500 and b'"ok"' in body)
        return ok, f"本机 webchat 已响应（{probe}，HTTP {status}）"
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        return False, f"未连接本机 webchat（{probe}）：{_readable_error(exc)}"


def _local_backend() -> tuple[bool, str]:
    # 2026-12-08 换血：聊天只依赖本机 webchat(8788)/standalone。
    webchat_ok, webchat_detail = _check_webchat(local_services.pick_webchat_url())
    if webchat_ok:
        return True, "使用本机 standalone webchat，无需单独填 DeepSeek Key"
    return False, webchat_detail


def _check_python() -> tuple[bool, str]:
    info = sys.version_info
    version = f"{info.major}.{info.minor}.{info.micro}"
    minimal = f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]}"
    if (info.major, info.minor) >= MIN_PYTHON:
        return True, f"Python {version}"
    return False, f"Python {version} 低于建议版本 {minimal}+（可选，可跳过）"


def _check_ollama() -> tuple[bool, str]:
    request = urllib.request.Request(
        OLLAMA_TAGS_URL,
        method="GET",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with _local_opener().open(
            request, timeout=LOCAL_PROBE_TIMEOUT
        ) as response:
            status = getattr(response, "status", None)
            if status is None:
                status = response.getcode()
            try:
                body = response.read(256 * 1024)
            except Exception:  # noqa: BLE001
                body = b""
    except urllib.error.HTTPError as exc:
        return True, f"Ollama 端口 11434 有 HTTP 响应（HTTP {exc.code}）"
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        return False, (
            f"未检测到 Ollama（127.0.0.1:11434 无响应：{_readable_error(exc)}）"
            "（可选，可跳过）"
        )
    count = _count_models(body)
    if count is not None:
        return True, f"Ollama 服务已响应（HTTP {status}，本地模型 {count} 个）"
    return True, f"Ollama 端口 11434 有 HTTP 响应（HTTP {status}）"


def _check_ffmpeg() -> tuple[bool, str]:
    try:
        path = shutil.which("ffmpeg")
    except Exception as exc:  # noqa: BLE001
        return False, f"检测 ffmpeg 时出错：{_readable_error(exc)}（可选，可跳过）"
    if path:
        return True, f"已找到 ffmpeg（{path}）"
    return False, "未检测到 ffmpeg（可选，可跳过；视频相关功能需要）"


def _check_webview2() -> tuple[bool, str]:
    candidates = list(WEBVIEW2_DIRS)
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        candidates.append(
            Path(local_appdata) / "Microsoft" / "EdgeWebView" / "Application"
        )
    for directory in candidates:
        try:
            if directory.is_dir() and any(
                child.is_dir() for child in directory.iterdir()
            ):
                return True, f"已安装 WebView2 运行时（{directory}）"
        except OSError:
            continue
    return False, "未检测到 WebView2 运行时（可选，可跳过；桌面窗口需要）"


def _required_item(
    item_id: str,
    label: str,
    ok: bool,
    *,
    detail_ok: str,
    detail_missing: str,
    action: str,
) -> dict[str, Any]:
    return {
        "id": item_id,
        "label": label,
        "required": True,
        "ok": bool(ok),
        "detail": detail_ok if ok else detail_missing,
        "action": "" if ok else action,
    }


def _optional_item(
    item_id: str,
    label: str,
    check: Callable[[], tuple[bool, str]],
    action_when_missing: str,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": item_id,
        "label": label,
        "required": False,
        "ok": False,
        "detail": "",
        "action": action_when_missing,
    }
    try:
        ok, detail = check()
        item["ok"] = bool(ok)
        item["detail"] = str(detail)
        if ok:
            item["action"] = ""
    except Exception as exc:  # noqa: BLE001 - 单项失败不影响其他项
        item["ok"] = False
        item["detail"] = "检查失败：" + _readable_error(exc)
    return item


def _deepseek_item(
    api_base: str,
    backend_mode: str = "auto",
    local_ok: bool = False,
    local_detail: str = "",
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": "deepseek",
        "label": "聊天/陪伴后端可用",
        "required": True,
        "ok": False,
        "detail": "",
        "action": "deepseek",
    }

    # 使用本机现有的 standalone webchat：不读取、不复制她的 API Key。
    if backend_mode in ("auto", "local") and local_ok:
        item["label"] = "本机独立后端（standalone）已连接"
        item["ok"] = True
        item["detail"] = local_detail
        item["action"] = ""
        return item
    if backend_mode == "local" and not local_ok:
        item["label"] = "本机独立后端（standalone）"
        item["detail"] = local_detail or "本机 standalone webchat 未运行"
        item["action"] = "components"
        return item

    item["label"] = "DeepSeek API 已配置且可用"
    try:
        key = app_config.get_deepseek_key()
    except Exception as exc:  # noqa: BLE001 - 安全存储/解密失败转可读 detail
        item["detail"] = "读取已保存的 DeepSeek API Key 失败：" + _readable_error(
            exc
        )
        item["action"] = "deepseek"
        return item
    if not key:
        item["detail"] = "未配置 DeepSeek API Key"
        item["action"] = "deepseek"
        return item

    try:
        outcome = test_deepseek(key=key, base_url=api_base)
    except Exception as exc:  # noqa: BLE001 - test_deepseek 理论上不抛，双保险
        outcome = {
            "ok": False,
            "detail": "检查 DeepSeek API 时出错：" + _readable_error(exc),
        }
    ok = bool(outcome.get("ok"))
    item["ok"] = ok
    item["detail"] = str(
        outcome.get("detail") or ("DeepSeek API 可用" if ok else "DeepSeek API 检查失败")
    )
    item["action"] = "" if ok else "deepseek"
    return item


FULLSTACK_SERVICES = (
    ("fullstack_hub", "全功能 Hub", 8009, "/api/status"),
    ("fullstack_chat", "全功能 聊天", 8001, "/api/health"),
    ("fullstack_gallery", "全功能 画廊", 8002, "/"),
    ("fullstack_video", "全功能 视频", 8003, "/"),
    ("fullstack_life", "全功能 生命面板", 8005, "/"),
    ("fullstack_brain", "全功能 记忆星图", 8006, "/"),
    ("fullstack_house", "全功能 大平层", 8007, "/"),
    ("fullstack_hands", "全功能 她的手", 8010, "/health"),
)


def _fullstack_required() -> bool:
    return str(os.environ.get("LYSMOR_REQUIRE_FULLSTACK") or "").strip() == "1"


def _probe_fullstack(port: int, path: str, timeout: float = LOCAL_PROBE_TIMEOUT) -> tuple[bool, str]:
    url = "http://127.0.0.1:%d%s" % (int(port), path)
    request = urllib.request.Request(
        url, method="GET",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/html"})
    try:
        with _local_opener().open(request, timeout=timeout) as response:
            status = getattr(response, "status", None)
            if status is None:
                status = response.getcode()
            status = int(status or 0)
            body = response.read(4096)
        if 200 <= status < 500:
            return True, "已响应（%s，HTTP %d）" % (url, status)
        return False, "返回异常状态（%s，HTTP %d）" % (url, status)
    except Exception as exc:  # noqa: BLE001
        return False, "未响应（%s）：%s" % (url, _readable_error(exc))


def _fullstack_llm_item() -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": "fullstack_llm", "label": "全功能聊天已配置 API Key",
        "required": True, "ok": False, "detail": "", "action": "deepseek",
    }
    root = (os.environ.get("LYSMOR_FULLSTACK_ROOT") or "").strip()
    if not root:
        item["detail"] = "找不到 fullstack 配置目录"
        return item
    try:
        with open(os.path.join(root, "config.json"), encoding="utf-8-sig") as f:
            cfg = json.load(f)
        llm = cfg.get("llm") if isinstance(cfg, dict) else None
        key = str((llm or {}).get("api_key") or "").strip()
        if key:
            item["ok"] = True
            item["detail"] = "全功能聊天后端已配置 API Key"
            item["action"] = ""
        else:
            item["detail"] = "未配置全功能聊天 API Key"
    except Exception as exc:  # noqa: BLE001
        item["detail"] = "读取 fullstack 配置失败：" + _readable_error(exc)
    return item


def _fullstack_items() -> list[dict[str, Any]]:
    required = _fullstack_required()
    items = []
    for sid, label, port, path in FULLSTACK_SERVICES:
        ok, detail = _probe_fullstack(port, path,
                                      8.0 if sid == "fullstack_hub" else LOCAL_PROBE_TIMEOUT)
        items.append({
            "id": sid,
            "label": label,
            "required": bool(required),
            "ok": bool(ok),
            "detail": detail,
            "action": "" if ok else "checks",
        })
    return items


def _check_all(
    account_ok: bool | None,
    consent_ok: bool | None,
    config_data: dict[str, Any] | None,
    backend_mode: str | None = None,
) -> dict[str, Any]:
    account_state = _ACCOUNT_OK if account_ok is None else bool(account_ok)
    consent_state = _CONSENT_OK if consent_ok is None else bool(consent_ok)

    cfg: dict[str, Any]
    try:
        cfg = dict(app_config.load_config()) if config_data is None else dict(config_data)
    except Exception:  # noqa: BLE001 - 配置读失败按默认处理，DeepSeek 项会给出详情
        cfg = {}

    api_base = _with_scheme(
        cfg.get("api_base") or DEEPSEEK_DEFAULT_BASE, "https"
    )
    mode = str(backend_mode or cfg.get("backend_mode") or "auto").lower()
    if mode not in ("auto", "own", "local"):
        mode = "auto"
    local_ok, local_detail = (False, "")
    if mode in ("auto", "local"):
        local_ok, local_detail = _local_backend()

    items: list[dict[str, Any]] = [
        _required_item(
            "account",
            "本地账号已登录",
            account_state,
            detail_ok="本地账号已登录（本机应用锁，不是云账号）",
            detail_missing="尚未登录本地账号",
            action="login",
        ),
        _required_item(
            "consent",
            "版权/免责声明已同意",
            consent_state,
            detail_ok="已记录版权/免责声明同意",
            detail_missing="尚未同意版权/免责声明",
            action="consent",
        ),
        _deepseek_item(api_base, mode, local_ok, local_detail),
        _optional_item(
            "watt",
            "Watt Toolkit（GitHub 加速，可选）",
            _check_watt_toolkit,
            WATT_TOOLKIT_URL,
        ),
        _optional_item("python", "Python 运行时（可选）", _check_python, PYTHON_URL),
        _optional_item(
            "ollama", "Ollama 本地模型服务（可选）", _check_ollama, OLLAMA_URL
        ),
        _optional_item("ffmpeg", "ffmpeg（可选）", _check_ffmpeg, FFMPEG_URL),
        _optional_item(
            "webview2", "WebView2 运行时（可选）", _check_webview2, WEBVIEW2_URL
        ),
    ]
    items.extend(_fullstack_items())
    if _fullstack_required():
        items.append(_fullstack_llm_item())
    ready = all(item["ok"] for item in items if item["required"])
    return {"ready": bool(ready), "items": items}


def check_all(
    account_ok: bool | None = None,
    consent_ok: bool | None = None,
    config_data: dict[str, Any] | None = None,
    backend_mode: str | None = None,
) -> dict[str, Any]:
    """执行全部检查并返回 ``{"ready": bool, "items": [...]}``。

    ``account_ok`` / ``consent_ok`` 为 ``None`` 时使用 app 层通过
    ``set_account_ok`` / ``set_consent_ok`` 设置的状态。

    极端情况下内部错误也会被兜底为一份可展示的失败清单，不向 UI 抛异常。
    """
    try:
        return _check_all(account_ok, consent_ok, config_data, backend_mode)
    except Exception as exc:  # noqa: BLE001
        return {
            "ready": False,
            "items": [
                {
                    "id": "internal",
                    "label": "环境检查",
                    "required": True,
                    "ok": False,
                    "detail": "环境检查内部错误：" + _readable_error(exc),
                    "action": "",
                }
            ],
        }
