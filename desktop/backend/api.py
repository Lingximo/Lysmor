# -*- coding: utf-8 -*-
"""Local HTTP API for the Lysmor desktop shell."""
from __future__ import annotations

import os
import time
import webbrowser
from pathlib import Path

from aiohttp import web

from . import chat, checker, live, services
from .config import get_deepseek_key, load_config, save_config, set_deepseek_key

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
OFFICIAL_LINKS = {
    "deepseek_keys": "https://platform.deepseek.com/api_keys",
    "watt": "https://steampp.net/",
    "astrbot": "https://github.com/AstrBotDevs/AstrBot",
    "license": "https://www.gnu.org/licenses/agpl-3.0.html",
}


def _json(data, status=200):
    return web.json_response(data, status=status, headers={"Cache-Control": "no-store"})


def _safe_config():
    c = load_config()
    try:
        configured = bool(get_deepseek_key())
    except Exception:  # noqa: BLE001
        configured = False
    return {
        "deepseek_configured": configured,
        "api_base": c.get("api_base") or "https://api.deepseek.com",
        "astrbot_url": c.get("astrbot_url") or "http://127.0.0.1:15769",
    }


def create_app(ctx) -> web.Application:
    app = web.Application(client_max_size=2 * 1024 * 1024)

    @web.middleware
    async def token_middleware(request, handler):
        if request.path.startswith("/api/"):
            token = request.headers.get("X-Lysmor-Token") or request.query.get("t")
            if token != ctx.api_token:
                return _json({"ok": False, "error": "invalid_local_token"}, 403)
            # 本机 CSRF 边界：带 Origin 的写请求必须来自本应用的 127.0.0.1 页面。
            # curl/本机 CLI 不带 Origin 时仍要求 token；浏览器跨站请求会带 Origin。
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                origin = request.headers.get("Origin")
                if origin:
                    allowed = {"http://" + request.host, "https://" + request.host}
                    if origin not in allowed:
                        return _json({"ok": False, "error": "invalid_origin"}, 403)
        return await handler(request)

    app.middlewares.append(token_middleware)

    async def state(request):
        user = ctx.auth.current_user()
        return _json({
            "ok": True,
            "authenticated": bool(user),
            "user": user,
            "has_account": ctx.auth.has_account(),
            "needs_consent": bool(user) and not ctx.consent.is_accepted(user.get("username", "")),
            "consent": ctx.consent.status(user.get("username", "")) if user else None,
            "checks": ctx.checks,
            "config": _safe_config(),
            "hub_url": services.pick_hub_url(),
            "links": OFFICIAL_LINKS,
        })

    async def auth_register(request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        res = ctx.auth.register(str(body.get("username") or ""), str(body.get("password") or ""))
        if res.get("ok"):
            # 注册成功即建立本机会话/自动登录；注册本身不创建 session。
            logged = ctx.auth.login(
                str(body.get("username") or ""), str(body.get("password") or ""))
            if logged.get("ok"):
                res = logged
            ctx.user = res.get("user")
            ctx.auth.set_auto_login(True)
        return _json(res, 200 if res.get("ok") else 400)

    async def auth_login(request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        res = ctx.auth.login(str(body.get("username") or ""), str(body.get("password") or ""))
        if res.get("ok"):
            ctx.user = res.get("user")
        return _json(res, 200 if res.get("ok") else 400)

    async def auth_logout(request):
        ctx.auth.logout()
        ctx.user = None
        return _json({"ok": True})

    async def settings_get(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        auto = True
        try:
            auto = bool(ctx.auth.auto_login_enabled())
        except Exception:  # noqa: BLE001
            auto = bool(getattr(ctx.auth, "_auto_login_enabled", lambda: True)())
        return _json({
            "ok": True,
            "username": user.get("username", ""),
            "auto_login": auto,
            "data_dir": ctx.data_dir,
            "version": "0.5.5",
        })

    async def services_get(request):
        # 只读探测本机服务；不启动、不重启、不修改任何服务。
        return _json(services.check_services())

    async def live_get(request):
        # 真实模块的只读适配；固定本机 URL，不接受任意地址。
        kind = str(request.match_info.get("kind") or "")
        try:
            if kind == "life":
                data = live.life()
            elif kind == "status":
                data = live.status()
            elif kind == "gallery":
                data = live.gallery()
            elif kind == "video":
                data = live.video_state()
            else:
                return _json({"ok": False, "error": "unknown_module"}, 404)
            return _json(data)
        except Exception as exc:  # noqa: BLE001
            return _json({
                "ok": False,
                "error": "local_service_unavailable",
                "detail": str(exc)[:160],
            }, 503)

    async def settings_set(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        if not isinstance(body.get("auto_login"), bool):
            return _json({"ok": False, "error": "auto_login_required"}, 400)
        try:
            ctx.auth.set_auto_login(body["auto_login"])
            return _json({"ok": True, "auto_login": body["auto_login"]})
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": str(exc)[:120]}, 500)

    async def change_password(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        res = ctx.auth.change_password(
            str(body.get("old") or ""), str(body.get("new") or ""))
        if res.get("ok"):
            # 改密后当前会话应失效，回到登录页。
            ctx.user = None
        return _json(res, 200 if res.get("ok") else 400)

    async def consent(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        accepted = bool(body.get("accepted"))
        status = ctx.consent.set_accepted(user.get("username", ""), accepted)
        return _json({"ok": True, "accepted": accepted, "consent": status})

    async def chat_send(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        if not ctx.consent.is_accepted(user.get("username", "")):
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        text = str(body.get("text") or "").strip()
        if not text:
            return _json({"ok": False, "error": "empty_message"}, 400)
        if len(text) > 4000:
            return _json({"ok": False, "error": "message_too_long"}, 400)

        resp = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
            },
        )
        await resp.prepare(request)
        try:
            async for line in chat.stream_chat(text):
                await resp.write(line)
        except Exception as exc:  # noqa: BLE001
            await resp.write((json.dumps({"error": str(exc)[:120]}, ensure_ascii=False) + "\n").encode("utf-8"))
        finally:
            await resp.write_eof()
        return resp

    async def deepseek(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        if not ctx.consent.is_accepted(user.get("username", "")):
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        key = str(body.get("key") or "").strip()
        base = str(body.get("base_url") or "https://api.deepseek.com").strip().rstrip("/")
        if not key:
            return _json({"ok": False, "detail": "请填写 DeepSeek API Key"}, 400)
        c = load_config()
        c["api_base"] = base
        save_config(c)
        set_deepseek_key(key)
        result = checker.test_deepseek(key, base)
        c = load_config()  # set_deepseek_key() 会把 backend_mode 切到 own
        ctx.checks = checker.check_all(
            account_ok=True, consent_ok=True, astrbot_url=c.get("astrbot_url"), backend_mode=c.get("backend_mode"))
        return _json({"ok": bool(result.get("ok")), "detail": result.get("detail") or "",
                      "checks": ctx.checks})

    async def component(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        c = load_config()
        if body.get("astrbot_url"):
            c["astrbot_url"] = str(body.get("astrbot_url")).strip()[:300]
        save_config(c)
        ctx.checks = checker.check_all(
            account_ok=True, consent_ok=True, astrbot_url=c.get("astrbot_url"), backend_mode=c.get("backend_mode"))
        return _json({"ok": True, "checks": ctx.checks})

    async def check(request):
        user = ctx.auth.current_user()
        ok = bool(user)
        consent_ok = bool(user) and ctx.consent.is_accepted(user.get("username", ""))
        c = load_config()
        ctx.checks = checker.check_all(
            account_ok=ok, consent_ok=consent_ok,
            astrbot_url=c.get("astrbot_url"), backend_mode=c.get("backend_mode"))
        return _json({"ok": True, "checks": ctx.checks})

    async def enter(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        if not ctx.checks.get("ready"):
            return _json({"ok": False, "error": "checks_not_ready"}, 409)
        return _json({"ok": True, "welcome": "WELCOME TO LYSMOR"})

    async def open_link(request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        name = str(body.get("name") or "")
        url = OFFICIAL_LINKS.get(name)
        if not url:
            return _json({"ok": False, "error": "unknown_link"}, 400)
        try:
            webbrowser.open(url)
            return _json({"ok": True, "url": url})
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": str(exc)[:120]}, 500)

    async def index(request):
        return web.FileResponse(UI_DIR / "index.html", headers={"Cache-Control": "no-store"})

    async def static_file(request):
        name = os.path.basename(request.path)
        if name not in ("app.css", "app.js", "icon.png", "boot.mp4"):
            raise web.HTTPNotFound()
        return web.FileResponse(UI_DIR / name)

    app.router.add_get("/", index)
    app.router.add_get("/app.css", static_file)
    app.router.add_get("/app.js", static_file)
    app.router.add_get("/icon.png", static_file)
    app.router.add_get("/boot.mp4", static_file)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/auth/register", auth_register)
    app.router.add_post("/api/auth/login", auth_login)
    app.router.add_post("/api/auth/logout", auth_logout)
    app.router.add_post("/api/auth/change-password", change_password)
    app.router.add_get("/api/settings", settings_get)
    app.router.add_post("/api/settings", settings_set)
    app.router.add_get("/api/services", services_get)
    app.router.add_get("/api/live/{kind}", live_get)
    app.router.add_post("/api/chat/send", chat_send)
    app.router.add_post("/api/consent", consent)
    app.router.add_post("/api/deepseek", deepseek)
    app.router.add_post("/api/component", component)
    app.router.add_post("/api/check", check)
    app.router.add_post("/api/enter", enter)
    app.router.add_post("/api/open", open_link)
    return app













