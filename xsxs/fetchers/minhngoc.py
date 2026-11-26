"""Parser và tải 1 ngày XSMN từ minhngoc.net.vn."""
from __future__ import annotations

import re
from datetime import date

from xsxs.fetchers.httputil import FetchError, http_get
from xsxs.xsmn_stations import canon_station
from xsxs.xsmn_parse import parse_prize_cell, prizes_from_cells

URL = "https://www.minhngoc.net.vn/ket-qua-xo-so/mien-nam/{dd}-{mm}-{yyyy}.html"
SOURCE = "minhngoc.net.vn"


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
    s = re.sub(r"&[a-zA-Z]+;", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_vn_date(text: str) -> str | None:
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if not m:
        return None
    dd, mm, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(yy, mm, dd).isoformat()
    except ValueError:
        return None


def parse_html(html: str, expected: date) -> dict:
    starts = [m.start() for m in re.finditer(r'<table[^>]*class="[^"]*bkqmiennam', html, flags=re.I)]
    boxes = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else min(len(html), s + 40000)
        boxes.append(_parse_box(html[s:e]))
    want = expected.isoformat()
    match = next((b for b in boxes if b.get("page_date") == want), None)
    if match is None:
        first = boxes[0]["page_date"] if boxes else None
        return {
            "date": want,
            "source": SOURCE,
            "status": "no_result",
            "error": None,
            "page_date": first,
            "weekday": boxes[0].get("weekday") if boxes else None,
            "stations": [],
            "note": f"Trang không có hộp kết quả ngày {want}"
            + (f" (hộp đầu là {first})." if first else "."),
        }
    stations = match["stations"]
    if not stations:
        return {
            "date": want,
            "source": SOURCE,
            "status": "no_result",
            "error": None,
            "page_date": match["page_date"],
            "weekday": match.get("weekday"),
            "stations": [],
            "note": "Hộp đúng ngày nhưng không có đài.",
        }
    return {
        "date": want,
        "source": SOURCE,
        "status": "ok",
        "error": None,
        "page_date": match["page_date"],
        "weekday": match.get("weekday"),
        "stations": stations,
        "note": None,
    }


def _parse_box(box: str) -> dict:
    thu = _strip(" ".join(re.findall(r'class="thu"[^>]*>([\s\S]*?)</t[dh]>', box, flags=re.I)))
    ngay_txt = _strip(" ".join(re.findall(r'class="ngay"[^>]*>([\s\S]*?)</t[dh]>', box, flags=re.I)))
    page_date = _parse_vn_date(ngay_txt)
    stations = []
    # mỗi đài là một bảng rightcl (hoặc bảng có class tinh + giaidb)
    chunks = re.findall(
        r'<table[^>]*class="[^"]*rightcl[^"]*"[^>]*>[\s\S]*?</table>',
        box,
        flags=re.I,
    )
    if not chunks:
        # một số trang cũ có thể không có rightcl
        chunks = [box]
    seen = set()
    for ch in chunks:
        st = _parse_station(ch)
        if st and st["code"] not in seen:
            seen.add(st["code"])
            stations.append(st)
    return {"page_date": page_date, "weekday": thu or None, "stations": stations}


def _parse_station(html: str) -> dict | None:
    names = re.findall(r'class="tinh"[^>]*>([\s\S]*?)</t[dh]>', html, flags=re.I)
    if not names:
        return None
    name = _strip(names[0])
    if not name or name.lower().startswith("tỉnh"):
        return None
    code_hint = None
    mats = re.findall(r'class="matinh"[^>]*>([\s\S]*?)</t[dh]>', html, flags=re.I)
    if mats:
        # "XSDN - 11K4"
        m = re.search(r"\b(XS[A-Z]{1,4}|HCMC|XSTP)\b", _strip(mats[0]), re.I)
        if m:
            code_hint = m.group(1).upper()
    # href fallback
    href = re.search(r'href="[^"]*xo-so-mien-nam/([^"/]+)\.html', html, re.I)
    display, code = canon_station(name, code_hint)
    if href and not code_hint:
        from xsxs.xsmn_stations import HREF_CODE
        slug = href.group(1).lower()
        if slug in HREF_CODE:
            display, code = canon_station(name, HREF_CODE[slug])
    cells = {}
    for cls, key in (
        ("giai8", "G8"),
        ("giai7", "G7"),
        ("giai6", "G6"),
        ("giai5", "G5"),
        ("giai4", "G4"),
        ("giai3", "G3"),
        ("giai2", "G2"),
        ("giai1", "G1"),
        ("giaidb", "GDB"),
    ):
        found = re.findall(rf'class="{cls}"[^>]*>([\s\S]*?)</t[dh]>', html, flags=re.I)
        raw = found[0] if found else ""
        vals = parse_prize_cell(raw)
        # bỏ nhãn "Giải tám" nếu lỡ lấy cột mô tả
        vals = [v for v in vals if not re.match(r"^[^\d]+$", v)]
        cells[key] = vals
    if not any(cells.values()):
        return None
    return {"name": display, "code": code, "raw_name": name, "prizes": cells}
