"""Phát hiện kỳ/ngày/đài còn thiếu đến hôm nay (giờ VN, trừ ngày nghỉ đã biết)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

from xsxs.calendar_mega import FIRST_DRAW, expected_mega_dates, last_expected_mega_date
from xsxs.vn_time import last_complete_mega_date, last_complete_xsmn_date, now_vn
from xsxs.xsmn_calendar import (
    XSMN_START,
    expected_stations,
    is_known_incomplete,
    is_xsmn_no_draw,
)


def mega_gaps(conn: sqlite3.Connection, until: date | None = None) -> list[date]:
    until = until or last_expected_mega_date(last_complete_mega_date())
    if until is None or until < FIRST_DRAW:
        return []
    have = {date.fromisoformat(r[0]) for r in conn.execute("SELECT draw_date FROM mega645")}
    return [d for d in expected_mega_dates(until) if d not in have]


def xsmn_gaps(
    conn: sqlite3.Connection, until: date | None = None
) -> list[tuple[date, list[str]]]:
    """Trả về [(ngày, [mã đài thiếu]), ...] đến ngày miền Nam đã hoàn tất."""
    until = until or last_complete_xsmn_date()
    if until < XSMN_START:
        return []
    day_rows = {
        r["draw_date"]: r["status"]
        for r in conn.execute("SELECT draw_date, status FROM xsmn_day")
    }
    have: dict[str, set[str]] = {}
    for r in conn.execute("SELECT draw_date, station_code FROM xsmn_draw"):
        have.setdefault(r["draw_date"], set()).add(r["station_code"])

    out: list[tuple[date, list[str]]] = []
    d = XSMN_START
    from datetime import timedelta

    while d <= until:
        iso = d.isoformat()
        if is_xsmn_no_draw(d):
            d += timedelta(days=1)
            continue
        status = day_rows.get(iso)
        if status == "no_draw":
            d += timedelta(days=1)
            continue
        exp = [c for c in expected_stations(d) if not is_known_incomplete(iso, c)]
        got = have.get(iso, set())
        missing = [c for c in exp if c not in got]
        if missing:
            out.append((d, missing))
        d += timedelta(days=1)
    return out


def describe_gaps(
    mega: list[date],
    mn: list[tuple[date, list[str]]],
    *,
    now: datetime | None = None,
) -> str:
    now = now or now_vn()
    if not mega and not mn:
        return "Đã đủ dữ liệu"
    parts = []
    if mega:
        if len(mega) <= 8:
            days = ", ".join(d.strftime("%d/%m/%Y") for d in mega)
        else:
            days = (
                ", ".join(d.strftime("%d/%m/%Y") for d in mega[:5])
                + f" … (+{len(mega) - 5} ngày)"
            )
        parts.append(f"Mega 6/45 thiếu {len(mega)} kỳ ({days})")
    if mn:
        n_st = sum(len(st) for _, st in mn)
        parts.append(f"Miền Nam thiếu {len(mn)} ngày ({n_st} lượt đài)")
    return "; ".join(parts)


def scan_gaps(conn: sqlite3.Connection) -> dict:
    mega = mega_gaps(conn)
    mn = xsmn_gaps(conn)
    complete = not mega and not mn
    return {
        "mega": mega,
        "xsmn": mn,
        "complete": complete,
        "message": describe_gaps(mega, mn),
        "mega_until": last_expected_mega_date(last_complete_mega_date()),
        "xsmn_until": last_complete_xsmn_date(),
    }
