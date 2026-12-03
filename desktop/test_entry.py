# -*- coding: utf-8 -*-
"""Isolated test build: always starts with a fresh, separate local profile.

Run this exe to test the first-run flow from registration without touching the
normal Lysmor account/data.
"""
from __future__ import annotations

import os
import sys


def _test_data_dir() -> str:
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(root, "LysmorTest")


os.environ["LYSMOR_DATA_DIR"] = _test_data_dir()
os.makedirs(os.environ["LYSMOR_DATA_DIR"], exist_ok=True)
print("[LysmorTest] data:", os.environ["LYSMOR_DATA_DIR"], flush=True)

from app import main  # noqa: E402

if __name__ == "__main__":
    main()
