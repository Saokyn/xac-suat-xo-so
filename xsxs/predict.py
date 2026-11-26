"""Mô hình xác suất (lớp 3): đều, Bayes tần suất, gần đây, Markov — chỉ numpy.

Đây là ước lượng thống kê trên dữ liệu đã quay, không phải dự đoán đảm bảo.
Xổ số được thiết kế để ngẫu nhiên.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable

import numpy as np

# Ghi chú trung thực — luôn hiện trên giao diện dự đoán.
HONEST_NOTE = (
    "Xổ số được thiết kế để ngẫu nhiên. Các số dưới đây là ước lượng thống kê "
    "từ các kỳ đã quay, không phải bảo đảm kết quả kỳ tới."
)

MODEL_KEYS = ("uniform", "bayes", "recency", "markov", "gap", "weekday", "station")
MODEL_KEYS_MEGA = ("uniform", "bayes", "recency", "markov", "gap", "weekday")
MODEL_LABELS = {
    "uniform": "Đều (cơ sở)",
    "bayes": "Tần suất (Bayes)",
    "recency": "Gần đây (mũ)",
    "markov": "Markov (từ kỳ trước)",
    "gap": "Chu kỳ / khoảng nghỉ",
    "weekday": "Theo thứ",
    "station": "Theo đài",
}

# Làm mượt Bayes cho mẫu nhỏ (chu kỳ, theo thứ, theo đài): số quan sát giả.
GAP_PRIOR = 8.0
SHRINK_ALPHA = 24.0
WEEKDAY_VI = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")

# Prior Dirichlet (Laplace) và nửa đời recency (số kỳ).
DIRICHLET_ALPHA = 1.0
RECENCY_HALFLIFE = 100.0


def _softmax_nonneg(weights: np.ndarray) -> np.ndarray:
    w = np.asarray(weights, dtype=np.float64)
    w = np.maximum(w, 0.0)
    s = w.sum()
    if s <= 0:
        return np.full(w.shape, 1.0 / len(w))
    return w / s


def uniform_probs(n: int) -> np.ndarray:
    return np.full(n, 1.0 / n, dtype=np.float64)


def bayes_frequency(counts: np.ndarray, alpha: float = DIRICHLET_ALPHA) -> np.ndarray:
    counts = np.asarray(counts, dtype=np.float64)
    n = len(counts)
    return (counts + alpha) / (counts.sum() + alpha * n)


def recency_weights(events: list[list[int]], n_symbols: int, offset: int, halflife: float = RECENCY_HALFLIFE) -> np.ndarray:
    """events[t] = danh sách ký hiệu xuất hiện ở kỳ t (0 = cũ nhất). offset = chỉ số 0 hoặc 1."""
    lam = math.log(2.0) / max(halflife, 1e-9)
    w = np.zeros(n_symbols, dtype=np.float64)
    t_last = len(events) - 1
    for t, ev in enumerate(events):
        age = t_last - t
        wt = math.exp(-lam * age)
        for x in ev:
            w[x - offset] += wt
    return _softmax_nonneg(w + DIRICHLET_ALPHA / max(len(events), 1))


def markov_from_last(
    events: list[list[int]],
    n_symbols: int,
    offset: int,
    last: list[int] | None = None,
) -> np.ndarray:
    """Ma trận chuyển: với mỗi i ở kỳ t, mỗi j ở kỳ t+1 cộng 1. Làm mượt Laplace."""
    trans = np.full((n_symbols, n_symbols), DIRICHLET_ALPHA, dtype=np.float64)
    for t in range(len(events) - 1):
        a, b = events[t], events[t + 1]
        if not a or not b:
            continue
        # mỗi cặp (i, j); chia cho |a| để kỳ có nhiều số không lấn át
        inc = 1.0 / len(a)
        for i in a:
            ii = i - offset
            for j in b:
                trans[ii, j - offset] += inc
    trans = trans / trans.sum(axis=1, keepdims=True)
    if last is None:
        last = events[-1] if events else []
    if not last:
        return uniform_probs(n_symbols)
    acc = np.zeros(n_symbols, dtype=np.float64)
    for i in last:
        acc += trans[i - offset]
    return _softmax_nonneg(acc)


def top_indices(probs: np.ndarray, k: int) -> list[int]:
    k = min(k, len(probs))
    # ổn định: xác suất cao trước, rồi chỉ số nhỏ hơn
    order = np.lexsort((np.arange(len(probs)), -probs))
    return [int(i) for i in order[:k]]


def binomial_sf(k: int, n: int, p: float) -> float:
    """P(X >= k) với X ~ Binomial(n, p). k,n nguyên; tính trực tiếp, cắt số dưới."""
    if n <= 0:
        return 1.0
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    p = min(max(p, 0.0), 1.0)
    # tổng đuôi từ k..n; dùng log-recurrence
    # bắt đầu từ P(X=0) rồi đi tới n, cộng từ k
    # ổn định hơn: tính từ số hạng k rồi nhân tỷ lệ.
    def log_comb(n, r):
        r = min(r, n - r)
        s = 0.0
        for i in range(r):
            s += math.log(n - i) - math.log(i + 1)
        return s

    logp = math.log(p) if p > 0 else -1e300
    logq = math.log(1 - p) if p < 1 else -1e300
    total = 0.0
    # nếu k nhỏ, 1 - cdf(k-1)
    # luôn cộng các số hạng — n walk-forward Mega ~ 1500*6 = 9000, ổn.
    # dùng vòng lặp số hạng
    acc = 0.0
    # bắt đầu tại term k
    if p == 0:
        return 1.0 if k <= 0 else 0.0
    if p == 1:
        return 1.0 if k <= n else 0.0
    log_term = log_comb(n, k) + k * logp + (n - k) * logq
    for r in range(k, n + 1):
        term = math.exp(log_term)
        acc += term
        if r < n:
            # term_{r+1} / term_r = (n-r)/(r+1) * p/(1-p)
            log_term += math.log(n - r) - math.log(r + 1) + logp - logq
        if acc > 1.0:
            return 1.0
    return float(min(max(acc, 0.0), 1.0))


@dataclass
class ModelResult:
    key: str
    label: str
    probs: np.ndarray
    top: list[int]  # ký hiệu (1-45 hoặc 0-99)
    top_probs: list[float]


@dataclass
class BacktestRow:
    key: str
    label: str
    n_trials: int
    hits: int
    opportunities: int
    hit_rate: float
    random_rate: float
    p_value: float


@dataclass
class PredictBundle:
    kind: str  # mega | mn_gdb | mn_all
    title: str
    n_symbols: int
    offset: int
    labels: list[str]
    uniform: float
    models: dict[str, ModelResult]
    backtest: list[BacktestRow]
    n_history: int
    last_label: str
    note: str = HONEST_NOTE
    weekday_models: dict = field(default_factory=dict)
    station_models: dict = field(default_factory=dict)
    default_weekday: int | None = None
    default_station: str | None = None
    model_notes: str = ""
    keys: tuple = MODEL_KEYS
    filter_label: str = ""


def _pick_top_symbols(probs: np.ndarray, k: int, offset: int) -> tuple[list[int], list[float]]:
    idx = top_indices(probs, k)
    return [i + offset for i in idx], [float(probs[i]) for i in idx]



def shrink_to_global(counts: np.ndarray, p_global: np.ndarray, alpha: float = SHRINK_ALPHA) -> np.ndarray:
    """Dirichlet/Bayes: (c + α·p_global) / (Σc + α). Mẫu nhỏ bị kéo về phân bố chung."""
    counts = np.asarray(counts, dtype=np.float64)
    p_global = np.asarray(p_global, dtype=np.float64)
    s = counts.sum()
    if s <= 0:
        return p_global.copy()
    return (counts + alpha * p_global) / (s + alpha)


def gap_probs_from_state(open_gap, gap_sum, gap_n, mu0: float, prior: float = GAP_PRIOR) -> np.ndarray:
    """Điểm «đến hạn»: (khoảng nghỉ hiện tại + 0.5) / (khoảng nghỉ trung bình đã làm mượt).

    μ_i = (tổng khoảng nghỉ đã khép + prior·μ0) / (số khoảng + prior).
    μ0 = số ký hiệu / số số mỗi kỳ (Mega: 45/6 = 7,5). Số ít lần xuất hiện
    không làm μ nhảy cực đoan.
    """
    mu = (np.asarray(gap_sum, dtype=np.float64) + prior * mu0) / (
        np.asarray(gap_n, dtype=np.float64) + prior
    )
    score = (np.asarray(open_gap, dtype=np.float64) + 0.5) / np.maximum(mu, 1e-9)
    return _softmax_nonneg(score)


def _update_gaps(last_seen, gap_sum, gap_n, t: int, ev: list[int], offset: int) -> None:
    seen = set()
    for x in ev:
        i = x - offset
        if i in seen or i < 0 or i >= len(last_seen):
            continue
        seen.add(i)
        if last_seen[i] >= 0:
            gap_sum[i] += t - last_seen[i]
            gap_n[i] += 1
        last_seen[i] = t


def _models_for_events(
    events: list[list[int]],
    n_symbols: int,
    offset: int,
    k: int,
    dates: list[str] | None = None,
    stations: list[str] | None = None,
    weekday: int | None = None,
    station: str | None = None,
    keys: tuple = MODEL_KEYS,
) -> tuple[dict[str, ModelResult], dict, dict]:
    """Tính mô hình trên toàn bộ lịch sử. Trả về (models, weekday_models, station_models)."""
    counts = np.zeros(n_symbols, dtype=np.float64)
    for ev in events:
        for x in ev:
            if 0 <= x - offset < n_symbols:
                counts[x - offset] += 1
    p_global = bayes_frequency(counts)
    uni = uniform_probs(n_symbols)
    rec = recency_weights(events, n_symbols, offset) if events else uni
    mark = markov_from_last(events, n_symbols, offset) if events else uni

    # chu kỳ / khoảng nghỉ
    last_seen = np.full(n_symbols, -1, dtype=int)
    gap_sum = np.zeros(n_symbols, dtype=np.float64)
    gap_n = np.zeros(n_symbols, dtype=np.float64)
    sizes = [len(ev) or 1 for ev in events]
    mu0 = n_symbols / max((sum(sizes) / max(len(sizes), 1)), 1.0)
    for t, ev in enumerate(events):
        _update_gaps(last_seen, gap_sum, gap_n, t, ev, offset)
    T = len(events)
    open_gap = np.where(last_seen >= 0, T - last_seen, T + 1)
    gap = gap_probs_from_state(open_gap, gap_sum, gap_n, mu0)

    weekday_models: dict[int, ModelResult] = {}
    station_models: dict[str, ModelResult] = {}
    wd_counts = [np.zeros(n_symbols, dtype=np.float64) for _ in range(7)]
    st_counts: dict[str, np.ndarray] = {}
    if dates:
        from datetime import date as _date
        for ev, iso in zip(events, dates):
            try:
                w = _date.fromisoformat(iso).weekday()
            except ValueError:
                continue
            for x in ev:
                i = x - offset
                if 0 <= i < n_symbols:
                    wd_counts[w][i] += 1
        for w in range(7):
            probs = shrink_to_global(wd_counts[w], p_global)
            top, tp = _pick_top_symbols(probs, k, offset)
            weekday_models[w] = ModelResult("weekday", f"{MODEL_LABELS['weekday']} ({WEEKDAY_VI[w]})", probs, top, tp)
    if stations:
        for ev, st in zip(events, stations):
            arr = st_counts.setdefault(st, np.zeros(n_symbols, dtype=np.float64))
            for x in ev:
                i = x - offset
                if 0 <= i < n_symbols:
                    arr[i] += 1
        for st, arr in st_counts.items():
            probs = shrink_to_global(arr, p_global)
            top, tp = _pick_top_symbols(probs, k, offset)
            station_models[st] = ModelResult("station", f"{MODEL_LABELS['station']} ({st})", probs, top, tp)

    if weekday is None and dates:
        from datetime import date as _date
        try:
            weekday = _date.fromisoformat(dates[-1]).weekday()
        except ValueError:
            weekday = None
    if station is None and stations:
        station = stations[-1]

    if weekday is not None and weekday in weekday_models:
        wd_probs = weekday_models[weekday].probs
        wd_label = weekday_models[weekday].label
    else:
        wd_probs, wd_label = p_global, MODEL_LABELS["weekday"]
    if station and station in station_models:
        st_probs = station_models[station].probs
        st_label = station_models[station].label
    else:
        st_probs, st_label = (p_global if station_models else uni), MODEL_LABELS["station"]

    specs = {
        "uniform": (uni, MODEL_LABELS["uniform"]),
        "bayes": (p_global, MODEL_LABELS["bayes"]),
        "recency": (rec, MODEL_LABELS["recency"]),
        "markov": (mark, MODEL_LABELS["markov"]),
        "gap": (gap, MODEL_LABELS["gap"]),
        "weekday": (wd_probs, wd_label),
        "station": (st_probs, st_label),
    }
    out: dict[str, ModelResult] = {}
    for key in keys:
        probs, lab = specs[key]
        top, tp = _pick_top_symbols(probs, k, offset)
        out[key] = ModelResult(key, lab, probs, top, tp)
    return out, weekday_models, station_models


def _walk_forward(
    events: list[list[int]],
    n_symbols: int,
    offset: int,
    k: int,
    min_hist: int,
    hit_fn: Callable[[list[int], list[int]], tuple[int, int]],
    dates: list[str] | None = None,
    stations: list[str] | None = None,
    keys: tuple = MODEL_KEYS,
) -> list[BacktestRow]:
    """hit_fn(predicted_symbols, actual_symbols) -> (hits, opportunities)."""
    n = len(events)
    if n <= min_hist + 1:
        return [
            BacktestRow(key, MODEL_LABELS[key], 0, 0, 0, 0.0, k / n_symbols, 1.0)
            for key in keys
        ]

    from datetime import date as _date

    weekdays = []
    if dates:
        for iso in dates:
            try:
                weekdays.append(_date.fromisoformat(iso).weekday())
            except ValueError:
                weekdays.append(0)
    else:
        weekdays = [0] * n
    st_list = list(stations) if stations else [""] * n

    counts = np.zeros(n_symbols, dtype=np.float64)
    trans = np.full((n_symbols, n_symbols), DIRICHLET_ALPHA, dtype=np.float64)
    rec_w = np.zeros(n_symbols, dtype=np.float64)
    lam = math.log(2.0) / max(RECENCY_HALFLIFE, 1e-9)
    decay = math.exp(-lam)
    last_seen = np.full(n_symbols, -1, dtype=int)
    gap_sum = np.zeros(n_symbols, dtype=np.float64)
    gap_n = np.zeros(n_symbols, dtype=np.float64)
    wd_counts = [np.zeros(n_symbols, dtype=np.float64) for _ in range(7)]
    st_counts: dict[str, np.ndarray] = {}
    sizes = [len(ev) or 1 for ev in events]
    mu0 = n_symbols / max((sum(sizes) / max(len(sizes), 1)), 1.0)

    def _add_ev(t: int, ev: list[int], do_markov_from_prev: bool) -> None:
        if do_markov_from_prev and t >= 1 and events[t - 1] and ev:
            inc = 1.0 / len(events[t - 1])
            for i in events[t - 1]:
                for j in ev:
                    trans[i - offset, j - offset] += inc
        rec_w_update = True

    for t in range(min_hist):
        ev = events[t]
        for x in ev:
            counts[x - offset] += 1
            wd_counts[weekdays[t]][x - offset] += 1
        st = st_list[t]
        if st:
            arr = st_counts.setdefault(st, np.zeros(n_symbols, dtype=np.float64))
            for x in ev:
                arr[x - offset] += 1
        if t >= 1 and events[t - 1] and ev:
            inc = 1.0 / len(events[t - 1])
            for i in events[t - 1]:
                for j in ev:
                    trans[i - offset, j - offset] += inc
        rec_w *= decay
        for x in ev:
            rec_w[x - offset] += 1.0
        _update_gaps(last_seen, gap_sum, gap_n, t, ev, offset)

    tallies = {key: [0, 0, 0] for key in keys}

    for t in range(min_hist, n):
        actual = events[t]
        p_global = bayes_frequency(counts)
        uni = uniform_probs(n_symbols)
        rec = _softmax_nonneg(rec_w + DIRICHLET_ALPHA / max(t, 1))
        if events[t - 1]:
            row_sums = trans.sum(axis=1, keepdims=True)
            trans_n = trans / row_sums
            acc = np.zeros(n_symbols, dtype=np.float64)
            for i in events[t - 1]:
                acc += trans_n[i - offset]
            mark = _softmax_nonneg(acc)
        else:
            mark = uni
        open_gap = np.where(last_seen >= 0, t - last_seen, t + 1)
        gap = gap_probs_from_state(open_gap, gap_sum, gap_n, mu0)
        wd = weekdays[t]
        wd_p = shrink_to_global(wd_counts[wd], p_global)
        st = st_list[t]
        if st and st in st_counts:
            st_p = shrink_to_global(st_counts[st], p_global)
        else:
            st_p = p_global
        probs_map = {
            "uniform": uni,
            "bayes": p_global,
            "recency": rec,
            "markov": mark,
            "gap": gap,
            "weekday": wd_p,
            "station": st_p,
        }
        for key in keys:
            pred = _pick_top_symbols(probs_map[key], k, offset)[0]
            h, opp = hit_fn(pred, actual)
            tallies[key][0] += h
            tallies[key][1] += opp
            tallies[key][2] += 1
        # cập nhật sau khi dự đoán kỳ t
        ev = actual
        if events[t - 1] and ev:
            inc = 1.0 / len(events[t - 1])
            for i in events[t - 1]:
                for j in ev:
                    trans[i - offset, j - offset] += inc
        rec_w *= decay
        for x in ev:
            counts[x - offset] += 1
            rec_w[x - offset] += 1.0
            wd_counts[wd][x - offset] += 1
        if st:
            arr = st_counts.setdefault(st, np.zeros(n_symbols, dtype=np.float64))
            for x in ev:
                arr[x - offset] += 1
        _update_gaps(last_seen, gap_sum, gap_n, t, ev, offset)

    rows = []
    for key in keys:
        hits, opp, trials = tallies[key]
        if opp <= 0:
            p0 = k / n_symbols
            pv = 1.0
            rate = 0.0
        else:
            p0 = k / n_symbols
            rate = hits / opp
            pv = binomial_sf(hits, opp, p0)
        rows.append(
            BacktestRow(
                key=key,
                label=MODEL_LABELS[key],
                n_trials=trials,
                hits=hits,
                opportunities=opp,
                hit_rate=rate,
                random_rate=p0,
                p_value=pv,
            )
        )
    return rows


def _mega_events(conn: sqlite3.Connection) -> list[tuple[str, str, list[int]]]:
    rows = conn.execute(
        "SELECT draw_id, draw_date, n1,n2,n3,n4,n5,n6 FROM mega645 ORDER BY draw_id"
    ).fetchall()
    out = []
    for r in rows:
        nums = [int(r[k]) for k in ("n1", "n2", "n3", "n4", "n5", "n6")]
        out.append((r["draw_id"], r["draw_date"], nums))
    return out


def _mn_events(conn: sqlite3.Connection, gdb_only: bool) -> list[tuple[str, str, list[int]]]:
    if gdb_only:
        q = "SELECT draw_date, station_code, value FROM xsmn_prize WHERE prize='GDB' ORDER BY draw_date, station_code, position"
    else:
        q = "SELECT draw_date, station_code, value FROM xsmn_prize ORDER BY draw_date, station_code, prize, position"
    rows = conn.execute(q).fetchall()
    grouped: dict[tuple[str, str], list[int]] = {}
    order: list[tuple[str, str]] = []
    for r in rows:
        key = (r["draw_date"], r["station_code"])
        val = str(r["value"] or "")
        digits = "".join(ch for ch in val if ch.isdigit())
        if len(digits) < 2:
            continue
        lo = int(digits[-2:])
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(lo)
    return [(d, s, grouped[(d, s)]) for d, s in order]


def _hit_set(pred: list[int], actual: list[int]) -> tuple[int, int]:
    ps, ac = set(pred), set(actual)
    return len(ps & ac), len(pred)


def _hit_each(pred: list[int], actual: list[int]) -> tuple[int, int]:
    ps = set(pred)
    return sum(1 for x in actual if x in ps), len(actual) if actual else 0


_CACHE: dict[tuple, PredictBundle] = {}


def clear_cache() -> None:
    _CACHE.clear()


_NOTES = (
    "Ba mô hình thêm (làm mượt Bayes, mẫu nhỏ không bị thổi phồng): "
    "• Chu kỳ/khoảng nghỉ: so khoảng thời gian từ lần xuất hiện gần nhất với khoảng nghỉ trung bình đã co về kỳ vọng "
    "(Mega ~7,5 kỳ; lô tùy số giải mỗi lượt). "
    "• Theo thứ: tần suất chỉ các kỳ cùng thứ (Mega: Tư/Sáu/CN; miền Nam: Thứ 2–CN), co về tần suất chung. "
    "• Theo đài (chỉ miền Nam): tần suất tại đúng đài của lượt đó, cũng co về tần suất chung."
)


def predict_mega(conn: sqlite3.Connection, k: int = 6) -> PredictBundle:
    rows = _mega_events(conn)
    events = [r[2] for r in rows]
    dates = [r[1] for r in rows]
    last = rows[-1] if rows else None
    cache_key = ("mega", len(rows), last[0] if last else "", k)
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    keys = MODEL_KEYS_MEGA
    models, wd_m, st_m = _models_for_events(
        events, 45, 1, k, dates=dates, stations=None, keys=keys
    )
    bt = _walk_forward(
        events, 45, 1, k, min_hist=max(100, k * 10), hit_fn=_hit_set,
        dates=dates, stations=None, keys=keys,
    )
    labels = [f"{i:02d}" for i in range(1, 46)]
    last_label = f"kỳ {last[0]} — {last[1]}" if last else "chưa có dữ liệu"
    default_wd = None
    if dates:
        from datetime import date as _date
        default_wd = _date.fromisoformat(dates[-1]).weekday()
    bundle = PredictBundle(
        kind="mega",
        title="Mega 6/45 — xác suất từng số (01–45)",
        n_symbols=45,
        offset=1,
        labels=labels,
        uniform=1.0 / 45,
        models=models,
        backtest=bt,
        n_history=len(rows),
        last_label=last_label,
        weekday_models=wd_m,
        station_models=st_m,
        default_weekday=default_wd,
        default_station=None,
        model_notes=_NOTES,
        keys=keys,
    )
    _CACHE[cache_key] = bundle
    return bundle


def predict_mn(conn: sqlite3.Connection, gdb_only: bool = True, k: int = 10) -> PredictBundle:
    rows = _mn_events(conn, gdb_only=gdb_only)
    events = [r[2] for r in rows]
    dates = [r[0] for r in rows]
    stations = [r[1] for r in rows]
    last = rows[-1] if rows else None
    kind = "mn_gdb" if gdb_only else "mn_all"
    cache_key = (kind, len(rows), f"{last[0]}-{last[1]}" if last else "", k)
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    keys = MODEL_KEYS
    models, wd_m, st_m = _models_for_events(
        events, 100, 0, k, dates=dates, stations=stations, keys=keys
    )
    hit = _hit_each
    min_hist = 300 if gdb_only else 400
    bt = _walk_forward(
        events, 100, 0, k, min_hist=min_hist, hit_fn=hit,
        dates=dates, stations=stations, keys=keys,
    )
    labels = [f"{i:02d}" for i in range(100)]
    last_label = f"{last[0]} · {last[1]}" if last else "chưa có dữ liệu"
    title = (
        "Miền Nam — lô 2 số giải Đặc biệt (00–99)"
        if gdb_only
        else "Miền Nam — lô 2 số mọi giải (00–99)"
    )
    default_wd = None
    if dates:
        from datetime import date as _date
        default_wd = _date.fromisoformat(dates[-1]).weekday()
    bundle = PredictBundle(
        kind=kind,
        title=title,
        n_symbols=100,
        offset=0,
        labels=labels,
        uniform=0.01,
        models=models,
        backtest=bt,
        n_history=len(rows),
        last_label=last_label,
        weekday_models=wd_m,
        station_models=st_m,
        default_weekday=default_wd,
        default_station=stations[-1] if stations else None,
        model_notes=_NOTES,
        keys=keys,
    )
    _CACHE[cache_key] = bundle
    return bundle


@dataclass
class PredictSource:
    """Toàn bộ chuỗi sự kiện để tính lại mô hình theo bộ lọc Thứ / Đài."""

    kind: str
    title: str
    events: list
    dates: list[str]
    stations: list[str] | None
    n_symbols: int
    offset: int
    k: int
    keys: tuple
    labels: list[str]
    uniform: float
    min_hist: int
    n_total: int


def load_predict_source(conn: sqlite3.Connection, kind: str, gdb_only: bool = True, k: int | None = None) -> PredictSource:
    if kind == "mega":
        rows = _mega_events(conn)
        ev = [r[2] for r in rows]
        dates = [r[1] for r in rows]
        kk = 6 if k is None else k
        return PredictSource(
            kind="mega",
            title="Mega 6/45 — xác suất từng số (01–45)",
            events=ev,
            dates=dates,
            stations=None,
            n_symbols=45,
            offset=1,
            k=kk,
            keys=MODEL_KEYS_MEGA,
            labels=[f"{i:02d}" for i in range(1, 46)],
            uniform=1.0 / 45,
            min_hist=max(100, kk * 10),
            n_total=len(rows),
        )
    rows = _mn_events(conn, gdb_only=gdb_only)
    ev = [r[2] for r in rows]
    dates = [r[0] for r in rows]
    stations = [r[1] for r in rows]
    kk = 10 if k is None else k
    label_kind = "mn_gdb" if gdb_only else "mn_all"
    title = (
        "Miền Nam — lô 2 số giải Đặc biệt (00–99)"
        if gdb_only
        else "Miền Nam — lô 2 số mọi giải (00–99)"
    )
    return PredictSource(
        kind=label_kind,
        title=title,
        events=ev,
        dates=dates,
        stations=stations,
        n_symbols=100,
        offset=0,
        k=kk,
        keys=MODEL_KEYS,
        labels=[f"{i:02d}" for i in range(100)],
        uniform=0.01,
        min_hist=300 if gdb_only else 400,
        n_total=len(rows),
    )


def filter_source_rows(
    source: PredictSource,
    weekday: int | None = None,
    station: str | None = None,
    allowed_stations: tuple[str, ...] | list[str] | None = None,
) -> tuple[list, list[str], list[str] | None]:
    """Lọc sự kiện theo thứ / đài (pool = các đài thường lệ của thứ đó)."""
    from datetime import date as _date

    allowed = set(allowed_stations) if allowed_stations is not None else None
    ev, dates, stations = [], [], []
    src_st = source.stations
    for i, event in enumerate(source.events):
        iso = source.dates[i] if i < len(source.dates) else None
        if weekday is not None:
            if not iso:
                continue
            if _date.fromisoformat(iso).weekday() != weekday:
                continue
        st = src_st[i] if src_st is not None and i < len(src_st) else None
        if station is not None and st != station:
            continue
        if allowed is not None and st not in allowed:
            continue
        ev.append(event)
        dates.append(iso or "")
        stations.append(st or "")
    return ev, dates, (stations if src_st is not None else None)


def bundle_for_slice(
    source: PredictSource,
    weekday: int | None = None,
    station: str | None = None,
    allowed_stations: tuple[str, ...] | list[str] | None = None,
    filter_label: str = "",
) -> PredictBundle:
    """Tính mô hình + walk-forward đúng trên bộ lọc Thứ / Đài đang chọn."""
    ev, dates, stations = filter_source_rows(
        source, weekday=weekday, station=station, allowed_stations=allowed_stations
    )
    keys = source.keys
    if ev:
        models, wd_m, st_m = _models_for_events(
            ev, source.n_symbols, source.offset, source.k,
            dates=dates, stations=stations, keys=keys,
            weekday=weekday, station=station,
        )
        hit = _hit_set if source.kind == "mega" else _hit_each
        min_hist = min(source.min_hist, max(50, len(ev) // 5)) if ev else source.min_hist
        # vẫn giữ ngưỡng tối thiểu hợp lý, không vượt quá mẫu
        min_hist = min(min_hist, max(0, len(ev) - 10))
        bt = _walk_forward(
            ev, source.n_symbols, source.offset, source.k,
            min_hist=min_hist, hit_fn=hit,
            dates=dates, stations=stations, keys=keys,
        )
        last = None
        if dates:
            last = dates[-1]
            if stations:
                last = f"{dates[-1]} · {stations[-1]}"
        last_label = last or "chưa có dữ liệu"
        default_wd = weekday
        if default_wd is None and dates:
            from datetime import date as _date
            default_wd = _date.fromisoformat(dates[-1]).weekday()
        default_st = station if station else (stations[-1] if stations else None)
        title = source.title
        if filter_label:
            title = f"{source.title}  ·  {filter_label}"
        return PredictBundle(
            kind=source.kind,
            title=title,
            n_symbols=source.n_symbols,
            offset=source.offset,
            labels=source.labels,
            uniform=source.uniform,
            models=models,
            backtest=bt,
            n_history=len(ev),
            last_label=last_label,
            weekday_models=wd_m,
            station_models=st_m,
            default_weekday=default_wd,
            default_station=default_st,
            model_notes=_NOTES,
            keys=keys,
            filter_label=filter_label,
        )
    # mẫu rỗng
    uni = source.uniform
    empty = {}
    for key in keys:
        probs = uniform_probs(source.n_symbols)
        top, tp = _pick_top_symbols(probs, source.k, source.offset)
        empty[key] = ModelResult(key, MODEL_LABELS[key], probs, top, tp)
    return PredictBundle(
        kind=source.kind,
        title=source.title + (f"  ·  {filter_label}" if filter_label else ""),
        n_symbols=source.n_symbols,
        offset=source.offset,
        labels=source.labels,
        uniform=uni,
        models=empty,
        backtest=[],
        n_history=0,
        last_label="chưa có dữ liệu",
        keys=keys,
        filter_label=filter_label,
        model_notes=_NOTES,
    )
