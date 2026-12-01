"""Lấy kết quả Mega 6/45 từ trang chính thức vietlott.vn.

Trang liệt kê /mega-6-45 chỉ có dòng «Kỳ … Ngày …» và liên kết Chi tiết,
không nhúng 6 số. Số nằm trong phản hồi AjaxPro ServerSideDrawResult
(cùng endpoint crawler công khai vietvudanh/vietlott-data đang dùng):

  POST /ajaxpro/Vietlott.PlugIn.WebParts.Game645CompareWebPart,Vietlott.PlugIn.WebParts.ashx
  header X-AjaxPro-Method: ServerSideDrawResult
  body JSON (Key=8290fce2, PageIndex, ArrayNumbers 6×18)
  value.HtmlContent = bảng <td>ngày</td><td>kỳ</td><td><span>số</span>…</td>

Trang /winning-number-645 cũng có thể chứa bảng đó sau khi tải xong.
Cloudflare hoặc HTML không có số → bỏ qua (soft), ghi nhật ký; updater
không hiện «lỗi» khi nguồn dự phòng đã chạy được.
"""
from __future__ import annotations

import json
import logging
import re

from xsxs.fetchers.httputil import FetchError, http_get, http_post_form, http_post_raw
from xsxs.validate import ValidationError, validate_draw

log = logging.getLogger("xsxs.vietlott")

RESULTS_URL = "https://vietlott.vn/vi/trung-thuong/ket-qua-trung-thuong/mega-6-45"
WINNING_NUMBER_URL = "https://vietlott.vn/vi/trung-thuong/ket-qua-trung-thuong/winning-number-645"
AJAX_URL = "https://vietlott.vn/Ajax/PrevNextResultGameMega645"
AJAXPRO_URL = (
    "https://vietlott.vn/ajaxpro/"
    "Vietlott.PlugIn.WebParts.Game645CompareWebPart,Vietlott.PlugIn.WebParts.ashx"
)
AJAXPRO_KEY = "8290fce2"
AJAXPRO_PAGES = 3  # mỗi trang khoảng 8 kỳ, đủ đối chiếu kỳ mới

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) "
    "Gecko/20100101 Firefox/128.0"
)

_AJAXPRO_HEADERS = {
    "User-Agent": _BROWSER_UA,
    "Accept": "*/*",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "text/plain; charset=utf-8",
    "X-AjaxPro-Method": "ServerSideDrawResult",
    "X-Requested-With": "XMLHttpRequest",
    "Origin": "https://vietlott.vn",
    "Referer": WINNING_NUMBER_URL,
}

_ORENDER = {
    "SiteId": "main.frontend.vi",
    "SiteAlias": "main.vi",
    "UserSessionId": "",
    "SiteLang": "vi",
    "IsPageDesign": False,
    "ExtraParam1": "",
    "ExtraParam2": "",
    "ExtraParam3": "",
    "SiteURL": "",
    "WebPage": None,
    "SiteName": "Vietlott",
    "OrgPageAlias": None,
    "PageAlias": None,
    "RefKey": None,
    "FullPageAlias": None,
}


def _is_cloudflare(text: str) -> bool:
    if not text:
        return False
    t = text[:8000]
    return (
        "Just a moment" in t
        or "cf-mitigated" in t
        or "challenge-platform" in t
        or "cdn-cgi/challenge" in t
        or "Enable JavaScript and cookies to continue" in t
    )


def _soft(error: str, note: str | None = None) -> dict:
    return {
        "ok": False,
        "soft": True,
        "source": "vietlott.vn",
        "draws": [],
        "error": error,
        "note": note,
    }


