# -*- coding: utf-8 -*-
"""Nguồn dữ liệu cho Power 6/55, Lotto 5/35, Max 3D (3D+), Max 3D Pro, Keno, Bingo18.

Thứ tự thử:
1. vietlott.vn AjaxPro (chỉ 6/55 và 5/35 — cùng kiểu bảng với Mega 6/45). Thường bị
   Cloudflare chặn từ máy không phải trình duyệt → bỏ qua nhẹ (soft), không báo lỗi.
2. GitHub vietvudanh/vietlott-data (JSONL công khai, cập nhật vài lần mỗi ngày) — nguồn chính.
   Keno/Bingo18 file ~14 MB: chỉ tải phần đuôi bằng HTTP Range theo số ngày giới hạn.
3. ketquadientoan.com (6/55, 5/35) — danh sách gần đây, không in số kỳ (gán theo ngày).
4. Nhập tay (dán văn bản hoặc dòng JSONL) — mọi trò.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date

from xsxs.fetchers.httputil import FetchError, http_get, http_get_range, http_post_raw
from xsxs.games import GAMES, GameSpec

log = logging.getLogger("xsxs.vl_sources")

MIRROR_BASE = "https://raw.githubusercontent.com/vietvudanh/vietlott-data/main/data/"
MIRROR_SOURCE = "github:vietvudanh/vietlott-data"
KQD_SOURCE = "ketquadientoan.com"
VIETLOTT_SOURCE = "vietlott.vn"

KQD_URLS = {
    "power655": "https://www.ketquadientoan.com/tat-ca-ky-xo-so-power-655.html",
    "lotto535": "https://www.ketquadientoan.com/tat-ca-ky-xo-so-lotto-535.html",
}

AJAXPRO = {
    "power655": ("Game655CompareWebPart", "23bbd667", 5, 18, "winning-number-655"),
    "lotto535": ("Game535CompareWebPart", "d0ea794f", 5, 35, "winning-number-535"),
}

# byte trung bình mỗi ngày trong JSONL (đo 12/2026) — để ước lượng đoạn đuôi cần tải
BYTES_PER_DAY = {"keno": 119 * 154, "bingo18": 159 * 136}

PRIZE_KEYS_3D = (
    ("Giải Đặc biệt", 2),
    ("Giải Nhất", 4),
    ("Giải Nhì", 6),
    ("Giải ba", 8),
)


class DrawError(ValueError):
    pass


# ---------------------------------------------------------------- kiểm tra một kỳ

def _iso(d: str) -> str:
    d = d.strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", d)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", d)
    if m:
        return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
    raise DrawError(f"Ngày không hợp lệ: {d!r}")


def _id(raw) -> str:
    s = "".join(ch for ch in str(raw) if ch.isdigit())
    if not s:
        raise DrawError(f"Số kỳ không hợp lệ: {raw!r}")
    return s.zfill(5)


def validate(spec: GameSpec, draw_id, draw_date, values, bonus=None) -> dict:
    """Chuẩn hoá và kiểm luật trò. values: danh sách số (3D: 20 số theo thứ tự giải)."""
    did = _id(draw_id)
    iso = _iso(str(draw_date))
    if spec.kind == "3d":
        vals = [int(v) for v in values]
        if len(vals) != 20 or any(not 0 <= v <= 999 for v in vals):
            raise DrawError(f"Kỳ {did}: Max 3D cần đúng 20 bộ ba số 000–999 (có {len(vals)}).")
        groups, i = [], 0
        for _, n in PRIZE_KEYS_3D:
            groups.append(vals[i:i + n])
            i += n
        return {"draw_id": did, "draw_date": iso, "nums": groups, "bonus": None}
    vals = [int(v) for v in values]
    lo, hi = spec.offset, spec.offset + spec.n_symbols - 1
    if len(vals) != spec.k_draw:
        raise DrawError(f"Kỳ {did}: {spec.name} cần {spec.k_draw} số (có {len(vals)}).")
    if any(not lo <= v <= hi for v in vals):
        raise DrawError(f"Kỳ {did}: số phải trong {lo}–{hi}.")
    if not spec.with_replacement and len(set(vals)) != len(vals):
        raise DrawError(f"Kỳ {did}: các số không được trùng nhau.")
    b = None
    if spec.bonus_n:
        if bonus is not None and str(bonus).strip() != "":
            b = int(bonus)
            if not 1 <= b <= spec.bonus_n:
                raise DrawError(f"Kỳ {did}: {spec.bonus_label} phải trong 1–{spec.bonus_n}.")
            if spec.key == "power655" and b in vals:
                raise DrawError(f"Kỳ {did}: số Power không được trùng 6 số chính.")
        elif spec.key == "lotto535":
            raise DrawError(f"Kỳ {did}: Lotto 5/35 cần số đặc biệt (1–12).")
    if spec.kind == "pick":
        vals = sorted(vals)
    return {"draw_id": did, "draw_date": iso, "nums": vals, "bonus": b}


def parse_jsonl_record(spec: GameSpec, obj: dict) -> dict:
    res = obj.get("result")
    if spec.kind == "3d":
        if not isinstance(res, dict):
            raise DrawError("Max 3D: result phải là bảng giải.")
        vals = []
        for key, n in PRIZE_KEYS_3D:
            got = res.get(key)
            if got is None:  # khác hoa/thường
                for k2, v2 in res.items():
                    if k2.lower() == key.lower():
                        got = v2
            if not got or len(got) != n:
                raise DrawError(f"Max 3D: thiếu {key}.")
            vals.extend(int(x) for x in got)
        return validate(spec, obj["id"], obj["date"], vals)
    if not isinstance(res, list):
        raise DrawError("result phải là danh sách.")
    if spec.bonus_n and len(res) == spec.k_draw + 1:
        return validate(spec, obj["id"], obj["date"], res[: spec.k_draw], res[spec.k_draw])
    return validate(spec, obj["id"], obj["date"], res)


def parse_jsonl_text(spec: GameSpec, text: str, since: str | None = None) -> tuple[list[dict], int]:
    """Đọc nhiều dòng JSONL. since = ngày ISO tối thiểu (lọc Keno/Bingo theo giới hạn)."""
    draws, bad = [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
            if since and str(obj.get("date", "")) < since:
                continue
            draws.append(parse_jsonl_record(spec, obj))
        except (DrawError, ValueError, KeyError, TypeError):
            bad += 1
    return draws, bad


# ---------------------------------------------------------------- GitHub mirror

def mirror_url(spec: GameSpec) -> str:
    return MIRROR_BASE + spec.jsonl


def fetch_mirror(spec: GameSpec, since: str | None = None, cap_days: int | None = None) -> dict:
    """Tải JSONL. Trò nhanh: chỉ đoạn đuôi đủ cho `cap_days` ngày (HTTP Range)."""
    url = mirror_url(spec)
    try:
        if spec.fast and cap_days:
            text, note = _fetch_tail(url, spec, since, cap_days)
        else:
            _, body, _ = http_get(url, timeout=40)
            text, note = body.decode("utf-8", "replace"), None
    except FetchError as e:
        return {"ok": False, "source": MIRROR_SOURCE, "draws": [], "error": str(e), "note": None}
    draws, bad = parse_jsonl_text(spec, text, since=since)
    msg = f"Đọc {len(draws)} kỳ từ JSONL"
    if bad:
        msg += f", bỏ {bad} dòng lỗi"
    if note:
        msg += f" ({note})"
    return {"ok": bool(draws), "source": MIRROR_SOURCE, "draws": draws, "error": None if draws else "JSONL rỗng", "note": msg}


def _fetch_tail(url: str, spec: GameSpec, since: str | None, cap_days: int) -> tuple[str, str]:
    per_day = BYTES_PER_DAY.get(spec.key, 20000)
    want = int((cap_days + 2) * per_day * 1.25)
    status, probe, total = http_get_range(url, 0, 0)
    if status == 200 or total is None:
        return probe.decode("utf-8", "replace"), "server không hỗ trợ Range — tải cả file"
    for _ in range(5):
        start = max(0, total - want)
        status, data, _ = http_get_range(url, start)
        if status == 200:
            return data.decode("utf-8", "replace"), "tải cả file"
        text = data.decode("utf-8", "replace")
        if start > 0:
            text = text.split("\n", 1)[1] if "\n" in text else ""
        first = re.search(r'"date"\s*:\s*"(\d{4}-\d{2}-\d{2})"', text)
        if start == 0 or not since or (first and first.group(1) <= since):
            kb = len(data) // 1024
            return text, f"tải {kb:,} KB cuối file".replace(",", ".")
        want *= 2
    return text, "đoạn đuôi"


# ---------------------------------------------------------------- ketquadientoan.com

def parse_kqd_html(spec: GameSpec, html: str) -> list[dict]:
    """Danh sách kỳ (mới nhất trước), chưa có số kỳ: {draw_date, slot, nums, bonus}."""
    out = []
    for tr in re.findall(r"<tr[\s\S]*?</tr>", html, flags=re.I):
        dm = re.search(r"(\d{2}/\d{2}/\d{4})", tr)
        balls = re.findall(r'<span class="home-mini-whiteball([^"]*)">\s*(\d{1,2})\s*<', tr)
        if not dm or not balls:
            continue
        main = [int(v) for cls, v in balls if "jphu" not in cls and "power2" not in cls]
        extra = [int(v) for cls, v in balls if "jphu" in cls or "power2" in cls]
        if len(main) != spec.k_draw:
            continue
        slot = None
        sm = re.search(r"(\d{1,2})H\s*-", tr)
        if sm and spec.draw_times and len(spec.draw_times) > 1:
            hh = f"{int(sm.group(1)):02d}:00"
            slot = spec.draw_times.index(hh) if hh in spec.draw_times else None
        try:
            d = validate(spec, "0", dm.group(1), main, extra[0] if extra else None)
        except DrawError:
            continue
        d["slot"] = slot
        d["draw_id"] = None
        out.append(d)
    return out


def assign_ids(known: dict[tuple[str, int], str], last_id: str | None, last_key: tuple[str, int] | None,
               rows: list[dict]) -> list[dict]:
    """Gán số kỳ cho các dòng mới hơn kỳ cuối đã biết, theo thứ tự (ngày, giờ quay)."""
    if not last_id or not last_key:
        return []
    newer = sorted(
        (r for r in rows if (r["draw_date"], r.get("slot") or 0) > last_key),
        key=lambda r: (r["draw_date"], r.get("slot") or 0),
    )
    out = []
    n = int(last_id)
    width = max(5, len(last_id))
    for r in newer:
        if (r["draw_date"], r.get("slot") or 0) in known:
            continue
        n += 1
        r = dict(r)
        r["draw_id"] = str(n).zfill(width)
        out.append(r)
    return out


def fetch_kqd(spec: GameSpec) -> dict:
    url = KQD_URLS.get(spec.key)
    if not url:
        return {"ok": False, "source": KQD_SOURCE, "draws": [], "error": "Không có trang cho trò này", "note": None}
    try:
        _, body, _ = http_get(url, headers={"User-Agent": "Mozilla/5.0"})
    except FetchError as e:
        return {"ok": False, "source": KQD_SOURCE, "draws": [], "error": str(e), "note": None}
    rows = parse_kqd_html(spec, body.decode("utf-8", "replace"))
    return {"ok": bool(rows), "source": KQD_SOURCE, "draws": rows, "error": None if rows else "Không trích được kỳ nào", "note": None, "needs_ids": True}


# ---------------------------------------------------------------- vietlott.vn AjaxPro

def _ajaxpro_body(key: str, rows: int, cols: int, page: int) -> bytes:
    from xsxs.fetchers.vietlott import _ORENDER

    body = {
        "ORenderInfo": _ORENDER,
        "Key": key,
        "GameDrawId": "",
        "ArrayNumbers": [["" for _ in range(cols)] for _ in range(rows)],
        "CheckMulti": False,
        "PageIndex": page,
    }
    return json.dumps(body).encode("utf-8")


def parse_ajaxpro_rows(spec: GameSpec, html: str) -> list[dict]:
    """Bảng HtmlContent: <td>ngày</td><td>kỳ</td><td><span>số…</span></td>. Số cuối là số Power/đặc biệt."""
    from xsxs.fetchers.vietlott import _strip_tags

    out = []
    for tr in re.findall(r"<tr[\s\S]*?</tr>", html, flags=re.I):
        tds = re.findall(r"<td\b[^>]*>([\s\S]*?)</td>", tr, flags=re.I)
        if len(tds) < 3:
            continue
        dm = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", _strip_tags(tds[0]))
        im = re.search(r"(\d{4,7})", _strip_tags(tds[1]))
        nums = [int(t) for t in (_strip_tags(s).strip() for s in re.findall(r"<span\b[^>]*>([\s\S]*?)</span>", tds[2], flags=re.I)) if re.fullmatch(r"\d{1,2}", t)]
        if not (dm and im) or len(nums) < spec.k_draw:
            continue
        bonus = nums[spec.k_draw] if len(nums) > spec.k_draw else None
        try:
            out.append(validate(spec, im.group(1), dm.group(1), nums[: spec.k_draw], bonus))
        except DrawError:
            continue
    return out


def fetch_ajaxpro(spec: GameSpec, pages: int = 2) -> dict:
    from xsxs.fetchers.vietlott import _AJAXPRO_HEADERS, _is_cloudflare, extract_ajaxpro_html

    cfg = AJAXPRO.get(spec.key)
    if not cfg:
        return {"ok": False, "soft": True, "source": VIETLOTT_SOURCE, "draws": [], "error": "không hỗ trợ", "note": None}
    part, key, rows, cols, ref = cfg
    url = f"https://vietlott.vn/ajaxpro/Vietlott.PlugIn.WebParts.{part},Vietlott.PlugIn.WebParts.ashx"
    headers = dict(_AJAXPRO_HEADERS)
    headers["Referer"] = f"https://vietlott.vn/vi/trung-thuong/ket-qua-trung-thuong/{ref}"
    draws: list[dict] = []
    try:
        for page in range(pages):
            _, body = http_post_raw(url, _ajaxpro_body(key, rows, cols, page), headers=headers, timeout=15)
            text = body.decode("utf-8", "replace")
            if _is_cloudflare(text):
                return {"ok": False, "soft": True, "source": VIETLOTT_SOURCE, "draws": [], "error": "Cloudflare chặn", "note": None}
            draws.extend(parse_ajaxpro_rows(spec, extract_ajaxpro_html(text)))
    except FetchError as e:
        return {"ok": False, "soft": True, "source": VIETLOTT_SOURCE, "draws": [], "error": str(e), "note": None}
    except Exception as e:  # phản hồi lạ
        return {"ok": False, "soft": True, "source": VIETLOTT_SOURCE, "draws": [], "error": f"phản hồi lạ: {e}", "note": None}
    if not draws:
        return {"ok": False, "soft": True, "source": VIETLOTT_SOURCE, "draws": [], "error": "không có số trong phản hồi", "note": None}
    return {"ok": True, "source": VIETLOTT_SOURCE, "draws": draws, "error": None, "note": None}


# ---------------------------------------------------------------- nhập tay

MANUAL_HINTS = {
    "pick655": "Mỗi dòng: số kỳ, ngày (dd/mm/yyyy), 6 số 01–55, rồi số Power (tuỳ chọn).",
    "pick535": "Mỗi dòng: số kỳ, ngày (dd/mm/yyyy), 5 số 01–35, rồi số đặc biệt 01–12.",
    "3d": "Mỗi dòng: số kỳ, ngày, 20 bộ ba số theo thứ tự ĐB(2) Nhất(4) Nhì(6) Ba(8).",
    "keno": "Mỗi dòng: số kỳ, ngày, 20 số khác nhau 01–80.",
    "bingo": "Mỗi dòng: số kỳ, ngày, 3 số 1–6.",
}

MANUAL_EXAMPLES = {
    "power655": "01432, 03/12/2026, 05 12 19 33 41 50, 27",
    "lotto535": "01043, 02/12/2026, 03 08 15 22 31, 07",
    "max3d": "01166, 02/12/2026, 123 456 789 012 345 678 901 234 567 890 111 222 333 444 555 666 777 888 999 000",
    "max3dpro": "00813, 03/12/2026, 123 456 789 012 345 678 901 234 567 890 111 222 333 444 555 666 777 888 999 000",
    "keno": "0304943, 01/12/2026, 1 4 9 12 17 22 25 30 33 38 41 46 50 55 59 63 67 71 75 80",
    "bingo18": "0198782, 01/12/2026, 2 5 5",
}


def manual_hint(spec: GameSpec) -> str:
    if spec.key == "power655":
        return MANUAL_HINTS["pick655"]
    if spec.key == "lotto535":
        return MANUAL_HINTS["pick535"]
    return MANUAL_HINTS[spec.kind]


def parse_manual(spec: GameSpec, text: str) -> list[dict]:
    """Dán tay: dòng văn bản hoặc dòng JSONL của vietvudanh. Lỗi → DrawError có số dòng."""
    out = []
    for i, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("{"):
                out.append(parse_jsonl_record(spec, json.loads(line)))
                continue
            dm = re.search(r"\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}", line)
            if not dm:
                raise DrawError("thiếu ngày dd/mm/yyyy")
            head, tail = line[: dm.start()], line[dm.end():]
            im = re.search(r"\d+", head)
            if not im:
                raise DrawError("thiếu số kỳ trước ngày")
            vals = [int(x) for x in re.findall(r"\d+", tail)]
            if spec.kind == "3d":
                out.append(validate(spec, im.group(0), dm.group(0), vals))
            elif spec.bonus_n:
                main, rest = vals[: spec.k_draw], vals[spec.k_draw:]
                if len(rest) > 1:
                    raise DrawError(f"thừa số (cần {spec.k_draw} số + {spec.bonus_label})")
                out.append(validate(spec, im.group(0), dm.group(0), main, rest[0] if rest else None))
            else:
                out.append(validate(spec, im.group(0), dm.group(0), vals))
        except (DrawError, ValueError, KeyError) as e:
            raise DrawError(f"Dòng {i}: {e}") from e
    return out
