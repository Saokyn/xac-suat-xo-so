"""Đường dẫn dữ liệu — chạy được trên Linux, Windows, và khi đóng gói PyInstaller sau này.

Cơ sở dữ liệu lúc chạy: %LOCALAPPDATA%\\XSXS\\xsxs.db trên Windows,
  ~/.local/share/XSXS/xsxs.db trên Linux.
Lần đầu mở app, nếu chưa có file này thì sao chép từ bộ seed đi kèm mã nguồn
  (data/xsxs-seed.db, cạnh ứng dụng).
Có thể ghi đè bằng biến môi trường XSXS_DB.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "XSXS"


def _meipass() -> Path | None:
    return Path(sys._MEIPASS) if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS") else None


def project_root() -> Path:
    """Thư mục mã nguồn (khi chạy từ file) hoặc thư mục chứa exe (khi đóng gói)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def seed_db_path() -> Path:
    env = os.environ.get("XSXS_SEED_DB")
    if env:
        return Path(env)
    inside = _meipass()
    if inside is not None:
        cand = inside / "data" / "xsxs-seed.db"
        if cand.exists():
            return cand
    return project_root() / "data" / "xsxs-seed.db"


def user_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def runtime_db_path() -> Path:
    env = os.environ.get("XSXS_DB")
    if env:
        return Path(env)
    return user_data_dir() / "xsxs.db"
