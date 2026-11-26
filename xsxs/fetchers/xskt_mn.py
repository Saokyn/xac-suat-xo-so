"""Parser và tải 1 ngày XSMN từ xskt.com.vn."""
from __future__ import annotations

import re
from datetime import date

from xsxs.fetchers.httputil import FetchError, http_get
from xsxs.xsmn_parse import parse_prize_cell
from xsxs.xsmn_stations import HREF_CODE, canon_station

SOURCE = "xskt.com.vn"
URL = "https://xskt.com.vn/xsmn/{dd}-{mm}-{yyyy}"


def url_for(d: date) -> str:
    return URL.format(dd=f"{d.day:02d}", mm=f"{d.month:02d}", yyyy=d.year)


def fetch_day(d: date) -> dict:
    try:
        status, body, _ = http_get(url_for(d), timeout=25)
    except FetchError as e:
        return {"date": d.isoformat(), "source": SOURCE, "status": "error", "error": str(e), "stations": [], "page_date": None}
    return parse_html(body.decode("utf-8", "replace"), d)


def _strip(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"&nbsp;", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_html(html: str, expected: date) -> dict:
    want = expected.isoformat()
    tables = re.findall(r'<table[^>]*class="[^"]*tbl-xsmn[^"]*"[^>]*>[\s\S]*?</table>', html, flags=re.I)
    if not tables:
        return {
            "date": want,
            "source": SOURCE,
            "status": "no_result",
            "error": None,
            "page_date": None,
            "weekday": None,
            "stations": [],
            "note": "Không có bảng tbl-xsmn (thường là ngày không quay hoặc chưa có kết quả).",
        }
    box = tables[0]
    # header: weekday + date + stations
    header_cells = re.findall(r"<th[^>]*>([\s\S]*?)</th>", box, flags=re.I)
    weekday = None
    page_date = None
    stations_meta = []
    if header_cells:
        head0 = header_cells[0]
        weekday = _strip(head0).split(" ")[0] if _strip(head0) else None
        # "25/11" or "25/11/2026"
        dm = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", _strip(head0))
        if dm:
            dd, mm = int(dm.group(1)), int(dm.group(2))
            yy = int(dm.group(3)) if dm.group(3) else expected.year
            try:
                page_date = date(yy, mm, dd).isoformat()
            except ValueError:
                page_date = None
        for h in header_cells[1:]:
            name = _strip(re.sub(r"<i[\s\S]*?</i>", " ", h, flags=re.I))
            href = re.search(r'href="/(xs[a-z]+)"', h, re.I)
            slug = None
            if href:
                slug = href.group(1).lower()  # xsdn
            # also data-url="dong-nai/25-11-2026"
            data = re.search(r'data-url="([^"/]+)/', h)
            hint = None
            if data and data.group(1).lower() in HREF_CODE:
                hint = HREF_CODE[data.group(1).lower()]
            elif slug and slug.replace("xs", "", 1):
                # map xsct -> via HREF or MN prefix
                from xsxs.xsmn_stations import MN_PREFIX
                hint = MN_PREFIX.get(slug.upper())
            display, code = canon_station(name, hint)
            stations_meta.append({"name": display, "code": code, "raw_name": name, "prizes": {}})

    # prize rows
    key_map = {
        "g.8": "G8", "g8": "G8", "giải tám": "G8",
        "g.7": "G7", "g7": "G7",
        "g.6": "G6", "g6": "G6",
        "g.5": "G5", "g5": "G5",
        "g.4": "G4", "g4": "G4",
        "g.3": "G3", "g3": "G3",
        "g.2": "G2", "g2": "G2",
        "g.1": "G1", "g1": "G1",
        "đb": "GDB", "g.đb": "GDB", "gdb": "GDB", "đặc biệt": "GDB",
    }
    rows = re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", box, flags=re.I)
    any_number = False
    for row in rows[1:]:
        cells = re.findall(r"<td[^>]*>([\s\S]*?)</td>", row, flags=re.I)
        if len(cells) < 2:
            continue
        label = _strip(cells[0]).lower()
        key = key_map.get(label) or key_map.get(label.replace(" ", ""))
        if not key:
            continue
        for i, cell in enumerate(cells[1:]):
            if i >= len(stations_meta):
                break
            vals = parse_prize_cell(cell)
            if vals:
                any_number = True
            stations_meta[i]["prizes"][key] = vals

    if not any_number or not stations_meta:
        return {
            "date": want,
            "source": SOURCE,
            "status": "no_result",
            "error": None,
            "page_date": page_date,
            "weekday": weekday,
            "stations": [],
            "note": "Bảng trống (chưa có số hoặc tự động cập nhật).",
        }
    if page_date and page_date != want:
        return {
            "date": want,
            "source": SOURCE,
            "status": "no_result",
            "error": None,
            "page_date": page_date,
            "weekday": weekday,
            "stations": [],
            "note": f"Bảng hiện ngày {page_date}, không phải {want}.",
        }
    return {
        "date": want,
        "source": SOURCE,
        "status": "ok",
        "error": None,
        "page_date": page_date or want,
        "weekday": weekday,
        "stations": stations_meta,
        "note": None,
    }
