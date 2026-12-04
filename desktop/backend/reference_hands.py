# -*- coding: utf-8 -*-
"""Bundled reference service for the Hub "Her Hands" panel.

This is a read-only demo endpoint, not a real input controller. It exists so a
fresh desktop install has a reachable 8010 service and the Hub page can show
the expected JSON shape instead of an empty column.

Real deployments should run the user's own service on 8010; this module skips
starting when the port is already occupied.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8010
_LOCK = threading.Lock()
_SERVER = None
_THREAD = None
_STATE = {
    "hands": [
        {"side": "left", "state": "reference", "note": "参考状态；接入自己的服务后替换"},
        {"side": "right", "state": "reference", "note": "参考状态；接入自己的服务后替换"},
    ],
    "updated": time.time(),
}


def _port_free(port: int) -> bool:
    s = socket.socket()
    s.settimeout(0.25)
    try:
        s.connect(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            return self._json({"ok": True, "reference": True})
        if path == "/running":
            return self._json({"running": False, "reference": True})
        if path == "/api/state":
            with _LOCK:
                return self._json({
                    "ok": True,
                    "reference": True,
                    "hands": [dict(h) for h in _STATE["hands"]],
                    "updated": _STATE["updated"],
                })
        if path in ("/", "/index.html"):
            body = (
                "<!doctype html><meta charset='utf-8'><title>Her Hands · Reference</title>"
                "<style>body{margin:0;background:#0b0d11;color:#e9e2d6;font:15px/1.8 "
                "'Segoe UI','Microsoft YaHei',sans-serif}main{max-width:720px;margin:0 auto;"
                "padding:56px 24px}h1{color:#e9c88a;font:600 28px/1.3 Georgia,serif}"
                "p{color:rgba(233,226,214,.6)}code{color:#e9c88a}.c{margin-top:18px;padding:18px;"
                "border:1px solid rgba(233,200,138,.2);border-radius:12px}</style><main>"
                "<h1>她的手 · 参考服务</h1><p>Lysmor 桌面内置的只读参考服务，端口 8010。</p>"
                "<div class='c'>它只返回示例 JSON，不执行键鼠操作。真实部署请启动你自己的服务，"
                "或运行源码中的 <code>services/hands</code>。</div></main>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        return self._json({"ok": False, "error": "not found"}, 404)


def start() -> bool:
    """Start only when 8010 is free; return True when this process serves it."""
    global _SERVER, _THREAD
    if not _port_free(PORT):
        return False
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
    except OSError:
        return False
    thread = threading.Thread(target=server.serve_forever, name="lysmor-reference-hands", daemon=True)
    thread.start()
    _SERVER, _THREAD = server, thread
    return True


def stop() -> None:
    global _SERVER, _THREAD
    server = _SERVER
    _SERVER = None
    _THREAD = None
    if server is not None:
        try:
            server.shutdown()
            server.server_close()
        except Exception:  # noqa: BLE001
            pass
