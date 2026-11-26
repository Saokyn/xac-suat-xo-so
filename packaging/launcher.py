# -*- coding: utf-8 -*-
"""Launcher ổn định: nạp app/xsxs.zip (hoặc app/) rồi gọi xsxs.app:main.

Runtime (Python, Qt, numpy) nằm trong thư mục đóng gói PyInstaller (_internal).
Vá nhỏ chỉ thay app/xsxs.zip, không đụng runtime.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path


def install_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def prepare_sys_path() -> Path | None:
    root = install_dir()
    z = root / "app" / "xsxs.zip"
    appdir = root / "app"
    if z.is_file():
        sys.path.insert(0, str(z))
        return z
    if (appdir / "xsxs").is_dir():
        sys.path.insert(0, str(appdir))
        return appdir
    # chạy từ mã nguồn
    sys.path.insert(0, str(root))
    return None


def main() -> int:
    # import runtime deps so frozen exe always has them (PyInstaller follows this)
    try:
        import runtime_imports  # noqa: F401
    except Exception:
        pass
    prepare_sys_path()
    mod = importlib.import_module("xsxs.app")
    return int(mod.main() or 0)


if __name__ == "__main__":
    raise SystemExit(main())
