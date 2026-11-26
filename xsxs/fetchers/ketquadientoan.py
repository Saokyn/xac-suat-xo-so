"""Nguồn dự phòng: ketquadientoan.com — có lịch sử từ 20/07/2016, có jackpot."""
from __future__ import annotations

import re
from datetime import date, timedelta

from xsxs.fetchers.httputil import FetchError, http_get
from xsxs.validate import ValidationError, validate_draw

LIST_URL = "https://www.ketquadientoan.com/tat-ca-ky-xo-so-mega-6-45.html"
SOURCE = "ketquadientoan.com"


def fetch_ketquadientoan(date_from: str | None = None, date_to: str | None = None) -> dict:
    """date_from/date_to dạng YYYY-MM-DD. Mặc định: 4 tháng gần đây đến hôm nay."""
    if not date_to:
        date_to = date.today().isoformat()
    if not date_from:
        date_from = (date.fromisoformat(date_to) - timedelta(days=130)).isoformat()
    # Site dùng dd-mm-yyyy
    def vn(iso: str) -> str:
        y, m, d = iso.split("-")
        return f"{d}-{m}-{y}"

    url = f"{LIST_URL}?datef={vn(date_from)}&datet={vn(date_to)}"
    try:
        status, body, _ = http_get(url)
    except FetchError as e:
        return {"ok": False, "source": SOURCE, "draws": [], "error": str(e), "note": None}
    try:
        draws = parse_list_html(body.decode("utf-8", "replace"), source=SOURCE)
    except Exception as e:
        return {"ok": False, "source": SOURCE, "draws": [], "error": f"Lỗi parser HTML: {e}", "note": None}
    if not draws:
        return {
            "ok": False,
            "source": SOURCE,
            "draws": [],
            "error": "Không trích được kỳ nào từ HTML.",
            "note": url,
        }
    return {
        "ok": True,
        "source": SOURCE,
        "draws": draws,
        "error": None,
        "note": f"Đã đọc {len(draws)} kỳ từ {date_from} → {date_to}.",
    }


def parse_list_html(html: str, source: str = SOURCE) -> list[dict]:
    rows = []
    for tr in re.findall(r"<tr[\s\S]*?</tr>", html, flags=re.I):
        dm = re.search(r"(\d{2}/\d{2}/\d{4})", tr)
        balls = re.findall(r'home-mini-whiteball">(\d{1,2})<', tr)
        if not dm or len(balls) != 6:
            continue
        jp = None
        jm = re.search(r"hidden-xs'[^>]*>([0-9.]+)<", tr)
        if jm:
            try:
                jp = int(jm.group(1).replace(".", ""))
            except ValueError:
                jp = None
        try:
            from xsxs.validate import parse_date, parse_numbers
            draw_date = parse_date(dm.group(1))
            numbers = parse_numbers(balls)
        except ValidationError:
            continue
        rows.append(
            {
                "draw_date": draw_date,
                "numbers": numbers,
                "jackpot": jp,
                "source": source,
                "draw_id": None,  # trang danh sách không in số kỳ; caller gán nếu biết
            }
        )
    # unique by date, keep first occurrence (page is usually newest-first)
    seen = set()
    out = []
    for r in rows:
        if r["draw_date"] in seen:
            continue
        seen.add(r["draw_date"])
        out.append(r)
    return out
