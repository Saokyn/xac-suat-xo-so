"""Giờ Việt Nam (UTC+7). Dùng Asia/Ho_Chi_Minh, fallback UTC+7."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7), name="UTC+7")

try:
    from zoneinfo import ZoneInfo

    for _key in ("Asia/Ho_Chi_Minh", "Asia/Saigon"):
        try:
            VN_TZ = ZoneInfo(_key)  # type: ignore[assignment]
            break
        except Exception:
            continue
except Exception:
    pass


def now_vn() -> datetime:
    return datetime.now(VN_TZ)


def today_vn() -> date:
    return now_vn().date()


def last_complete_xsmn_date(now: datetime | None = None) -> date:
    """Chỉ tính ngày hôm nay sau 16:45 giờ VN (kết quả thường xong khoảng 16:15–16:30)."""
    now = now or now_vn()
    if now.tzinfo is None:
        now = now.replace(tzinfo=VN_TZ)
    else:
        now = now.astimezone(VN_TZ)
    cutoff = datetime.combine(now.date(), time(16, 45), tzinfo=VN_TZ)
    return now.date() if now >= cutoff else now.date() - timedelta(days=1)
