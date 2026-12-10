# -*- coding: utf-8 -*-
"""静态文件路径安全边界。

所有把 URL 路径映射到本地文件的 handler 都应经过这里：
- 拒绝绝对路径、``..``、跨盘符；
- 允许 root 内的真实文件；
- 返回 realpath，避免 symlink 逃逸。
"""
from __future__ import annotations

import os


class StaticPathError(ValueError):
    pass


def safe_join(root: str, rel: str) -> str:
    """Join ``rel`` under ``root`` and reject anything outside it.

    The function is intentionally read-only; callers decide status codes.
    """
    root_real = os.path.realpath(os.path.abspath(root))
    raw = str(rel or "").replace("\\", "/").lstrip("/")
    target = os.path.realpath(os.path.abspath(os.path.join(root_real, raw)))
    try:
        common = os.path.commonpath((root_real, target))
    except ValueError as exc:
        raise StaticPathError("path is on another drive") from exc
    if os.path.normcase(common) != os.path.normcase(root_real):
        raise StaticPathError("path escapes static root")
    return target


def safe_file(root: str, rel: str) -> str:
    target = safe_join(root, rel)
    if not os.path.isfile(target):
        raise FileNotFoundError(target)
    return target