def fetch_vietlott(after_id: str | None = None) -> dict:
    """Trả về {ok, source, draws, error, note, soft?}."""
    notes: list[str] = []

    # 1) AjaxPro — nguồn số kỳ hiện tại trên vietlott.vn
    try:
        draws = _fetch_ajaxpro_pages(AJAXPRO_PAGES)
        if draws:
            return {
                "ok": True,
                "source": "vietlott.vn",
                "draws": draws,
                "error": None,
                "note": f"Đã đọc {len(draws)} kỳ từ AjaxPro ServerSideDrawResult.",
            }
        notes.append("AjaxPro: phản hồi không chứa kỳ hợp lệ.")
    except FetchError as e:
        text = (e.body or b"").decode("utf-8", "replace")
        if e.status in (403, 503, 429) or _is_cloudflare(text):
            notes.append(f"AjaxPro: Cloudflare/HTTP {e.status}.")
            log.info("vietlott.vn AjaxPro bị chặn: %s", e)
        else:
            notes.append(f"AjaxPro: {e}")
            log.info("vietlott.vn AjaxPro lỗi: %s", e)
    except Exception as e:
        notes.append(f"AjaxPro: {e}")
        log.info("vietlott.vn AjaxPro lỗi: %s", e, exc_info=True)

    # 2) HTML trang winning-number-645 rồi trang liệt kê mega-6-45
    for url, label in (
        (WINNING_NUMBER_URL, "winning-number-645"),
        (RESULTS_URL, "mega-6-45"),
    ):
        try:
            _status, body, _final = http_get(
                url,
                headers={
                    "User-Agent": _BROWSER_UA,
                    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
                    "Referer": "https://vietlott.vn/",
                },
            )
            text = body.decode("utf-8", "replace")
        except FetchError as e:
            text = (e.body or b"").decode("utf-8", "replace")
            if e.status in (403, 503, 429) or _is_cloudflare(text):
                notes.append(f"{label}: Cloudflare/HTTP {e.status}.")
            else:
                notes.append(f"{label}: {e}")
            log.info("vietlott.vn GET %s: %s", label, e)
            continue
        if _is_cloudflare(text):
            notes.append(f"{label}: trang challenge Cloudflare.")
            log.info("vietlott.vn GET %s: Cloudflare challenge", label)
            continue
        draws = parse_results_html(text)
        if draws:
            return {
                "ok": True,
                "source": "vietlott.vn",
                "draws": draws,
                "error": None,
                "note": f"Đã đọc {len(draws)} kỳ từ HTML {label}.",
            }
        notes.append(f"{label}: HTML không chứa đủ 6 số (trang liệt kê chỉ có kỳ/ngày).")
        log.info("vietlott.vn %s: không trích được kỳ (len=%d)", label, len(text))

    detail = " ".join(notes) or "Không lấy được kỳ từ vietlott.vn."
    log.warning("vietlott.vn bỏ qua (soft): %s", detail)
    return _soft(
        "Không lấy được kỳ từ trang chính thức.",
        note=detail,
    )


