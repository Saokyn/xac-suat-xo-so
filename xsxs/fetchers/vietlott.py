"""Thử trang chính thức vietlott.vn.

Chưa kiểm chứng được parser trên máy khảo sát (Cloudflare 403 từ IP ngoài VN).
Mọi lỗi được bắt và trả về thông báo, không làm sập app.
"""
from __future__ import annotations

import re

from xsxs.fetchers.httputil import FetchError, http_get, http_post_form
from xsxs.validate import ValidationError, validate_draw

RESULTS_URL = "https://vietlott.vn/vi/trung-thuong/ket-qua-trung-thuong/mega-6-45"
AJAX_URL = "https://vietlott.vn/Ajax/PrevNextResultGameMega645"


def fetch_vietlott(after_id: str | None = None) -> dict:
    """Trả về {ok, source, draws, error, note}."""
    source = "vietlott.vn"
    try:
        status, body, final = http_get(RESULTS_URL)
    except FetchError as e:
        return {
            "ok": False,
            "source": source,
            "draws": [],
            "error": str(e),
            "note": "Trang chính thức có thể bị Cloudflare chặn từ một số mạng. Sẽ thử nguồn dự phòng.",
        }
    text = body.decode("utf-8", "replace")
    if "Just a moment" in text or "cf-mitigated" in text or "challenge-platform" in text:
        return {
            "ok": False,
            "source": source,
            "draws": [],
            "error": "Cloudflare chặn truy cập (trang challenge).",
            "note": "Parser HTML/AJAX chưa chạy được vì không vào được trang.",
        }
    try:
        draws = _parse_results_html(text)
    except Exception as e:
        return {
            "ok": False,
            "source": source,
            "draws": [],
            "error": f"Lỗi parser HTML (chưa kiểm chứng trên môi trường này): {e}",
            "note": "Cấu trúc trang có thể đã đổi, hoặc HTML khác với giả định.",
        }
    return {
        "ok": True,
        "source": source,
        "draws": draws,
        "error": None,
        "note": f"Đã đọc {len(draws)} kỳ từ HTML trang kết quả.",
    }


def _parse_results_html(html: str) -> list[dict]:
    """Parser giả định theo khảo sát cũ: số kỳ, ngày, 6 số trên trang kết quả.

    Chưa được xác nhận bằng HTML thật (vietlott.vn chặn máy khảo sát).
    """
    draws: list[dict] = []
    # Kỳ dạng 00001 / #01593
    # Ngày dd/mm/yyyy
    # 6 số 1-45
    # Các class phổ biến từng thấy trên trang Vietlott / bản ghi Ajax HTML.
    blocks = re.findall(
        r'(?:kỳ|ky|draw)[^0-9]{0,40}(\d{4,5}).{0,400}?(\d{2}/\d{2}/\d{4})',
        html,
        flags=re.I | re.S,
    )
    # Also try balls
    ball_groups = re.findall(
        r'(?:class="[^"]*(?:ball|number|result)[^"]*">\s*)((?:\d{1,2}\s*){6})',
        html,
        flags=re.I,
    )
    # Conservative: if we cannot find a clear block, raise so caller reports failure
    # Try a looser combined search
    combined = re.findall(
        r'(\d{5}).{0,200}?(\d{2}/\d{2}/\d{4}).{0,400}?((?:\b\d{1,2}\b[^\d]{1,20}){5}\b\d{1,2}\b)',
        html,
        flags=re.S,
    )
    for did, day, nums in combined:
        try:
            v = validate_draw(did, day, nums)
        except ValidationError:
            continue
        draws.append(
            {
                "draw_id": v["draw_id"],
                "draw_date": v["draw_date"],
                "numbers": v["numbers"],
                "jackpot": None,
                "source": "vietlott.vn",
            }
        )
    # unique by id, keep first
    seen = set()
    out = []
    for d in draws:
        if d["draw_id"] in seen:
            continue
        seen.add(d["draw_id"])
        out.append(d)
    if not out:
        raise RuntimeError("Không trích được kỳ nào từ HTML vietlott.vn.")
    return out


def try_ajax_prev(game_id, draw_id, day_prize) -> bytes | None:
    """Gọi endpoint Ajax đã khảo sát. Có thể 403. Trả raw hoặc None."""
    try:
        status, body = http_post_form(
            AJAX_URL,
            {"gameId": game_id, "drawId": draw_id, "dayPrize": day_prize, "type": 0},
        )
        return body
    except FetchError:
        return None
