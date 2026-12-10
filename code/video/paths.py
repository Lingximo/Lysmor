# -*- coding: utf-8 -*-
"""Video 服务的数据根解析。

优先级：
  1. LYSMOR_DATA_DIR
  2. 仓库 data/
不再默认写死某个人的盘符目录。
"""
from __future__ import annotations

import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA_DIR = os.path.join(REPO_ROOT, "data")


def data_dir() -> str:
    configured = (os.environ.get("LYSMOR_DATA_DIR") or "").strip()
    return os.path.abspath(os.path.expanduser(configured or DEFAULT_DATA_DIR))


def data_path(*parts: str) -> str:
    return os.path.join(data_dir(), *parts)
