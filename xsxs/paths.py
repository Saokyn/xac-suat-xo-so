"""Đường dẫn dữ liệu — chạy được trên Linux, Windows, và khi đóng gói PyInstaller.

Cơ sở dữ liệu lúc chạy: %LOCALAPPDATA%\\XSXS\\xsxs.db trên Windows,
  ~/.local/share/XSXS/xsxs.db trên Linux.
Lần đầu mở app, nếu chưa có file này thì sao chép từ bộ seed đi kèm mã nguồn
  (data/xsxs-seed.db, cạnh ứng dụng / trong runtime).
Có thể ghi đè bằng biến môi trường XSXS_DB.

Bố cục bản cài 1.1+:
  %LOCALAPPDATA%\\Programs\\XSXS\\
    XSXS.exe                 — launcher nhỏ, ổn định
    runtime_version.txt      — phiên bản runtime (Python + Qt + numpy)
    app/xsxs.zip             — mã nguồn app (vá nhỏ chỉ thay file này)
    _internal/               — runtime đóng băng (không thay khi vá nhỏ)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "XSXS"


def _meipass() -> Path | None:
    return Path(sys._MEIPASS) if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS") else None


def install_root() -> Path:
    """Thư mục chứa XSXS.exe (bản đóng gói) hoặc thư mục mã nguồn (khi chạy file)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def project_root() -> Path:
    """Thư mục mã nguồn (khi chạy từ file) hoặc thư mục chứa exe (khi đóng gói)."""
    return install_root()


def app_dir() -> Path:
    return install_root() / "app"


def app_zip_path() -> Path:
    return app_dir() / "xsxs.zip"


def runtime_version_path() -> Path:
    return install_root() / "runtime_version.txt"


def read_runtime_version() -> str:
    """Phiên bản runtime đã cài. Bản 1.0 không có file này thì trả về '1.0'."""
    p = runtime_version_path()
    try:
        text = p.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        if text:
            return text
    except OSError:
        pass
    if getattr(sys, "frozen", False):
        return "1.0"
    # chạy từ mã nguồn: runtime = môi trường dev, dùng MIN_RUNTIME của bản app
    try:
        from xsxs import MIN_RUNTIME, VERSION
        return MIN_RUNTIME or VERSION
    except Exception:
        return "1.1"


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
