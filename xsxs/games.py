# -*- coding: utf-8 -*-
"""Danh mục các trò Vietlott ngoài Mega 6/45: luật chơi, xác suất thật, lịch quay.

Luật và cơ cấu giải theo công bố của Vietlott (vietlott.vn, info.vietlott-sms.vn),
đối chiếu VnExpress (Lotto 5/35). Xác suất tính bằng tổ hợp, không làm tròn đẹp.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


def _c(n: int, k: int) -> int:
    return math.comb(n, k)


def _grp(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


@dataclass(frozen=True)
class GameSpec:
    key: str
    name: str
    kind: str  # pick | 3d | keno | bingo
    n_symbols: int  # số ký hiệu của chuỗi phân tích chính
    offset: int  # ký hiệu nhỏ nhất (1 cho 1–55, 0 cho 000–999)
    k_draw: int  # số giá trị mỗi kỳ (6, 5, 20, 20, 3)
    with_replacement: bool  # 3D, Bingo18: có thể lặp trong một kỳ
    k_pred: int  # số ký hiệu dự đoán mỗi kỳ
    jsonl: str  # tên file ở vietvudanh/vietlott-data/data/
    weekdays: tuple[int, ...] = ()  # Thứ 2 = 0
    draw_times: tuple[str, ...] = ()  # "18:00"
    interval_min: int | None = None  # trò quay nhanh
    fast: bool = False  # Keno, Bingo18: giới hạn lưu theo số ngày
    bonus_n: int | None = None  # 5/35: số đặc biệt 1–12; 6/55: số Power
    bonus_label: str = ""
    recency_halflife: float = 100.0
    min_hist: int = 100
    rules: tuple[str, ...] = ()
    odds: tuple[tuple[str, str], ...] = ()
    sources_note: str = ""
    labels_width: int = 2
    extra: dict = field(default_factory=dict)

    @property
    def p_present(self) -> float:
        """P(một ký hiệu cố định có mặt trong kỳ) — mức «ngẫu nhiên» cho backtest."""
        if self.with_replacement:
            return 1.0 - (1.0 - 1.0 / self.n_symbols) ** self.k_draw
        return self.k_draw / self.n_symbols

    @property
    def chance_matches(self) -> float:
        """Số trùng kỳ vọng nếu chọn k_pred ký hiệu ngẫu nhiên."""
        return self.k_pred * self.p_present

    def label(self, sym: int) -> str:
        return str(sym).zfill(self.labels_width)

    def schedule_text(self) -> str:
        if self.interval_min:
            return f"quay khoảng {self.interval_min} phút/kỳ trong ngày"
        names = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")
        if len(self.weekdays) == 7:
            days = "hằng ngày"
        else:
            days = ", ".join(names[w] for w in self.weekdays)
        return f"{days}, {' và '.join(self.draw_times)}"


def _odds_655() -> tuple[tuple[str, str], ...]:
    tot = _c(55, 6)
    p5 = _c(6, 5) * _c(49, 1)
    p4 = _c(6, 4) * _c(49, 2)
    p3 = _c(6, 3) * _c(49, 3)
    # Jackpot 2: 5 số trùng + số Power trùng (số Power là 1 trong 49 số còn lại)
    j2 = _c(6, 5) * 1
    return (
        ("Jackpot 1 (trùng 6 số)", f"1 / {_grp(tot)}"),
        ("Jackpot 2 (5 số + số Power)", f"1 / {_grp(round(tot / j2))}"),
        ("Giải Nhất (trùng 5 số)", f"1 / {_grp(round(tot / (p5 - j2)))}"),
        ("Giải Nhì (trùng 4 số)", f"1 / {_grp(round(tot / p4))}"),
        ("Giải Ba (trùng 3 số)", f"1 / {_grp(round(tot / p3))}"),
    )


def _odds_535() -> tuple[tuple[str, str], ...]:
    tot = _c(35, 5) * 12
    m4 = 5 * 30
    m3 = 10 * _c(30, 2)
    m012 = _c(35, 5) - 1 - m4 - m3
    return (
        ("Độc đắc (5 số + số đặc biệt)", f"1 / {_grp(tot)}"),
        ("Nhất (5 số)", f"1 / {_grp(round(tot / 11))}"),
        ("Nhì (4 số + đặc biệt)", f"1 / {_grp(round(tot / m4))}"),
        ("Ba (4 số)", f"1 / {_grp(round(tot / (m4 * 11)))}"),
        ("Tư (3 số + đặc biệt)", f"1 / {_grp(round(tot / m3))}"),
        ("Năm (3 số)", f"1 / {_grp(round(tot / (m3 * 11)))}"),
        ("Khuyến khích (chỉ trùng số đặc biệt)", f"1 / {format(tot / m012, '.1f').replace('.', ',')}"),
    )


def _odds_3d() -> tuple[tuple[str, str], ...]:
    # mỗi bộ ba số quay độc lập trong 000–999
    def p_any(m: int) -> float:
        return 1.0 - (0.999 ** m)

    def fmt(p: float) -> str:
        return f"≈ 1 / {_grp(round(1 / p))}"

    return (
        ("Max 3D — Đặc biệt (trùng 1 trong 2 số)", fmt(p_any(2))),
        ("Max 3D — Nhất (1 trong 4 số)", fmt(p_any(4))),
        ("Max 3D — Nhì (1 trong 6 số)", fmt(p_any(6))),
        ("Max 3D — Ba (1 trong 8 số)", fmt(p_any(8))),
        ("Max 3D — trúng ít nhất một giải", fmt(p_any(20))),
        ("Max 3D+ — Đặc biệt (2 số trùng 2 số Đặc biệt)", "≈ 1 / 500.000"),
        ("Max 3D+ — có ít nhất 1 số trong 20 số", "≈ 1 / 26"),
    )


def _odds_3dpro() -> tuple[tuple[str, str], ...]:
    return (
        ("Đặc biệt (2 số trùng 2 số Đặc biệt, đúng thứ tự)", "≈ 1 / 1.000.000"),
        ("Phụ Đặc biệt (đảo thứ tự)", "≈ 1 / 1.000.000"),
        ("Có ít nhất 1 số trong 20 số", "≈ 1 / 26"),
    )


def keno_hit_prob(spots: int, hits: int) -> float:
    """Keno: chọn `spots` số, P(trùng đúng `hits` số) khi quay 20/80."""
    return _c(20, hits) * _c(60, spots - hits) / _c(80, spots)


def _odds_keno() -> tuple[tuple[str, str], ...]:
    rows = []
    for spots in (1, 2, 5, 8, 10):
        p = keno_hit_prob(spots, spots)
        rows.append((f"Bậc {spots}: trùng đủ {spots} số", f"1 / {_grp(round(1 / p))}"))
    rows.append(("Bậc 10: trùng 0 số (cũng có thưởng)", f"1 / {format(1 / keno_hit_prob(10, 0), '.1f').replace('.', ',')}"))
    rows.append(("Trung bình chọn 10 số trùng", "2,5 số"))
    return tuple(rows)


def bingo_total_probs() -> dict[int, float]:
    out = {s: 0 for s in range(3, 19)}
    for a in range(1, 7):
        for b in range(1, 7):
            for c in range(1, 7):
                out[a + b + c] += 1
    return {s: v / 216 for s, v in out.items()}


def _odds_bingo() -> tuple[tuple[str, str], ...]:
    tp = bingo_total_probs()
    return (
        ("Chọn 1 số: số đó có mặt", "91/216 ≈ 42,1%"),
        ("Hai số trùng nhau (chọn trước)", "16/216 ≈ 7,4%"),
        ("Ba số trùng bất kỳ", "6/216 ≈ 2,8%"),
        ("Ba số trùng chính xác", "1/216 ≈ 0,46%"),
        ("Tổng 3 hoặc 18", "1/216 mỗi tổng"),
        ("Tổng 10 hoặc 11", f"27/216 = {format(tp[10] * 100, '.1f').replace('.', ',')}% mỗi tổng"),
        ("Nhỏ (≤ 9) / Hòa (10–11) / Lớn (≥ 12)", "37,5% / 25% / 37,5%"),
    )


GAMES: dict[str, GameSpec] = {
    "power655": GameSpec(
        key="power655",
        name="Power 6/55",
        kind="pick",
        n_symbols=55,
        offset=1,
        k_draw=6,
        with_replacement=False,
        k_pred=6,
        jsonl="power655.jsonl",
        weekdays=(1, 3, 5),
        draw_times=("18:00",),
        bonus_n=55,
        bonus_label="số Power",
        rules=(
            "Chọn 6 số khác nhau từ 01 đến 55. Mỗi kỳ quay 6 số chính và 1 số Power "
            "(lấy từ 49 số còn lại).",
            "Jackpot 1: trùng 6 số chính. Jackpot 2: trùng 5 số chính và số Power.",
        ),
        odds=_odds_655(),
        sources_note="vietlott.vn (AjaxPro), ketquadientoan.com, GitHub vietvudanh/vietlott-data — đủ từ kỳ 00001 (01/08/2017).",
    ),
    "lotto535": GameSpec(
        key="lotto535",
        name="Lotto 5/35",
        kind="pick",
        n_symbols=35,
        offset=1,
        k_draw=5,
        with_replacement=False,
        k_pred=5,
        jsonl="power535.jsonl",
        weekdays=(0, 1, 2, 3, 4, 5, 6),
        draw_times=("13:00", "21:00"),
        bonus_n=12,
        bonus_label="số đặc biệt",
        rules=(
            "Chọn 5 số chính từ 01 đến 35 và 1 số đặc biệt từ 01 đến 12. Hai nhóm quay độc lập.",
            "Quay 2 kỳ mỗi ngày (13:00 và 21:00). Độc đắc: trùng 5 số chính và số đặc biệt.",
        ),
        odds=_odds_535(),
        sources_note="vietlott.vn (AjaxPro), ketquadientoan.com, GitHub vietvudanh/vietlott-data — từ kỳ 00001 (29/06/2025).",
    ),
    "max3d": GameSpec(
        key="max3d",
        name="Max 3D / 3D+",
        kind="3d",
        n_symbols=1000,
        offset=0,
        k_draw=20,
        with_replacement=True,
        k_pred=10,
        jsonl="3d.jsonl",
        weekdays=(0, 2, 4),
        draw_times=("18:00",),
        recency_halflife=200.0,
        labels_width=3,
        rules=(
            "Mỗi kỳ quay 20 bộ ba số (000–999): 2 số giải Đặc biệt, 4 Nhất, 6 Nhì, 8 Ba.",
            "Max 3D: chọn 1 bộ ba số. Max 3D+: chọn 2 bộ ba số và dùng chung kết quả của Max 3D "
            "(không có kỳ quay riêng).",
        ),
        odds=_odds_3d(),
        sources_note="GitHub vietvudanh/vietlott-data (3d.jsonl) — từ kỳ 00001 (22/04/2019). Max 3D+ dùng chung kết quả Max 3D.",
    ),
    "max3dpro": GameSpec(
        key="max3dpro",
        name="Max 3D Pro",
        kind="3d",
        n_symbols=1000,
        offset=0,
        k_draw=20,
        with_replacement=True,
        k_pred=10,
        jsonl="3d_pro.jsonl",
        weekdays=(1, 3, 5),
        draw_times=("18:00",),
        recency_halflife=200.0,
        labels_width=3,
        rules=(
            "Chọn 2 bộ ba số (000–999). Mỗi kỳ quay 20 bộ ba số: 2 Đặc biệt, 4 Nhất, 6 Nhì, 8 Ba.",
            "Đặc biệt: 2 số trùng 2 số Đặc biệt đúng thứ tự; đảo thứ tự là Phụ Đặc biệt.",
        ),
        odds=_odds_3dpro(),
        sources_note="GitHub vietvudanh/vietlott-data (3d_pro.jsonl) — từ kỳ 00001 (14/09/2021).",
    ),
    "keno": GameSpec(
        key="keno",
        name="Keno",
        kind="keno",
        n_symbols=80,
        offset=1,
        k_draw=20,
        with_replacement=False,
        k_pred=10,
        jsonl="keno.jsonl",
        interval_min=10,
        fast=True,
        recency_halflife=300.0,
        min_hist=300,
        rules=(
            "Mỗi kỳ quay 20 số khác nhau từ 01 đến 80, khoảng 10 phút/kỳ (6:00–21:55).",
            "Người chơi chọn 1–10 số (bậc 1–10); thưởng theo số trùng. Ở đây dự đoán 10 số (bậc 10).",
        ),
        odds=_odds_keno(),
        sources_note="GitHub vietvudanh/vietlott-data (keno.jsonl): có từ 04/12/2022 nhưng thiếu nhiều kỳ cũ; các tháng gần đây đầy đủ.",
    ),
    "bingo18": GameSpec(
        key="bingo18",
        name="Bingo18",
        kind="bingo",
        n_symbols=6,
        offset=1,
        k_draw=3,
        with_replacement=True,
        k_pred=1,
        jsonl="bingo18.jsonl",
        interval_min=6,
        fast=True,
        recency_halflife=300.0,
        min_hist=300,
        labels_width=1,
        rules=(
            "Mỗi kỳ quay 3 số, mỗi số từ 1 đến 6 (như 3 xúc xắc), 6 phút/kỳ, 159 kỳ/ngày.",
            "Cách chơi: chọn 1 số, hai/ba số trùng, tổng 3–18, Lớn/Hòa/Nhỏ. Ở đây dự đoán 1 số (cách «chọn số»).",
        ),
        odds=_odds_bingo(),
        sources_note="GitHub vietvudanh/vietlott-data (bingo18.jsonl): từ 03/12/2024, thiếu khoảng 11% kỳ cũ; các tháng gần đây đầy đủ.",
    ),
}

GAME_ORDER = ("power655", "lotto535", "max3d", "max3dpro", "keno", "bingo18")

# Trò dùng trong lịch sử dự đoán (kể cả Mega và miền Nam)
HISTORY_GAMES: dict[str, str] = {
    "mega": "Mega 6/45",
    **{k: GAMES[k].name for k in GAME_ORDER},
    "mn_lo2": "Miền Nam — lô 2 số GĐB",
    "mn_gdb6": "Miền Nam — GĐB 6 chữ số",
}

DEFAULT_FAST_CAP_DAYS = 60
FAST_CAP_CHOICES = (14, 30, 60, 90, 180, 365)


def next_scheduled(spec: GameSpec, last_date: str, last_slot: int | None = None) -> tuple[str, str]:
    """(ngày ISO, giờ) của kỳ kế tiếp sau kỳ cuối cùng đã có.

    last_slot: chỉ số giờ quay của kỳ cuối trong ngày (Lotto 5/35: 0 = 13:00, 1 = 21:00).
    """
    d = date.fromisoformat(last_date)
    times = spec.draw_times or ("",)
    if len(times) > 1 and last_slot is not None and last_slot + 1 < len(times):
        return d.isoformat(), times[last_slot + 1]
    for i in range(1, 15):
        nd = d + timedelta(days=i)
        if not spec.weekdays or nd.weekday() in spec.weekdays:
            return nd.isoformat(), times[0]
    return (d + timedelta(days=1)).isoformat(), times[0]


def next_draw_id(last_id: str) -> str:
    digits = "".join(ch for ch in str(last_id) if ch.isdigit())
    if not digits:
        return ""
    return str(int(digits) + 1).zfill(len(digits))


def draw_moment(iso: str, hhmm: str) -> datetime | None:
    try:
        h, m = (int(x) for x in hhmm.split(":"))
        return datetime.fromisoformat(iso).replace(hour=h, minute=m)
    except Exception:
        return None
