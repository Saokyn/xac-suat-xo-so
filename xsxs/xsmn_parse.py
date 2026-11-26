"""Tách số giải và kiểm tra số chữ số / số lượt giải."""
from __future__ import annotations

import re
from html import unescape

# (số chữ số, số lượt). GDB: 5 (trước ~2016?) hoặc 6.
PRIZE_SPEC = {
    "G8": (2, 1),
    "G7": (3, 1),
    "G6": (4, 3),
    "G5": (4, 1),
    "G4": (5, 7),
    "G3": (5, 2),
    "G2": (5, 1),
    "G1": (5, 1),
    "GDB": ((5, 6), 1),
}
PRIZE_ORDER = ["G8", "G7", "G6", "G5", "G4", "G3", "G2", "G1", "GDB"]


def parse_prize_cell(html: str) -> list[str]:
    text = unescape(html or "")
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;", " ", text)
    return re.findall(r"\d+", text)


def prizes_from_cells(cells: dict) -> dict:
    return {k: list(v) for k, v in cells.items()}


def validate_station_prizes(prizes: dict) -> list[str]:
    """Trả về danh sách cảnh báo (rỗng = đạt 18 giải, đúng số chữ số)."""
    warnings = []
    total = 0
    for key in PRIZE_ORDER:
        vals = prizes.get(key) or []
        total += len(vals)
        spec_len, spec_n = PRIZE_SPEC[key]
        if len(vals) != spec_n:
            warnings.append(f"{key}: có {len(vals)} số, kỳ vọng {spec_n}")
        for v in vals:
            if key == "GDB":
                if len(v) not in spec_len:
                    warnings.append(f"{key}={v}: {len(v)} chữ số, kỳ vọng 5 hoặc 6")
            else:
                if len(v) != spec_len:
                    warnings.append(f"{key}={v}: {len(v)} chữ số, kỳ vọng {spec_len}")
    if total != 18:
        warnings.append(f"Tổng {total} giải, kỳ vọng 18")
    return warnings


def last_two(value: str) -> str | None:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) < 2:
        return None
    return digits[-2:]
