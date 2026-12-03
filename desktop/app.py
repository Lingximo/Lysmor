# -*- coding: utf-8 -*-
"""Lysmor Desktop local server + pywebview shell.

Run:
    python desktop/app.py

The HTTP server binds 127.0.0.1 only. The UI is served from desktop/ui.
The account/API-key data stays in %LOCALAPPDATA%\\Lysmor by default.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
import threading
import time
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from aiohttp import web
from backend.api import create_app
from backend.auth import LocalAuth
from backend.config import load_config
from backend.consent import ConsentStore

APP_NAME = "Lysmor"
DEFAULT_DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Lysmor")
DATA_DIR = os.environ.get("LYSMOR_DATA_DIR", DEFAULT_DATA_DIR)
os.environ.setdefault("LYSMOR_DATA_DIR", DATA_DIR)


class DesktopContext:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.auth = LocalAuth(os.path.join(data_dir, "account"))
        self.consent = ConsentStore(os.path.join(data_dir, "account"))
        self.user = self.auth.auto_login()
        self.api_token = secrets.token_urlsafe(24)
        self.checks = {"ready": False, "items": []}
        self.started_at = time.time()

    def require_user(self):
        user = self.auth.current_user()
        self.user = user
        return user

    def consent_ok(self) -> bool:
        user = self.require_user()
        if not user:
            return False
        return self.consent.is_accepted(user.get("username", ""))


def _make_loopback_server(app: web.Application):
    runner = web.AppRunner(app)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    ready = threading.Event()
    state = {"runner": runner, "port": 0, "error": None}

    async def _start():
        try:
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            sockets = getattr(site._server, "sockets", None) or []
            state["port"] = int(sockets[0].getsockname()[1]) if sockets else 0
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
        finally:
            ready.set()

    def run():
        try:
            loop.run_until_complete(_start())
            loop.run_forever()
        finally:
            try:
                loop.run_until_complete(runner.cleanup())
            except Exception:  # noqa: BLE001
                pass
            loop.close()

    threading.Thread(target=run, name="lysmor-http", daemon=True).start()
    ready.wait(10)
    if state["error"] or not state["port"]:
        raise RuntimeError("local server failed: %s" % (state["error"] or "no port"))
    return state["port"], runner, loop


def main():
    ctx = DesktopContext(DATA_DIR)
    app = create_app(ctx)
    port, runner, loop = _make_loopback_server(app)
    url = "http://127.0.0.1:%d/?t=%s" % (port, ctx.api_token)
    print("[Lysmor] UI:", url, flush=True)

    try:
        import webview  # type: ignore
    except Exception:
        print("[Lysmor] pywebview 未安装；开发模式用浏览器打开（正式包会带桌面壳）。", flush=True)
        print("[Lysmor] 安装: python -m pip install pywebview", flush=True)
        if os.environ.get("LYSMOR_NO_BROWSER") != "1":
            webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        return

    window = webview.create_window(
        "Lysmor",
        url=url,
        width=1280,
        height=860,
        min_size=(900, 700),
        fullscreen=True,
        on_top=True,
        background_color="#08090d",
        text_select=False,
    )
    try:
        webview.start()
    finally:
        try:
            loop.call_soon_threadsafe(loop.stop)
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    main()
