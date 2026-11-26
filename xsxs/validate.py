"""Kiểm tra hợp lệ một kỳ Mega 6/45. Không bịa số."""
from __future__ import annotations

import re
from datetime import date, datetime


class ValidationError(ValueError):
    pass


def normalize_draw_id(raw: str) -> str:
    s = re.sub(r"[^\d]", "", raw or "")
    if not s:
        raise ValidationError("Thiếu số kỳ.")
    n = int(s)
    if n < 1 or n > 99999:
        raise ValidationError(f"Số kỳ không hợp lệ: {raw!r}.")
    return f"{n:05d}"


def parse_date(raw: str) -> str:
    s = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValidationError(f"Ngày không hợp lệ: {raw!r}. Dùng dd/mm/yyyy hoặc yyyy-mm-dd.")


def parse_numbers(raw) -> list[int]:
    if isinstance(raw, (list, tuple)):
        parts = list(raw)
    else:
        parts = re.split(r"[^\d]+", str(raw).strip())
    nums = [int(p) for p in parts if p]
    if len(nums) != 6:
        raise ValidationError("Cần đúng 6 số.")
    if any(n < 1 or n > 45 for n in nums):
        raise ValidationError("Mỗi số phải nằm trong 1–45.")
    if len(set(nums)) != 6:
        raise ValidationError("6 số phải khác nhau.")
    return sorted(nums)


def validate_draw(draw_id: str, draw_date: str, numbers) -> dict:
    did = normalize_draw_id(draw_id)
    iso = parse_date(draw_date)
    nums = parse_numbers(numbers)
    return {"draw_id": did, "draw_date": iso, "numbers": nums}


def parse_manual_lines(text: str) -> list[dict]:
    """Phân tích một hoặc nhiều dòng nhập tay.

    Ví dụ chấp nhận:
      01594, 27/11/2026, 1, 2, 3, 4, 5, 6
      01594 27/11/2026 01 02 03 04 05 06
      kỳ 01594 ngày 27/11/2026: 1-2-3-4-5-6
    """
    rows: list[dict] = []
    errors: list[str] = []
    for i, line in enumerate((text or "").splitlines(), start=1):
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        # date first if present, else id then date
        date_m = re.search(r"(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2})", raw)
        if not date_m:
            errors.append(f"Dòng {i}: không thấy ngày.")
            continue
        date_s = date_m.group(1)
        rest = (raw[: date_m.start()] + " " + raw[date_m.end() :]).strip()
        # id: first 1-5 digit token, preferably 5 digits
        id_m = re.search(r"\b(\d{1,5})\b", rest)
        if not id_m:
            errors.append(f"Dòng {i}: không thấy số kỳ.")
            continue
        # numbers: all integers except the id we already used — take from after id if id is before date leftovers
        after = rest[: id_m.start()] + " " + rest[id_m.end() :]
        try:
            rows.append(validate_draw(id_m.group(1), date_s, after))
        except ValidationError as e:
            errors.append(f"Dòng {i}: {e}")
    if errors and not rows:
        raise ValidationError("Không có dòng hợp lệ:\n" + "\n".join(errors))
    if errors:
        raise ValidationError("Một số dòng lỗi:\n" + "\n".join(errors))
    return rows


def date_iso_to_vn(iso: str) -> str:
    d = date.fromisoformat(iso)
    return d.strftime("%d/%m/%Y")
