# -*- coding: utf-8 -*-
"""Tám quẻ đơn (bát quái) — số Tiên Thiên và Hậu Thiên theo truyền thống.

Nguồn số:
- Tiên Thiên (Phục Hy, thứ tự nhị phân quen dùng): Càn 1, Đoài 2, Ly 3, Chấn 4,
  Tốn 5, Khảm 6, Cấn 7, Khôn 8.
- Hậu Thiên (Văn Vương) gắn Lạc Thư: Khảm 1, Khôn 2, Chấn 3, Tốn 4, (Trung 5),
  Càn 6, Đoài 7, Cấn 8, Ly 9. Quẻ đơn không mang số 5 (trung cung).

Vạch: từ dưới lên, 1 = dương (nét liền), 0 = âm (nét đứt). Đây là quy ước
chuẩn khi chồng quẻ (nội quái = 3 vạch dưới, ngoại quái = 3 vạch trên).
"""
from __future__ import annotations

# key, chữ Hán, Hán Việt, tượng, hành, vạch dưới→trên, tiên_thiên, hậu_thiên
TRIGRAMS: dict[str, dict] = {
    "qian": {
        "key": "qian",
        "han": "乾",
        "hv": "Càn",
        "symbol": "Thiên",
        "figure": "☰",
        "element": "Kim",
        "lines": (1, 1, 1),
        "tien_thien": 1,
        "hau_thien": 6,
    },
    "dui": {
        "key": "dui",
        "han": "兌",
        "hv": "Đoài",
        "symbol": "Trạch",
        "figure": "☱",
        "element": "Kim",
        "lines": (1, 1, 0),
        "tien_thien": 2,
        "hau_thien": 7,
    },
    "li": {
        "key": "li",
        "han": "離",
        "hv": "Ly",
        "symbol": "Hỏa",
        "figure": "☲",
        "element": "Hỏa",
        "lines": (1, 0, 1),
        "tien_thien": 3,
        "hau_thien": 9,
    },
    "zhen": {
        "key": "zhen",
        "han": "震",
        "hv": "Chấn",
        "symbol": "Lôi",
        "figure": "☳",
        "element": "Mộc",
        "lines": (1, 0, 0),
        "tien_thien": 4,
        "hau_thien": 3,
    },
    "xun": {
        "key": "xun",
        "han": "巽",
        "hv": "Tốn",
        "symbol": "Phong",
        "figure": "☴",
        "element": "Mộc",
        "lines": (0, 1, 1),
        "tien_thien": 5,
        "hau_thien": 4,
    },
    "kan": {
        "key": "kan",
        "han": "坎",
        "hv": "Khảm",
        "symbol": "Thủy",
        "figure": "☵",
        "element": "Thủy",
        "lines": (0, 1, 0),
        "tien_thien": 6,
        "hau_thien": 1,
    },
    "gen": {
        "key": "gen",
        "han": "艮",
        "hv": "Cấn",
        "symbol": "Sơn",
        "figure": "☶",
        "element": "Thổ",
        "lines": (0, 0, 1),
        "tien_thien": 7,
        "hau_thien": 8,
    },
    "kun": {
        "key": "kun",
        "han": "坤",
        "hv": "Khôn",
        "symbol": "Địa",
        "figure": "☷",
        "element": "Thổ",
        "lines": (0, 0, 0),
        "tien_thien": 8,
        "hau_thien": 2,
    },
}

# Trung cung Lạc Thư — không phải một quẻ đơn; ghi chú để không nhầm số 5.
LAC_THU_CENTER = 5


def lines_to_key(lines: tuple[int, int, int]) -> str:
    for k, t in TRIGRAMS.items():
        if t["lines"] == tuple(lines):
            return k
    raise KeyError("Không khớp quẻ đơn: %s" % (lines,))


def tien_thien_map() -> dict[str, int]:
    return {k: v["tien_thien"] for k, v in TRIGRAMS.items()}


def hau_thien_map() -> dict[str, int]:
    return {k: v["hau_thien"] for k, v in TRIGRAMS.items()}
