# -*- coding: utf-8 -*-
"""Minimal portable service supervisor for Lysmor fish_runtime.

Starts configured local services, polls their health endpoints, restarts dead
services, and exposes one aggregate health endpoint for the desktop Hub.

No private data handling. All paths are relative to the runtime root.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("FISH_SUPERVISOR_CONFIG") or os.path.join(ROOT, "supervisor.json")
STOP = threading.Event()
LOCK = threading.Lock()


def _load_config():
    with open(CONFIG_PATH, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise ValueError("supervisor.json must be an object")
    return cfg


def _health(url: str, timeout: float = 2.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return int(r.status) == 200
    except Exception:
        return False


class Service:
    def __init__(self, spec: dict):
        self.name = str(spec.get("name") or "service")
        self.script = str(spec.get("script") or "")
        self.args = [str(x) for x in (spec.get("args") or [])]
        self.port = int(spec.get("port") or 0)
        self.health_path = str(spec.get("health_path") or "/api/health")
        self.restart_delay = float(spec.get("restart_delay_seconds") or 3)
        self.env_extra = dict(spec.get("env") or {})
        self.proc = None
        self.started_at = 0.0
        self.restarts = 0
        self.last_error = ""
        self.health_misses = 0
        self.paused = False

    @property
    def health_url(self):
        return "http://127.0.0.1:%d%s" % (self.port, self.health_path)

    def start(self):
        self.paused = False
        if self.proc and self.proc.poll() is None:
            return
        env = os.environ.copy()
        env["FISH_ROOT"] = ROOT
        env["FISH_LLM_CONFIG"] = os.path.join(ROOT, "llm_config.json")
        for k, v in self.env_extra.items():
            env[str(k)] = str(v)
        script = self.script if os.path.isabs(self.script) else os.path.join(ROOT, self.script)
        if not os.path.isfile(script):
            self.last_error = "script missing: " + script
            return
        flags = 0
        if os.name == "nt":
            flags = 0x08000000  # CREATE_NO_WINDOW
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-X", "utf8", script] + self.args,
            cwd=os.path.dirname(script),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        self.started_at = time.time()
        self.last_error = ""

    def ensure(self):
        if self.paused:
            return
        if self.proc is None:
            self.start()
            return
        if self.proc.poll() is None:
            if _health(self.health_url):
                self.health_misses = 0
                return
            self.health_misses += 1
            if self.health_misses < 3:
                return
            self.last_error = "health check failed 3 times; restarting"
        else:
            self.last_error = "exited rc=%s" % self.proc.returncode
        self.restarts += 1
        self.health_misses = 0
        self.stop(pause=False)
        time.sleep(self.restart_delay)
        self.start()

    def stop(self, pause=True):
        if pause:
            self.paused = True
        p = self.proc
        self.proc = None
        if p and p.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=8)
                else:
                    p.terminate(); p.wait(timeout=5)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    def status(self):
        ok = _health(self.health_url) if self.port else False
        return {
            "name": self.name,
            "port": self.port,
            "running": bool(self.proc and self.proc.poll() is None),
            "health": bool(ok),
            "pid": self.proc.pid if self.proc and self.proc.poll() is None else None,
            "restarts": self.restarts,
            "last_error": self.last_error,
            "health_url": self.health_url,
        }


class State:
    def __init__(self):
        self.cfg = _load_config()
        self.control_port = int(self.cfg.get("control_port") or 8898)
        self.services = [Service(s) for s in self.cfg.get("services") or []]
        self.started_at = time.time()

    def snapshot(self):
        svc = [s.status() for s in self.services]
        return {
            "ok": all(s["health"] for s in svc) if svc else True,
            "mode": "fish_runtime_supervisor",
            "root": ROOT,
            "control_port": self.control_port,
            "started_at": self.started_at,
            "services": svc,
        }


STATE = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        action = {"start": "start", "stop": "stop", "restart": "restart"}.get(path.strip("/"))
        if not action:
            self._json(404, {"ok": False, "error": "not_found"})
            return
        with LOCK:
            for s in STATE.services:
                try:
                    if action in ("stop", "restart"):
                        s.stop(pause=(action == "stop"))
                    if action in ("start", "restart"):
                        s.start()
                except Exception as exc:  # noqa: BLE001
                    s.last_error = str(exc)[:200]
            time.sleep(0.5)
            snap = STATE.snapshot()
            self._json(200 if snap["ok"] else 207, snap)

    def do_GET(self):
        if self.path.split("?", 1)[0] in ("/health", "/api/health", "/api/status"):
            snap = STATE.snapshot()
            self._json(200 if snap["ok"] else 503, snap)
            return
        if self.path.split("?", 1)[0] == "/services":
            self._json(200, {"ok": True, "services": [s.status() for s in STATE.services]})
            return
        self._json(404, {"ok": False, "error": "not_found"})


def main():
    global STATE
    STATE = State()
    if not STATE.services:
        print("no services configured", file=sys.stderr)
        return 2
    for s in STATE.services:
        s.start()
    httpd = ThreadingHTTPServer(("127.0.0.1", STATE.control_port), Handler)
    httpd.daemon_threads = True

    def loop():
        while not STOP.is_set():
            for s in STATE.services:
                try:
                    s.ensure()
                except Exception as exc:  # noqa: BLE001
                    s.last_error = str(exc)[:200]
            STOP.wait(2.0)

    t = threading.Thread(target=loop, name="service-watch", daemon=True)
    t.start()
    try:
        print("fish_runtime supervisor on 127.0.0.1:%d" % STATE.control_port, flush=True)
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STOP.set()
        for s in STATE.services:
            s.stop()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