def _ajaxpro_body(page_index: int) -> bytes:
    payload = {
        "ORenderInfo": _ORENDER,
        "Key": AJAXPRO_KEY,
        "GameDrawId": "",
        "ArrayNumbers": [["" for _ in range(18)] for _ in range(6)],
        "CheckMulti": False,
        "PageIndex": page_index,
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _fetch_ajaxpro_pages(n_pages: int) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for page in range(n_pages):
        status, raw = http_post_raw(AJAXPRO_URL, _ajaxpro_body(page), headers=_AJAXPRO_HEADERS)
        text = raw.decode("utf-8", "replace")
        if _is_cloudflare(text):
            raise FetchError("Cloudflare chặn AjaxPro.", status=status, body=raw)
        html = extract_ajaxpro_html(text)
        if not html:
            break
        for d in parse_results_html(html):
            if d["draw_id"] in seen:
                continue
            seen.add(d["draw_id"])
            out.append(d)
        # trang trống / hết trang
        if not parse_results_html(html):
            break
    return out


def extract_ajaxpro_html(text: str) -> str:
    """Lấy HtmlContent từ envelope AjaxPro (object hoặc chuỗi JSON lồng)."""
    text = (text or "").strip()
    if not text:
        return ""
    if text.startswith("<") and not text.startswith("<{"):
        # một số bản trả thẳng HTML
        return text
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # đôi khi AjaxPro thêm ; ở cuối
        try:
            data = json.loads(text.rstrip(";\r\n\t "))
        except json.JSONDecodeError:
            return ""
    value = data.get("value") if isinstance(data, dict) else None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            # value có thể chính là HTML
            return value if "<" in value else ""
    if isinstance(value, dict):
        html = value.get("HtmlContent") or value.get("htmlContent") or ""
        return html if isinstance(html, str) else ""
    return ""


def parse_results_html(html: str) -> list[dict]:
    """Trích kỳ Mega 6/45 từ HTML bảng AjaxPro, result-number, hoặc khối kỳ/ngày/số.

    Trả về [] nếu không trích được — không raise.
    """
    if not html:
        return []
    draws: list[dict] = []
    draws.extend(_parse_table_rows(html))
    draws.extend(_parse_result_number_blocks(html))
    draws.extend(_parse_loose_blocks(html))
    return _unique(draws)


# giữ tên cũ cho chỗ gọi nội bộ / thử nghiệm
_parse_results_html = parse_results_html


def _unique(draws: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for d in draws:
        if d["draw_id"] in seen:
            continue
        seen.add(d["draw_id"])
        out.append(d)
    return out


def _as_draw(did: str, day: str, nums) -> dict | None:
    try:
        v = validate_draw(did, day, nums)
    except (ValidationError, TypeError, ValueError):
        return None
    return {
        "draw_id": v["draw_id"],
        "draw_date": v["draw_date"],
        "numbers": v["numbers"],
        "jackpot": None,
        "source": "vietlott.vn",
    }


def _parse_table_rows(html: str) -> list[dict]:
    """Bảng AjaxPro: cột 0 ngày, cột 1 kỳ, cột 2 sáu số (span hoặc chữ)."""
    out: list[dict] = []
    # bỏ hàng tiêu đề: xử lý từng <tr> có ≥3 <td>
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, flags=re.I | re.S):
        if re.search(r"<th\b", tr, flags=re.I):
            continue
        tds = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, flags=re.I | re.S)
        if len(tds) < 3:
            continue
        date_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", _strip_tags(tds[0]))
        id_m = re.search(r"(\d{4,7})", _strip_tags(tds[1]))
        if not date_m or not id_m:
            # đôi khi ngày và kỳ nằm cùng ô đầu (kèm <a>)
            blob = _strip_tags(" ".join(tds[:2]))
            if not date_m:
                date_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", blob)
            if not id_m:
                id_m = re.search(r"(?:#|kỳ\s*)?(\d{4,7})", blob, flags=re.I)
        nums = _numbers_from_cell(tds[2])
        if not (date_m and id_m and nums):
            continue
        d = _as_draw(id_m.group(1), date_m.group(1), nums)
        if d:
            out.append(d)
    return out


def _numbers_from_cell(cell: str, spans_only: bool = False) -> list[int] | None:
    spans = [
        t.strip()
        for t in re.findall(r"<span\b[^>]*>(.*?)</span>", cell, flags=re.I | re.S)
        if t and _strip_tags(t).strip() not in ("", "|", "-", "–")
    ]
    vals: list[int] = []
    for s in spans:
        text = _strip_tags(s).strip()
        if re.fullmatch(r"\d{1,2}", text):
            n = int(text)
            if 1 <= n <= 45:
                vals.append(n)
    if len(vals) >= 6:
        return vals[:6]
    if spans_only:
        return None
    # fallback trong một ô bảng: mọi số 1–45 (không lấy từ chuỗi kỳ 5 chữ số)
    text = _strip_tags(cell)
    raw = [int(x) for x in re.findall(r"\b(\d{1,2})\b", text)]
    raw = [n for n in raw if 1 <= n <= 45]
    if len(raw) >= 6:
        return raw[:6]
    return None


