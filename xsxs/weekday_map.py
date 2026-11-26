# -*- coding: utf-8 -*-
"""Lịch đài miền Nam theo thứ, và các thứ quay của Mega 6/45.

Nguồn chính: bảng xsmn_draw (ngày + mã đài) trong DB. Một đài được liệt kê
vào một thứ nếu số lượt của đài đúng thứ đó ≥ max(MIN_DRAWS, SHARE × tổng
lượt của đài). Ngưỡng này loại các lệch hiếm trong lịch sử (trong seed:
Sóc Trăng 4 kỳ Thứ 6 và 1 kỳ Thứ 7; Đồng Tháp 1 kỳ Thứ 4) để danh sách
khớp lịch mở thưởng thường lệ.

Lịch dự phòng FALLBACK_STATIONS_BY_WEEKDAY là lịch XSMN đang được các
trang kết quả chính thức công bố, chỉ dùng khi DB chưa có lượt nào cho
thứ đó hoặc cho đài đó:

    Thứ 2: TP.HCM, Đồng Tháp, Cà Mau
    Thứ 3: Bến Tre, Vũng Tàu, Bạc Liêu
    Thứ 4: Đồng Nai, Cần Thơ, Sóc Trăng
    Thứ 5: Tây Ninh, An Giang, Bình Thuận
    Thứ 6: Vĩnh Long, Bình Dương, Trà Vinh
    Thứ 7: TP.HCM, Long An, Bình Phước, Hậu Giang
    Chủ nhật: Kiên Giang, Tiền Giang, Đà Lạt

Mega 6/45 chỉ quay Thứ 4, Thứ 6, Chủ nhật (MEGA_WEEKDAYS = Tư/Sáu/CN,
Python weekday 2, 4, 6). Đây cũng là lịch dự phòng; seed hiện tại không
có kỳ Mega nào ngoài ba thứ đó.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from collections import defaultdict

from xsxs.xsmn_stations import CODE_TO_NAME

# Ngưỡng «đài thường lệ vào thứ này».
MIN_DRAWS = 20
SHARE = 0.05

# Lịch XSMN công bố (dự phòng). Thứ Python: 0=Thứ 2 … 6=Chủ nhật.
FALLBACK_STATIONS_BY_WEEKDAY: dict[int, tuple[str, ...]] = {
    0: ("HCMC", "DT", "CM"),
    1: ("BTR", "VT", "BL"),
    2: ("DN", "CT", "ST"),
    3: ("TN", "AG", "BTH"),
    4: ("VL", "BD", "TV"),
    5: ("HCMC", "LA", "BP", "HG"),
    6: ("KG", "TG", "DL"),
}

# Mega 6/45: Tư, Sáu, Chủ nhật.
MEGA_WEEKDAYS: tuple[int, ...] = (2, 4, 6)


@dataclass(frozen=True)
class WeekdaySchedule:
    """Ánh xạ thứ ↔ đài đã làm sạch, kèm nguồn và các lệch dưới ngưỡng."""

    by_weekday: dict[int, tuple[str, ...]]
    by_station: dict[str, tuple[int, ...]]
    source: str  # "db" | "fallback" | "db+fallback"
    n_draws: int
    anomalies: tuple[tuple[str, int, int], ...]  # (station, weekday, count)

    def stations_on(self, weekday: int) -> tuple[str, ...]:
        sts = self.by_weekday.get(weekday)
        if sts:
            return sts
        return FALLBACK_STATIONS_BY_WEEKDAY.get(weekday, ())

    def weekdays_for(self, station: str) -> tuple[int, ...]:
        wds = self.by_station.get(station)
        if wds:
            return wds
        found = tuple(
            w for w, sts in FALLBACK_STATIONS_BY_WEEKDAY.items() if station in sts
        )
        return found

    def all_weekdays(self) -> tuple[int, ...]:
        return tuple(w for w in range(7) if self.stations_on(w))


def _name_key(code: str) -> str:
    return CODE_TO_NAME.get(code, code)


def schedule_from_pairs(pairs: list[tuple[str, str]]) -> WeekdaySchedule:
    """pairs = (draw_date ISO, station_code)."""
    by_st_wd: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for iso, code in pairs:
        try:
            wd = date.fromisoformat(iso).weekday()
        except ValueError:
            continue
        if not code:
            continue
        by_st_wd[str(code)][wd] += 1

    if not by_st_wd:
        return WeekdaySchedule(
            by_weekday={w: sts for w, sts in FALLBACK_STATIONS_BY_WEEKDAY.items()},
            by_station=_invert(FALLBACK_STATIONS_BY_WEEKDAY),
            source="fallback",
            n_draws=0,
            anomalies=(),
        )

    regular: dict[str, list[int]] = {}
    anomalies: list[tuple[str, int, int]] = []
    n_draws = 0
    for st, counts in by_st_wd.items():
        total = sum(counts.values())
        n_draws += total
        thresh = max(MIN_DRAWS, SHARE * total)
        days = []
        for wd, n in sorted(counts.items()):
            if n >= thresh:
                days.append(wd)
            else:
                anomalies.append((st, wd, n))
        if not days:
            # không đủ ngưỡng: lấy thứ có nhiều lượt nhất, rồi dự phòng
            days = [max(counts, key=counts.get)]
        regular[st] = days

    by_weekday: dict[int, list[str]] = {w: [] for w in range(7)}
    for st, days in regular.items():
        for w in days:
            by_weekday[w].append(st)

    used_fallback = False
    out_wd: dict[int, tuple[str, ...]] = {}
    for w in range(7):
        if by_weekday[w]:
            out_wd[w] = tuple(sorted(by_weekday[w], key=_name_key))
        else:
            out_wd[w] = FALLBACK_STATIONS_BY_WEEKDAY[w]
            used_fallback = True

    by_station = {st: tuple(days) for st, days in regular.items()}
    # đài có trong lịch dự phòng nhưng chưa có trong DB
    for w, sts in FALLBACK_STATIONS_BY_WEEKDAY.items():
        for st in sts:
            if st not in by_station:
                by_station[st] = tuple(
                    d for d, codes in FALLBACK_STATIONS_BY_WEEKDAY.items() if st in codes
                )
                used_fallback = True

    source = "db+fallback" if used_fallback else "db"
    anomalies.sort(key=lambda t: (t[0], t[1]))
    return WeekdaySchedule(
        by_weekday=out_wd,
        by_station=by_station,
        source=source,
        n_draws=n_draws,
        anomalies=tuple(anomalies),
    )


def _invert(by_wd: dict[int, tuple[str, ...]]) -> dict[str, tuple[int, ...]]:
    out: dict[str, list[int]] = defaultdict(list)
    for w, sts in by_wd.items():
        for st in sts:
            out[st].append(w)
    return {st: tuple(days) for st, days in out.items()}


def load_schedule(conn: sqlite3.Connection) -> WeekdaySchedule:
    rows = conn.execute(
        "SELECT draw_date, station_code FROM xsmn_draw ORDER BY draw_date, station_code"
    ).fetchall()
    pairs = []
    for r in rows:
        if isinstance(r, sqlite3.Row) or hasattr(r, "keys"):
            pairs.append((r["draw_date"], r["station_code"]))
        else:
            pairs.append((r[0], r[1]))
    return schedule_from_pairs(pairs)


def mega_weekdays_from_dates(dates: list[str]) -> tuple[int, ...]:
    """Các thứ Mega có trong dữ liệu, cắt về Tư/Sáu/CN; rỗng thì dùng lịch dự phòng."""
    seen = set()
    for iso in dates:
        try:
            w = date.fromisoformat(iso).weekday()
        except ValueError:
            continue
        if w in MEGA_WEEKDAYS:
            seen.add(w)
    if not seen:
        return MEGA_WEEKDAYS
    return tuple(w for w in MEGA_WEEKDAYS if w in seen)
