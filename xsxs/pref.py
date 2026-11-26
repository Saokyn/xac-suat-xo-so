"""Cài đặt cục bộ (cập nhật phần mềm, v.v.) — lưu ở thư mục dữ liệu người dùng, không nằm trong bộ cài."""
from __future__ import annotations

import json
from pathlib import Path

from xsxs.paths import user_data_dir

def settings_path() -> Path:
    return user_data_dir() / "settings.json"


def load() -> dict:
    p = settings_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save(data: dict) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