def _parse_result_number_blocks(html: str) -> list[dict]:
    """Định dạng cũ: ul.result-number > li (không phải arrow-result)."""
    out: list[dict] = []
    for block in re.findall(
        r'(<(?:ul|div)[^>]*class="[^"]*result-number[^"]*"[^>]*>.*?</(?:ul|div)>)',
        html,
        flags=re.I | re.S,
    ):
        items = re.findall(r"<li\b([^>]*)>(.*?)</li>", block, flags=re.I | re.S)
        nums: list[int] = []
        for attrs, inner in items:
            if re.search(r"arrow-result", attrs, flags=re.I):
                continue
            text = _strip_tags(inner).strip()
            if re.fullmatch(r"\d{1,2}", text):
                n = int(text)
                if 1 <= n <= 45:
                    nums.append(n)
        if len(nums) < 6:
            continue
        # kỳ/ngày thường nằm gần block (trước hoặc sau ~800 ký tự)
        idx = html.find(block[:80]) if block else -1
        window = html[max(0, idx - 800) : idx + len(block) + 800] if idx >= 0 else html
        date_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", window)
        id_m = re.search(r"(?:kỳ|ky|draw(?:id)?)\s*[:#]?\s*(\d{4,7})", window, flags=re.I)
        if not id_m:
            id_m = re.search(r"\b(\d{5})\b", window)
        if date_m and id_m:
            d = _as_draw(id_m.group(1), date_m.group(1), nums[:6])
            if d:
                out.append(d)
    return out


def _parse_loose_blocks(html: str) -> list[dict]:
    """Khối «Kỳ 01595 … Ngày 29/11/2026» kèm 6 số trong phạm vi rộng."""
    out: list[dict] = []
    for m in re.finditer(
        r"kỳ\s*[:#]?\s*(\d{4,7}).{0,800}?(\d{1,2}/\d{1,2}/\d{4})"
        r"|(\d{1,2}/\d{1,2}/\d{4}).{0,800}?kỳ\s*[:#]?\s*(\d{4,7})",
        html,
        flags=re.I | re.S,
    ):
        if m.group(1) and m.group(2):
            did, day = m.group(1), m.group(2)
        else:
            day, did = m.group(3), m.group(4)
        # Chỉ nhận 6 số khi chúng nằm trong <span> (bóng số). Không lấy
        # chữ số rải trong «Kỳ 01594 - Ngày 27/11/2026» của trang liệt kê.
        tail = html[m.end() : m.end() + 1200]
        nums = _numbers_from_cell(tail, spans_only=True)
        if not nums:
            continue
        d = _as_draw(did, day, nums)
        if d:
            out.append(d)
    # dạng cũ: 5 chữ số, ngày, 6 số sát nhau (vẫn giữ, cửa sổ rộng hơn)
    for did, day, blob in re.findall(
        r"(\d{5}).{0,400}?(\d{1,2}/\d{1,2}/\d{4}).{0,800}?"
        r"((?:\b\d{1,2}\b[^\d]{1,80}){5}\b\d{1,2}\b)",
        html,
        flags=re.S,
    ):
        d = _as_draw(did, day, blob)
        if d:
            out.append(d)
    return out


def _strip_tags(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = re.sub(r"&nbsp;", " ", text, flags=re.I)
    text = re.sub(r"&amp;", "&", text, flags=re.I)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def try_ajax_prev(game_id, draw_id, day_prize) -> bytes | None:
    """Gọi endpoint Ajax cũ PrevNextResultGameMega645. Có thể 403. Trả raw hoặc None."""
    try:
        _status, body = http_post_form(
            AJAX_URL,
            {"gameId": game_id, "drawId": draw_id, "dayPrize": day_prize, "type": 0},
        )
        return body
    except FetchError:
        return None
