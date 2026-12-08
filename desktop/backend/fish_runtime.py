# -*- coding: utf-8 -*-
"""Start the bundled fish_runtime inside the desktop app process.

The runtime code is pure Python and ships next to Lysmor.exe under
``runtime/fish_runtime``. Keeping it in-process avoids requiring a second
Python executable in the installer.
"""
from __future__ import annotations

import importlib
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

_started = False
_lock = threading.Lock()
_log = None


def _runtime_code() -> Path | None:
    exe_dir = Path(sys.executable).resolve().parent
    here = Path(__file__).resolve().parent
    candidates = [
        exe_dir / "runtime" / "fish_runtime",
        exe_dir.parent / "runtime" / "fish_runtime",
        here.parent / "runtime" / "fish_runtime",
        here.parent.parent / "runtime" / "fish_runtime",
    ]
    for p in candidates:
        if (p / "lifekernel" / "standalone_webchat.py").is_file():
            return p
    return None


def _health(port: int, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/health" % port, timeout=timeout) as r:
            return int(r.status) == 200
    except Exception:
        return False


def start(data_dir: str, port: int | None = None, logger=None) -> bool:
    """Start fish_runtime webchat in a daemon thread. Returns True if healthy."""
    global _started, _log
    _log = logger
    with _lock:
        if _started:
            return True
        code = _runtime_code()
        if code is None:
            if _log:
                _log.warning("fish_runtime code not found; skipping")
            return False
        port = int(port or os.environ.get("LYSMOR_FISH_PORT") or 8788)
        data_root = os.path.join(data_dir, "fish_runtime")
        os.makedirs(os.path.join(data_root, "lifekernel", "state"), exist_ok=True)
        os.makedirs(os.path.join(data_root, "state", "persona"), exist_ok=True)
        os.makedirs(os.path.join(data_root, "livingmemory"), exist_ok=True)
        os.environ["FISH_ROOT"] = data_root
        os.environ["FISH_LLM_CONFIG"] = os.path.join(data_root, "llm_config.json")
        os.environ["FISH_STANDALONE_PORT"] = str(port)
        code_str = str(code)
        if code_str not in sys.path:
            sys.path.insert(0, os.path.join(code_str, "lifekernel"))
            sys.path.insert(0, code_str)
        try:
            mod = importlib.import_module("standalone_webchat")
            # Module constants were evaluated at import; make this process use
            # the requested port and data root even if another caller imported it.
            mod.ROOT = data_root
            mod.PORT = port
            mod.STORE = os.path.join(data_root, "lifekernel", "state", "standalone_chat.db")
            mod.MEMDB = os.path.join(data_root, "livingmemory", "livingmemory.db")
            mod.PERSONA_DB = os.path.join(data_root, "lifekernel", "state", "persona.db")
            mod.PERSONA_ID_FILE = os.path.join(data_root, "lifekernel", "state", "persona_id.txt")
            mod.KERNEL_QUEUE = os.path.join(data_root, "lifekernel", "out", "mood_event_queue.jsonl")
            mod.REMINDERS_FILE = os.path.join(data_root, "lifekernel", "state", "standalone_reminders.json")
            mod.PROACTIVE_STATE = os.path.join(data_root, "lifekernel", "state", "standalone_proactive.json")
            threading.Thread(target=mod.main, name="fish-runtime-webchat", daemon=True).start()
            for _ in range(40):
                if _health(port):
                    _started = True
                    if _log:
                        _log.info("fish_runtime ready on 127.0.0.1:%d", port)
                    return True
                time.sleep(0.25)
        except Exception as exc:  # noqa: BLE001
            if _log:
                _log.exception("fish_runtime start failed: %s", exc)
            return False
    if _log:
        _log.warning("fish_runtime webchat did not become healthy")
    return False


def running() -> bool:
    return _started
