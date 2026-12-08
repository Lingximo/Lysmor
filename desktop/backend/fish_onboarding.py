# -*- coding: utf-8 -*-
"""Backend bridge for first-run fish initialization.

Routes will call these functions; they do not start the runtime and never
touch the existing installed data unless the caller passes the target data dir.
"""
from __future__ import annotations

import importlib.util
import os
import sys

from . import fish_runtime


def _load(name: str, filename: str):
    code = fish_runtime._runtime_code()
    if code is None:
        raise RuntimeError("fish_runtime code not found")
    path = os.path.join(str(code), filename)
    if not os.path.isfile(path):
        path = os.path.join(os.path.dirname(str(code)), filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fish_seed():
    return _load("lysmor_fish_seed", "fish_seed.py")


def _fish_migrate():
    return _load("lysmor_fish_migrate", "fish_migrate.py")


def _fishpack():
    return _load("lysmor_fishpack", "fishpack.py")


def stage_candidate(data_dir: str, candidate: str, password: str = "") -> dict:
    """Stage a discovered fish root or .fishpack into onboarding/staging."""
    fp = _fishpack()
    import tempfile
    import shutil
    onboarding = os.path.join(data_dir, "onboarding")
    staging = os.path.join(onboarding, "staging")
    os.makedirs(onboarding, exist_ok=True)
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging, exist_ok=True)
    candidate = os.path.abspath(candidate)
    if not os.path.exists(candidate):
        return {"ok": False, "error": "candidate_not_found"}
    try:
        if os.path.isfile(candidate):
            low = candidate.lower()
            if low.endswith(".fishpack.enc"):
                if not password:
                    return {"ok": False, "error": "password_required"}
                tmp = os.path.join(onboarding, "discovered.fishpack")
                fp.decrypt_pack(candidate, tmp, password)
                rep = fp.import_pack(tmp, staging, force=True)
                os.remove(tmp)
                return {"ok": bool(rep.get("ok")), "stage": rep, "staging": staging}
            if low.endswith(".fishpack"):
                rep = fp.import_pack(candidate, staging, force=True)
                return {"ok": bool(rep.get("ok")), "stage": rep, "staging": staging}
            return {"ok": False, "error": "unsupported_file"}
        fd, tmp = tempfile.mkstemp(prefix="discovered_", suffix=".fishpack", dir=onboarding)
        os.close(fd)
        try:
            fp.export_pack(candidate, tmp)
            rep = fp.import_pack(tmp, staging, force=True)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return {"ok": bool(rep.get("ok")), "stage": rep, "staging": staging}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:200]}


def export_encrypted(data_dir: str, password: str) -> dict:
    """Export this user's fish_runtime as an encrypted .fishpack.enc."""
    fp = _fishpack()
    import tempfile
    src = os.path.join(data_dir, "fish_runtime")
    if not os.path.isdir(src):
        return {"ok": False, "error": "not_initialized"}
    onboarding = os.path.join(data_dir, "onboarding")
    os.makedirs(onboarding, exist_ok=True)
    out = os.path.join(onboarding, "user-sync.fishpack.enc")
    fd, tmp = tempfile.mkstemp(prefix="fishpack_", suffix=".fishpack", dir=onboarding)
    os.close(fd)
    try:
        rep = fp.export_pack(src, tmp)
        enc = fp.encrypt_pack(tmp, out, password)
        return {"ok": True, "export": rep, "encrypted": enc}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:200]}
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def import_encrypted(data_dir: str, enc_path: str, password: str) -> dict:
    """Decrypt a user .fishpack.enc and stage it for existing-fish migration."""
    fp = _fishpack()
    onboarding = os.path.join(data_dir, "onboarding")
    os.makedirs(onboarding, exist_ok=True)
    staging = os.path.join(onboarding, "staging")
    import shutil
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging, exist_ok=True)
    tmp_pack = os.path.join(onboarding, "import.fishpack")
    try:
        fp.decrypt_pack(enc_path, tmp_pack, password)
        rep = fp.import_pack(tmp_pack, staging, force=True)
        return {"ok": bool(rep.get("ok")), "import": rep, "staging": staging}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:200]}
    finally:
        try:
            os.remove(tmp_pack)
        except OSError:
            pass


def preview_fresh(fields: dict, config_path: str) -> dict:
    """Generate and validate a fresh seed; DO NOT write data."""
    seed = _fish_seed()
    data = seed.generate(fields or {}, config_path)
    report = seed.validate_seed(data)
    return {"ok": bool(report.get("ok")), "seed": data, "validate": report}


def commit_fresh(seed_data: dict, data_dir: str, confirm: bool = False) -> dict:
    """Write a validated seed into <data_dir>/fish_runtime after confirmation."""
    if not confirm:
        return {"ok": False, "error": "confirmation_required"}
    target = os.path.join(data_dir, "fish_runtime")
    seed = _fish_seed()
    return seed.write_seed(seed_data, target, confirm=True)


def preview_existing(staging_root: str, data_dir: str) -> dict:
    target = os.path.join(data_dir, "fish_runtime")
    return _fish_migrate().preview_migration(staging_root, target)


def commit_existing(staging_root: str, data_dir: str, confirm: bool = False) -> dict:
    if not confirm:
        return {"ok": False, "error": "confirmation_required"}
    target = os.path.join(data_dir, "fish_runtime")
    return _fish_migrate().commit_migration(staging_root, target, confirm=True)
