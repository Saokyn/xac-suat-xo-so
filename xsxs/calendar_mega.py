"""Lịch quay Mega 6/45 và các ngày nghỉ đã biết (Tết, COVID).

Lịch chính thức từ kỳ 00001 (20/07/2016, Thứ Tư) đến hiện tại trong dữ liệu
đối chiếu là Thứ Tư / Thứ Sáu / Chủ Nhật — không phải Thứ Ba / Năm / CN.
"""
from __future__ import annotations

from datetime import date, timedelta

FIRST_DRAW = date(2016, 7, 20)  # kỳ 00001
MEGA_WEEKDAYS = (2, 4, 6)  # Wed, Fri, Sun (Monday=0)

# Ngày lịch (Wed/Fri/Sun) không có kỳ — đối chiếu toàn bộ seed 00001–01593.
# COVID Mega ngắn hơn miền Nam: 01–22/04/2020 và 25/07–15/08/2021.
# Các ngày Tết còn lại: thường trùng mùng 1 hoặc 30 Tết.
MEGA_NO_DRAW = frozenset(
    date.fromisoformat(s)
    for s in (
        # Tết
        "2017-01-27",
        "2018-02-16",
        "2020-01-24",
        "2021-02-12",
        "2023-01-18",
        "2023-01-22",
        "2024-02-09",
        "2025-01-29",
        # COVID 2020 (01/04–22/04/2020, các ngày lịch Wed/Fri/Sun)
        "2020-04-01",
        "2020-04-03",
        "2020-04-05",
        "2020-04-08",
        "2020-04-10",
        "2020-04-12",
        "2020-04-15",
        "2020-04-17",
        "2020-04-19",
        "2020-04-22",
        # COVID 2021 (25/07–15/08/2021)
        "2021-07-25",
        "2021-07-28",
        "2021-07-30",
        "2021-08-01",
        "2021-08-04",
        "2021-08-06",
        "2021-08-08",
        "2021-08-11",
        "2021-08-13",
        "2021-08-15",
    )
)

# Mùng 1 Tết (dương lịch) — nếu trùng ngày lịch Mega trong tương lai thì không
# coi là thiếu. (2016–2025 đã nằm trong MEGA_NO_DRAW khi có quay nghỉ.)
TET_MUNG1 = frozenset(
    date.fromisoformat(s)
    for s in (
        "2017-01-28",
        "2018-02-16",
        "2019-02-05",
        "2020-01-25",
        "2021-02-12",
        "2022-02-01",
        "2023-01-22",
        "2024-02-10",
        "2025-01-29",
        "2026-02-17",
        "2027-02-06",
        "2028-01-26",
        "2029-02-13",
        "2030-02-03",
        "2031-01-23",
        "2032-02-11",
    )
)


def is_scheduled_mega_weekday(d: date) -> bool:
    return d.weekday() in MEGA_WEEKDAYS


def is_mega_no_draw(d: date) -> bool:
    if d in MEGA_NO_DRAW:
        return True
    # mùng 1 Tết; 30 Tết (hôm trước) nếu cũng là ngày lịch
    if d in TET_MUNG1:
        return True
    if (d + timedelta(days=1)) in TET_MUNG1 and is_scheduled_mega_weekday(d):
        return True
    return False


def expected_mega_dates(until: date, since: date = FIRST_DRAW) -> list[date]:
    """Các ngày lịch Mega đã đến hạn (đã qua giờ công bố), trừ ngày nghỉ đã biết."""
    if until < since:
        return []
    out: list[date] = []
    d = since
    while d <= until:
        if is_scheduled_mega_weekday(d) and not is_mega_no_draw(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def last_expected_mega_date(until: date) -> date | None:
    d = until
    for _ in range(21):
        if d >= FIRST_DRAW and is_scheduled_mega_weekday(d) and not is_mega_no_draw(d):
            return d
        d -= timedelta(days=1)
    return None
