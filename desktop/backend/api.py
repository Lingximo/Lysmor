# -*- coding: utf-8 -*-
"""Local HTTP API for the Lysmor desktop shell."""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import webbrowser
from pathlib import Path

from aiohttp import web

from . import chat, checker, fish_discover, fish_onboarding, live, services
from .config import get_deepseek_key, load_config, save_config, set_deepseek_key

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
OFFICIAL_LINKS = {
    "deepseek_keys": "https://platform.deepseek.com/api_keys",
    "watt": "https://steampp.net/",
    "license": "https://www.gnu.org/licenses/agpl-3.0.html",
}


def _json(data, status=200):
    return web.json_response(data, status=status, headers={"Cache-Control": "no-store"})


def _sync_fullstack_llm(api_base: str, key: str) -> None:
    """把桌面配置同步到 fullstack 的 webchat 配置（仅本机私有文件）。"""
    root = (os.environ.get("LYSMOR_FULLSTACK_ROOT") or "").strip()
    if not root:
        return
    path = os.path.join(root, "config.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        llm = cfg.get("llm")
        if not isinstance(llm, dict):
            llm = {}
        llm["api_key"] = str(key or "")
        llm["base_url"] = str(api_base or "https://api.deepseek.com").rstrip("/")
        llm.setdefault("model", "deepseek-chat")
        cfg["llm"] = llm
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def _safe_config():
    c = load_config()
    try:
        configured = bool(get_deepseek_key())
    except Exception:  # noqa: BLE001
        configured = False
    return {
        "deepseek_configured": configured,
        "api_base": c.get("api_base") or "https://api.deepseek.com",
    }


def _onboarding_status(ctx):
    root = os.path.join(ctx.data_dir, "fish_runtime")
    identity = os.path.join(root, "state", "persona", "identity.txt")
    anchor = os.path.join(root, "state", "persona", "identity_anchor.txt")
    initialized = os.path.isfile(identity) or os.path.isfile(anchor)
    skipped = os.path.isfile(os.path.join(ctx.data_dir, "onboarding_skip.json"))
    bound = False
    bound_root = ""
    binding_path = os.path.join(ctx.data_dir, "fish_binding.json")
    try:
        with open(binding_path, encoding="utf-8") as f:
            binding = json.load(f)
        if isinstance(binding, dict) and binding.get("mode") == "external":
            bound = True
            bound_root = str(binding.get("root") or "")
            initialized = True
    except Exception:  # noqa: BLE001
        pass
    return {"initialized": bool(initialized), "skipped": bool(skipped),
            "bound": bool(bound), "bound_root": bound_root, "data_root": root}


_QUIT_CALLBACK = None


def set_quit_callback(fn) -> None:
    global _QUIT_CALLBACK
    _QUIT_CALLBACK = fn


def create_app(ctx, retry_fullstack=None) -> web.Application:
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
            "onboarding": _onboarding_status(ctx),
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
            "version": "0.7.3",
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
        image_b64 = str(body.get("image_b64") or "").strip()
        if not text and not image_b64:
            return _json({"ok": False, "error": "empty_message"}, 400)
        if len(image_b64) > 12 * 1024 * 1024:
            return _json({"ok": False, "error": "image_too_large"}, 400)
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
            async for line in chat.stream_chat(text, image_b64=image_b64):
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
        _sync_fullstack_llm(base, key)
        result = checker.test_deepseek(key, base)
        c = load_config()  # set_deepseek_key() 会把 backend_mode 切到 own
        ctx.checks = checker.check_all(
            account_ok=True, consent_ok=True, backend_mode=c.get("backend_mode"))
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
        save_config(c)
        ctx.checks = checker.check_all(
            account_ok=True, consent_ok=True, backend_mode=c.get("backend_mode"))
        return _json({"ok": True, "checks": ctx.checks})

    async def check(request):
        user = ctx.auth.current_user()
        ok = bool(user)
        consent_ok = bool(user) and ctx.consent.is_accepted(user.get("username", ""))
        # 修复页的“重新检查”同时尝试重启 fullstack。
        if os.environ.get("LYSMOR_REQUIRE_FULLSTACK") == "1" and retry_fullstack is not None:
            try:
                retry_fullstack()
            except Exception:  # noqa: BLE001
                pass
        c = load_config()
        ctx.checks = checker.check_all(
            account_ok=ok, consent_ok=consent_ok,
            backend_mode=c.get("backend_mode"))
        return _json({"ok": True, "checks": ctx.checks})

    async def enter(request):
        user = ctx.auth.current_user()
        if not user:
            return _json({"ok": False, "error": "login_required"}, 401)
        if not ctx.checks.get("ready"):
            return _json({"ok": False, "error": "checks_not_ready"}, 409)
        return _json({"ok": True, "welcome": "WELCOME TO LYSMOR"})

    async def quit_app(request):
        if _QUIT_CALLBACK is None:
            return _json({"ok": False, "error": "quit_unavailable"}, 503)
        threading.Timer(0.3, _QUIT_CALLBACK).start()
        return _json({"ok": True})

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

    async def onboarding_get(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        return _json({"ok": True, **_onboarding_status(ctx)})

    async def onboarding_preview(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        mode = str(body.get("mode") or "")
        try:
            if mode == "fresh":
                fields = body.get("fields") if isinstance(body.get("fields"), dict) else {}
                key = get_deepseek_key()
                if not key:
                    return _json({"ok": False, "error": "api_key_missing"}, 400)
                cfg = load_config()
                cfg_path = os.path.join(ctx.data_dir, "onboarding_llm_config.json")
                with open(cfg_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "provider": [{"id": "user-api", "provider_source_id": "user-source",
                                      "model": str(cfg.get("model") or "deepseek-chat")}],
                        "provider_sources": [{"id": "user-source",
                                              "api_base": str(cfg.get("api_base") or "https://api.deepseek.com").rstrip("/") + "/v1",
                                              "key": [key]}],
                    }, f, ensure_ascii=False)
                try:
                    rep = await asyncio.to_thread(fish_onboarding.preview_fresh, fields, cfg_path)
                finally:
                    try:
                        os.remove(cfg_path)
                    except OSError:
                        pass
                return _json(rep, 200 if rep.get("ok") else 400)
            if mode == "existing":
                staging = os.path.join(ctx.data_dir, "onboarding", "staging")
                rep = fish_onboarding.preview_existing(staging, ctx.data_dir)
                return _json(rep, 200 if rep.get("ok") else 400)
            return _json({"ok": False, "error": "bad_mode"}, 400)
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": "preview_failed", "detail": str(exc)[:200]}, 500)

    async def onboarding_skip(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            path = os.path.join(ctx.data_dir, "onboarding_skip.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"skipped": True, "at": time.time()}, f, ensure_ascii=False)
            return _json({"ok": True, "skipped": True, **_onboarding_status(ctx)})
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": str(exc)[:200]}, 500)

    async def onboarding_discover(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            rep = await asyncio.to_thread(fish_discover.discover)
            return _json(rep)
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": str(exc)[:200]}, 500)

    async def onboarding_stage_candidate(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        path = str(body.get("path") or "")
        password = str(body.get("password") or "")
        try:
            rep = await asyncio.to_thread(fish_onboarding.stage_candidate, ctx.data_dir, path, password)
            return _json(rep, 200 if rep.get("ok") else 400)
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": str(exc)[:200]}, 500)

    async def onboarding_export_encrypted(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        password = str(body.get("password") or "")
        try:
            rep = await asyncio.to_thread(fish_onboarding.export_encrypted, ctx.data_dir, password)
            return _json(rep, 200 if rep.get("ok") else 400)
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": str(exc)[:200]}, 500)

    async def onboarding_import_encrypted(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        password = str(body.get("password") or "")
        enc_path = os.path.abspath(str(body.get("enc_path") or ""))
        allowed = os.path.abspath(os.path.join(ctx.data_dir, "onboarding")) + os.sep
        if not enc_path.startswith(allowed) or not os.path.isfile(enc_path):
            return _json({"ok": False, "error": "enc_path_must_be_under_onboarding"}, 400)
        try:
            rep = await asyncio.to_thread(fish_onboarding.import_encrypted, ctx.data_dir, enc_path, password)
            return _json(rep, 200 if rep.get("ok") else 400)
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": str(exc)[:200]}, 500)

    async def onboarding_commit(request):
        if not ctx.consent_ok():
            return _json({"ok": False, "error": "consent_required"}, 403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        mode = str(body.get("mode") or "")
        if not bool(body.get("confirm")):
            return _json({"ok": False, "error": "confirmation_required"}, 400)
        try:
            if mode == "fresh":
                seed = body.get("seed")
                if not isinstance(seed, dict):
                    return _json({"ok": False, "error": "seed_required"}, 400)
                rep = fish_onboarding.commit_fresh(seed, ctx.data_dir, confirm=True)
            elif mode == "existing":
                staging = os.path.join(ctx.data_dir, "onboarding", "staging")
                rep = fish_onboarding.commit_existing(staging, ctx.data_dir, confirm=True)
            else:
                return _json({"ok": False, "error": "bad_mode"}, 400)
            return _json(rep, 200 if rep.get("ok") else 400)
        except Exception as exc:  # noqa: BLE001
            return _json({"ok": False, "error": "commit_failed", "detail": str(exc)[:200]}, 500)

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
    app.router.add_post("/api/quit", quit_app)
    app.router.add_get("/api/onboarding", onboarding_get)
    app.router.add_post("/api/onboarding/preview", onboarding_preview)
    app.router.add_post("/api/onboarding/commit", onboarding_commit)
    app.router.add_post("/api/onboarding/import-encrypted", onboarding_import_encrypted)
    app.router.add_post("/api/onboarding/skip", onboarding_skip)
    app.router.add_post("/api/onboarding/export-encrypted", onboarding_export_encrypted)
    app.router.add_get("/api/onboarding/discover", onboarding_discover)
    app.router.add_post("/api/onboarding/stage-candidate", onboarding_stage_candidate)
    app.router.add_post("/api/open", open_link)
    return app













