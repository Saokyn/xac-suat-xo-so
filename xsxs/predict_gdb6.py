# -*- coding: utf-8 -*-
"""Dự đoán giải Đặc biệt miền Nam theo 6 hàng chữ số (đơn vị…trăm nghìn).

Chỉ dùng các GDB đúng 6 chữ số. Các GDB 5 chữ số cũ bị loại, không đệm 0
phía trước — đệm 0 sẽ làm hàng trăm nghìn lệch về 0 một cách giả tạo.
Xổ số được thiết kế để ngẫu nhiên; đây là ước lượng tần suất đã làm mượt Bayes về 10%.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from itertools import product

import numpy as np

from xsxs.predict import DIRICHLET_ALPHA, WEEKDAY_VI, bayes_frequency, binomial_sf

# 0 = trái (trăm nghìn) … 5 = phải (đơn vị), đúng thứ tự viết số 6 chữ số.
POSITION_NAMES = (
    "Trăm nghìn",
    "Chục nghìn",
    "Nghìn",
    "Trăm",
    "Chục",
    "Đơn vị",
)
N_POS = 6
N_DIGIT = 10
POS_RANDOM = 0.1
FULL_RANDOM = 1.0 / 1_000_000
MIN_HIST = 100
# Số phương án (gồm số chính = tích argmax).
N_ALTERNATIVES = 5
# Khi liệt kê phương án, lấy tối đa 4 chữ số hàng đầu mỗi hàng (4^6 = 4096).
ALT_DIGITS = 4

GDB6_NOTE = (
    "Xổ số được thiết kế để ngẫu nhiên. Xác suất từng hàng được làm mượt Bayes về 10% "
    "(Laplace, α = 1). Số dự đoán ghép chữ số modal của từng hàng; tích xác suất giả định "
    "các hàng độc lập — chỉ để so sánh, không phải xác suất thật của cả dãy 6 chữ số. "
    "p nhị thức một phía (H1: tỉ lệ trúng > ngẫu nhiên) trên mẫu quá khứ không phải công cụ bắt số."
)


@dataclass(frozen=True)
class Gdb6Row:
    draw_date: str
    station: str
    weekday: int
    digits: tuple[int, int, int, int, int, int]


@dataclass
class Gdb6PosBacktest:
    name: str
    n_trials: int
    hits: int
    hit_rate: float
    random_rate: float
    p_value: float


@dataclass
class Gdb6Backtest:
    n_trials: int
    min_hist: int
    positions: list[Gdb6PosBacktest]
    full_hits: int
    full_rate: float
    full_random: float
    full_p_value: float
    enough: bool


@dataclass
class Gdb6Sample:
    rows: tuple[Gdb6Row, ...]
    n_excluded_5: int
    first_5: str | None
    last_5: str | None
    first_6: str | None
    last_6: str | None
    _bt_cache: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def n(self) -> int:
        return len(self.rows)

    def stations_on_weekday(self, weekday: int) -> list[str]:
        seen: dict[str, None] = {}
        for r in self.rows:
            if r.weekday == weekday:
                seen.setdefault(r.station, None)
        return sorted(seen)

    def default_weekday(self) -> int | None:
        return self.rows[-1].weekday if self.rows else None


@dataclass
class Gdb6View:
    sample: Gdb6Sample
    weekday: int | None
    station: str | None
    filter_label: str
    n: int
    counts: np.ndarray
    probs: np.ndarray
    predicted: str
    pred_digits: tuple[int, ...]
    pred_probs: tuple[float, ...]
    joint_p: float
    alternatives: list[tuple[str, float]]
    backtest: Gdb6Backtest
    overall_backtest: Gdb6Backtest


def parse_gdb_digits(value: str) -> tuple[int, ...] | None:
    """Trả về 6 chữ số nếu là GDB 6 chữ số; None nếu 5 chữ số hoặc không hợp lệ."""
    s = str(value).strip()
    if len(s) == 5 and s.isdigit():
        return None  # loại, không đệm
    if len(s) == 6 and s.isdigit():
        return tuple(int(ch) for ch in s)
    return None


def load_gdb6_sample(conn: sqlite3.Connection) -> Gdb6Sample:
    raw = conn.execute(
        "SELECT draw_date, station_code, value FROM xsmn_prize "
        "WHERE prize='GDB' ORDER BY draw_date, station_code, position"
    ).fetchall()
    rows: list[Gdb6Row] = []
    n5 = 0
    first_5 = last_5 = None
    first_6 = last_6 = None
    for rec in raw:
        if isinstance(rec, sqlite3.Row) or hasattr(rec, "keys"):
            d, st, val = rec["draw_date"], rec["station_code"], rec["value"]
        else:
            d, st, val = rec[0], rec[1], rec[2]
        digits = parse_gdb_digits(val)
        if digits is None:
            if str(val).strip().isdigit() and len(str(val).strip()) == 5:
                n5 += 1
                if first_5 is None:
                    first_5 = d
                last_5 = d
            continue
        wd = date.fromisoformat(d).weekday()
        rows.append(Gdb6Row(d, str(st), wd, digits))  # type: ignore[arg-type]
        if first_6 is None:
            first_6 = d
        last_6 = d
    return Gdb6Sample(
        rows=tuple(rows),
        n_excluded_5=n5,
        first_5=first_5,
        last_5=last_5,
        first_6=first_6,
        last_6=last_6,
    )


def _matches(
    row: Gdb6Row,
    weekday: int | None,
    station: str | None,
    allowed_stations: tuple[str, ...] | list[str] | set[str] | None = None,
) -> bool:
    if weekday is not None and row.weekday != weekday:
        return False
    if station is not None and row.station != station:
        return False
    if allowed_stations is not None and row.station not in allowed_stations:
        return False
    return True


def digit_counts(
    rows: tuple[Gdb6Row, ...] | list[Gdb6Row],
    weekday: int | None = None,
    station: str | None = None,
    allowed_stations: tuple[str, ...] | list[str] | set[str] | None = None,
) -> np.ndarray:
    counts = np.zeros((N_POS, N_DIGIT), dtype=np.float64)
    for row in rows:
        if not _matches(row, weekday, station, allowed_stations):
            continue
        for pos, dig in enumerate(row.digits):
            counts[pos, dig] += 1
    return counts


def digit_probs(counts: np.ndarray, alpha: float = DIRICHLET_ALPHA) -> np.ndarray:
    """Làm mượt Bayes từng hàng về 10%."""
    counts = np.asarray(counts, dtype=np.float64)
    out = np.empty_like(counts)
    for pos in range(counts.shape[0]):
        out[pos] = bayes_frequency(counts[pos], alpha=alpha)
    return out


def predicted_digits(probs: np.ndarray) -> tuple[int, ...]:
    """Chữ số modal mỗi hàng; hòa thì lấy chữ số nhỏ hơn (ổn định)."""
    out = []
    for pos in range(probs.shape[0]):
        order = np.lexsort((np.arange(N_DIGIT), -probs[pos]))
        out.append(int(order[0]))
    return tuple(out)


def format_number(digits: tuple[int, ...] | list[int]) -> str:
    return "".join(str(int(d)) for d in digits)


def top_alternatives(probs: np.ndarray, k: int = N_ALTERNATIVES) -> list[tuple[str, float]]:
    """Các dãy 6 chữ số có tích xác suất (độc lập) cao nhất."""
    cands: list[list[tuple[int, float]]] = []
    for pos in range(N_POS):
        order = np.lexsort((np.arange(N_DIGIT), -probs[pos]))
        cands.append([(int(i), float(probs[pos, i])) for i in order[:ALT_DIGITS]])
    scored: dict[str, float] = {}
    for combo in product(*cands):
        digits = tuple(d for d, _ in combo)
        p = 1.0
        for _, pi in combo:
            p *= pi
        key = format_number(digits)
        if key not in scored or p > scored[key]:
            scored[key] = p
    ranked = sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))
    return ranked[:k]


def walk_forward_gdb6(
    rows: tuple[Gdb6Row, ...] | list[Gdb6Row],
    weekday: int | None = None,
    station: str | None = None,
    min_hist: int = MIN_HIST,
    alpha: float = DIRICHLET_ALPHA,
    allowed_stations: tuple[str, ...] | list[str] | set[str] | None = None,
) -> Gdb6Backtest:
    """Walk-forward: chỉ dùng các lượt khớp bộ lọc; cập nhật sau mỗi lần đoán."""
    counts = np.zeros((N_POS, N_DIGIT), dtype=np.float64)
    n_hist = 0
    hits = np.zeros(N_POS, dtype=np.int64)
    full_hits = 0
    trials = 0
    for row in rows:
        if not _matches(row, weekday, station, allowed_stations):
            continue
        if n_hist >= min_hist:
            trials += 1
            probs = digit_probs(counts, alpha=alpha)
            pred = predicted_digits(probs)
            ok = 0
            for pos in range(N_POS):
                if pred[pos] == row.digits[pos]:
                    hits[pos] += 1
                    ok += 1
            if ok == N_POS:
                full_hits += 1
        for pos, dig in enumerate(row.digits):
            counts[pos, dig] += 1
        n_hist += 1

    enough = trials > 0
    positions = []
    for pos in range(N_POS):
        h = int(hits[pos])
        rate = (h / trials) if trials else 0.0
        pv = binomial_sf(h, trials, POS_RANDOM) if trials else 1.0
        positions.append(
            Gdb6PosBacktest(
                name=POSITION_NAMES[pos],
                n_trials=trials,
                hits=h,
                hit_rate=rate,
                random_rate=POS_RANDOM,
                p_value=pv,
            )
        )
    full_rate = (full_hits / trials) if trials else 0.0
    full_p = binomial_sf(full_hits, trials, FULL_RANDOM) if trials else 1.0
    return Gdb6Backtest(
        n_trials=trials,
        min_hist=min_hist,
        positions=positions,
        full_hits=int(full_hits),
        full_rate=full_rate,
        full_random=FULL_RANDOM,
        full_p_value=full_p,
        enough=enough,
    )


def _filter_label(weekday: int | None, station: str | None, station_name: str | None = None) -> str:
    wd = WEEKDAY_VI[weekday] if weekday is not None else "mọi thứ"
    if station is None:
        if weekday is None:
            return "mọi thứ, mọi đài"
        return f"Tất cả đài ngày {wd}"
    name = station_name or station
    if weekday is None:
        return f"đài {name}, mọi thứ"
    return f"{name} · {wd}"


def make_view(
    sample: Gdb6Sample,
    weekday: int | None,
    station: str | None,
    station_name: str | None = None,
    alpha: float = DIRICHLET_ALPHA,
    allowed_stations: tuple[str, ...] | list[str] | set[str] | None = None,
) -> Gdb6View:
    counts = digit_counts(
        sample.rows, weekday=weekday, station=station, allowed_stations=allowed_stations
    )
    n = int(counts[0].sum())
    probs = digit_probs(counts, alpha=alpha)
    pred = predicted_digits(probs)
    pred_p = tuple(float(probs[i, pred[i]]) for i in range(N_POS))
    joint = 1.0
    for p in pred_p:
        joint *= p
    alts = top_alternatives(probs, k=N_ALTERNATIVES)
    allowed_key = tuple(sorted(allowed_stations)) if allowed_stations is not None else None
    key = (weekday, station, allowed_key, MIN_HIST, alpha)
    if key not in sample._bt_cache:
        sample._bt_cache[key] = walk_forward_gdb6(
            sample.rows,
            weekday=weekday,
            station=station,
            min_hist=MIN_HIST,
            alpha=alpha,
            allowed_stations=allowed_stations,
        )
    overall_key = (None, None, MIN_HIST, alpha)
    if overall_key not in sample._bt_cache:
        sample._bt_cache[overall_key] = walk_forward_gdb6(
            sample.rows, weekday=None, station=None, min_hist=MIN_HIST, alpha=alpha
        )
    return Gdb6View(
        sample=sample,
        weekday=weekday,
        station=station,
        filter_label=_filter_label(weekday, station, station_name),
        n=n,
        counts=counts,
        probs=probs,
        predicted=format_number(pred),
        pred_digits=pred,
        pred_probs=pred_p,
        joint_p=joint,
        alternatives=alts,
        backtest=sample._bt_cache[key],
        overall_backtest=sample._bt_cache[overall_key],
    )


def excluded_5_note(sample: Gdb6Sample) -> str:
    if sample.n_excluded_5 <= 0:
        return "Không có giải Đặc biệt 5 chữ số trong mẫu."
    n5 = f"{sample.n_excluded_5:,}".replace(",", ".")
    n6 = f"{sample.n:,}".replace(",", ".")
    a = _iso_vn(sample.first_5)
    b = _iso_vn(sample.last_5)
    return (
        f"Đã loại {n5} lượt giải Đặc biệt 5 chữ số (từ {a} đến {b}), không đệm số 0 phía trước "
        f"— đệm 0 sẽ làm hàng trăm nghìn lệch về 0 một cách giả tạo. "
        f"Chỉ dùng {n6} lượt đúng 6 chữ số "
        f"({_iso_vn(sample.first_6)} → {_iso_vn(sample.last_6)})."
    )


def _iso_vn(iso: str | None) -> str:
    if not iso:
        return "—"
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"
