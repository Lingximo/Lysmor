# -*- coding: utf-8 -*-
"""P2-2 独立 LLM shadow 的准备：只解析 旧聊天后端 现有 provider 配置。

默认 dry-run，不发起任何外部请求、不发送聊天、不写 state/记忆。
--live 才会调用同一 DeepSeek 兼容接口；当前阶段先保留开关，不默认执行。

失败判据：
- 找不到 provider / 模型
- api_base 不是 https
- key 缺失
- dry-run 出现任何网络请求
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CONFIG = os.environ.get("FISH_LLM_CONFIG") or os.environ.get("FISH_LLM_CONFIG_PRIVATE") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "llm_config.json")
STATE = os.path.join(os.environ.get("FISH_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lifekernel", "state", "life_state.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from standalone_prompt import build_prompt  # noqa: E402


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise ValueError("cmd_config 不是 object")
    return cfg


def default_provider_id(cfg: dict) -> str:
    """Pick the configured chat provider instead of a hardcoded model id."""
    explicit = (os.environ.get("LYSMOR_LLM_PROVIDER") or "").strip()
    if explicit:
        return explicit
    configured = str(cfg.get("default_provider") or "").strip()
    if configured:
        return configured
    models = [x for x in (cfg.get("provider") or []) if isinstance(x, dict)]
    ids = [str(x.get("id") or "").strip() for x in models]
    ids = [x for x in ids if x]
    if "deepseek/deepseek-flash" in ids:
        return "deepseek/deepseek-flash"
    if ids:
        return ids[0]
    raise KeyError("没有可用的 provider")


def resolve(cfg: dict, provider_id: str) -> dict:
    models = cfg.get("provider") or []
    sources = {str(x.get("id")): x for x in (cfg.get("provider_sources") or []) if isinstance(x, dict)}
    model = next((x for x in models if str(x.get("id")) == provider_id and isinstance(x, dict)), None)
    if model is None:
        raise KeyError("provider not found: " + provider_id)
    source_id = str(model.get("provider_source_id") or "")
    source = sources.get(source_id)
    if source is None:
        raise KeyError("provider_source not found: " + source_id)
    base = str(source.get("api_base") or "")
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("api_base 不是合法 https: " + base)
    keys = source.get("key") or []
    key_present = isinstance(keys, list) and any(str(x).strip() for x in keys)
    return {
        "ok": True,
        "provider_id": provider_id,
        "source_id": source_id,
        "model": model.get("model"),
        "api_base": base,
        "api_host": parsed.netloc,
        "key_present": bool(key_present),
        "timeout": model.get("timeout") or source.get("timeout"),
        "proxy": source.get("proxy") or "",
        "enable": source.get("enable"),
    }


def _key(cfg: dict, source_id: str) -> str:
    for source in (cfg.get("provider_sources") or []):
        if isinstance(source, dict) and str(source.get("id")) == source_id:
            keys = source.get("key") or []
            for key in keys:
                s = str(key or "").strip()
                if s:
                    return s
    raise KeyError("key missing")


def _live(cfg: dict, info: dict, message: str, max_tokens: int) -> int:
    key = _key(cfg, info["source_id"])
    prompt = build_prompt(STATE)
    body = {
        "model": info["model"],
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": message},
        ],
        "stream": False,
        "max_tokens": int(max_tokens),
        "temperature": 0.9,
        "top_p": 0.95,
    }
    req = urllib.request.Request(
        info["api_base"].rstrip("/") + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        },
    )
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=float(info.get("timeout") or 120)) as resp:
            raw = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        print(json.dumps({"ok": False, "error": "HTTP %s" % exc.code,
                          "latency_ms": int((time.time() - started) * 1000)},
                         ensure_ascii=False))
        return 4
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)[:200],
                          "latency_ms": int((time.time() - started) * 1000)},
                         ensure_ascii=False))
        return 5
    try:
        obj = json.loads(raw.decode("utf-8"))
        reply = obj["choices"][0]["message"]["content"]
        reply = str(reply or "")
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": "response parse: %s" % exc,
                          "latency_ms": int((time.time() - started) * 1000)},
                         ensure_ascii=False))
        return 6
    print(json.dumps({
        "ok": True,
        "provider_id": info["provider_id"],
        "http_status": status,
        "latency_ms": int((time.time() - started) * 1000),
        "reply_len": len(reply),
        "reply_sha256": hashlib.sha256(reply.encode("utf-8")).hexdigest(),
        "prompt_len": len(prompt),
    }, ensure_ascii=False, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--provider", default="deepseek/deepseek-flash")
    ap.add_argument("--live", action="store_true",
                    help="真正调用同一接口（shadow，不发送）")
    ap.add_argument("--message", default="在吗")
    ap.add_argument("--max-tokens", type=int, default=256)
    args = ap.parse_args()
    try:
        cfg = load_config(args.config)
        info = resolve(cfg, args.provider)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    info["dry_run"] = not args.live
    print(json.dumps(info, ensure_ascii=False, indent=1))
    if args.live:
        return _live(cfg, info, args.message, args.max_tokens)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
