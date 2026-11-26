"""Nguồn dự phòng: vietvudanh/vietlott-data (power645.jsonl). Bắt đầu từ kỳ 00198."""
from __future__ import annotations

import json

from xsxs.fetchers.httputil import FetchError, http_get
from xsxs.validate import ValidationError, validate_draw

JSONL_URL = "https://raw.githubusercontent.com/vietvudanh/vietlott-data/main/data/power645.jsonl"
SOURCE = "github:vietvudanh/vietlott-data"


def fetch_github_jsonl() -> dict:
    try:
        status, body, _ = http_get(JSONL_URL)
    except FetchError as e:
        return {"ok": False, "source": SOURCE, "draws": [], "error": str(e), "note": None}
    draws = []
    errors = 0
    try:
        text = body.decode("utf-8")
        for line in text.splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            try:
                v = validate_draw(obj["id"], obj["date"], obj["result"])
            except (ValidationError, KeyError):
                errors += 1
                continue
            draws.append(
                {
                    "draw_id": v["draw_id"],
                    "draw_date": v["draw_date"],
                    "numbers": v["numbers"],
                    "jackpot": None,
                    "source": SOURCE,
                }
            )
    except Exception as e:
        return {"ok": False, "source": SOURCE, "draws": [], "error": f"Lỗi đọc JSONL: {e}", "note": None}
    note = f"Đã đọc {len(draws)} kỳ từ JSONL (thường bắt đầu từ 00198)."
    if errors:
        note += f" Bỏ {errors} dòng không hợp lệ."
    return {"ok": True, "source": SOURCE, "draws": draws, "error": None, "note": note}
