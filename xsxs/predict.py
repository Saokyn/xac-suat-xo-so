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

MODEL_KEYS = ("uniform", "bayes", "recency", "markov")
MODEL_LABELS = {
    "uniform": "Đều (cơ sở)",
    "bayes": "Tần suất (Bayes)",
    "recency": "Gần đây (mũ)",
    "markov": "Markov (từ kỳ trước)",
}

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


def _pick_top_symbols(probs: np.ndarray, k: int, offset: int) -> tuple[list[int], list[float]]:
    idx = top_indices(probs, k)
    return [i + offset for i in idx], [float(probs[i]) for i in idx]


def _models_for_events(events: list[list[int]], n_symbols: int, offset: int, k: int) -> dict[str, ModelResult]:
    counts = np.zeros(n_symbols, dtype=np.float64)
    for ev in events:
        for x in ev:
            counts[x - offset] += 1
    out: dict[str, ModelResult] = {}
    specs = {
        "uniform": uniform_probs(n_symbols),
        "bayes": bayes_frequency(counts),
        "recency": recency_weights(events, n_symbols, offset) if events else uniform_probs(n_symbols),
        "markov": markov_from_last(events, n_symbols, offset) if events else uniform_probs(n_symbols),
    }
    for key, probs in specs.items():
        top, tp = _pick_top_symbols(probs, k, offset)
        out[key] = ModelResult(key, MODEL_LABELS[key], probs, top, tp)
    return out


def _walk_forward(
    events: list[list[int]],
    n_symbols: int,
    offset: int,
    k: int,
    min_hist: int,
    hit_fn: Callable[[list[int], list[int]], tuple[int, int]],
) -> list[BacktestRow]:
    """hit_fn(predicted_symbols, actual_symbols) -> (hits, opportunities)."""
    n = len(events)
    if n <= min_hist + 1:
        return [
            BacktestRow(key, MODEL_LABELS[key], 0, 0, 0, 0.0, k / n_symbols, 1.0)
            for key in MODEL_KEYS
        ]

    counts = np.zeros(n_symbols, dtype=np.float64)
    # Markov: incremental transition
    trans = np.full((n_symbols, n_symbols), DIRICHLET_ALPHA, dtype=np.float64)
    rec_w = np.zeros(n_symbols, dtype=np.float64)
    lam = math.log(2.0) / max(RECENCY_HALFLIFE, 1e-9)

    # Khởi tạo trên min_hist kỳ đầu
    for t in range(min_hist):
        for x in events[t]:
            counts[x - offset] += 1
        if t >= 1:
            a, b = events[t - 1], events[t]
            if a and b:
                inc = 1.0 / len(a)
                for i in a:
                    for j in b:
                        trans[i - offset, j - offset] += inc

    # Recency trên cửa sổ mở rộng: công thức w ∝ sum exp(-lam*(T-t)).
    # Khi thêm một kỳ, nhân tất cả trọng số cũ với exp(-lam) rồi cộng kỳ mới (age=0).
    decay = math.exp(-lam)
    for t in range(min_hist):
        rec_w *= decay
        for x in events[t]:
            rec_w[x - offset] += 1.0

    tallies = {key: [0, 0, 0] for key in MODEL_KEYS}  # hits, opportunities, trials
    random_p = None  # set from first opportunity ratio

    for t in range(min_hist, n):
        actual = events[t]
        uni = uniform_probs(n_symbols)
        bayes = bayes_frequency(counts)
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
        preds = {
            "uniform": _pick_top_symbols(uni, k, offset)[0],
            "bayes": _pick_top_symbols(bayes, k, offset)[0],
            "recency": _pick_top_symbols(rec, k, offset)[0],
            "markov": _pick_top_symbols(mark, k, offset)[0],
        }
        for key, pred in preds.items():
            h, opp = hit_fn(pred, actual)
            tallies[key][0] += h
            tallies[key][1] += opp
            tallies[key][2] += 1
        # cập nhật sau khi dự đoán kỳ t
        if events[t - 1] and actual:
            inc = 1.0 / len(events[t - 1])
            for i in events[t - 1]:
                for j in actual:
                    trans[i - offset, j - offset] += inc
        rec_w *= decay
        for x in actual:
            counts[x - offset] += 1
            rec_w[x - offset] += 1.0

    rows = []
    for key in MODEL_KEYS:
        hits, opp, trials = tallies[key]
        # p0: với Mega, mỗi số trong top-k có P(trúng) = |actual|/n_symbols nếu chọn ngẫu nhiên không hoàn lại
        # dùng nhị thức: X=hits, n=opp, p = k/n_symbols khi opp = k mỗi kỳ (Mega)
        # hoặc p = k/n_symbols khi dự đoán tập hợp.
        if opp <= 0:
            p0 = k / n_symbols
            pv = 1.0
            rate = 0.0
        else:
            # kỳ vọng ngẫu nhiên: với mỗi "cơ hội" (mỗi số thực tế), P(nằm trong top-k) = k/n_symbols
            # hit_fn cho Mega: hits = |pred ∩ actual|, opp = k  (cũng = 6)
            # Cho GĐB: hits = 1/0, opp = 1, so sánh với k/100
            # Cho all prizes: hits = số giải có lô trong top-k, opp = số giải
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
    # gộp theo (ngày, đài) để Markov chuyển từ kỳ đài đó... nhưng đài quay theo thứ, không liên tiếp mỗi ngày.
    # Dùng chuỗi theo thời gian: mỗi lượt (ngày, đài) là một "kỳ".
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


# Cache theo (kind, n_history, last_key) — tính khi cần.
_CACHE: dict[tuple, PredictBundle] = {}


def clear_cache() -> None:
    _CACHE.clear()


def predict_mega(conn: sqlite3.Connection, k: int = 6) -> PredictBundle:
    rows = _mega_events(conn)
    events = [r[2] for r in rows]
    last = rows[-1] if rows else None
    cache_key = ("mega", len(rows), last[0] if last else "", k)
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    models = _models_for_events(events, 45, 1, k)
    bt = _walk_forward(events, 45, 1, k, min_hist=max(100, k * 10), hit_fn=_hit_set)
    labels = [f"{i:02d}" for i in range(1, 46)]
    last_label = f"kỳ {last[0]} — {last[1]}" if last else "chưa có dữ liệu"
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
    )
    _CACHE[cache_key] = bundle
    return bundle


def predict_mn(conn: sqlite3.Connection, gdb_only: bool = True, k: int = 10) -> PredictBundle:
    rows = _mn_events(conn, gdb_only=gdb_only)
    events = [r[2] for r in rows]
    last = rows[-1] if rows else None
    kind = "mn_gdb" if gdb_only else "mn_all"
    cache_key = (kind, len(rows), f"{last[0]}-{last[1]}" if last else "", k)
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    models = _models_for_events(events, 100, 0, k)
    hit = _hit_each if not gdb_only else _hit_set
    # GĐB: 1 số/kỳ đài, top-k=10, hit = 1 nếu trúng trong top 10; opp = k nếu dùng _hit_set
    # _hit_set với actual 1 phần tử: hits 0/1, opp = k → rate lệch. Dùng _hit_each cho GĐB luôn.
    hit = _hit_each
    min_hist = 300 if gdb_only else 400
    bt = _walk_forward(events, 100, 0, k, min_hist=min_hist, hit_fn=hit)
    labels = [f"{i:02d}" for i in range(100)]
    last_label = f"{last[0]} · {last[1]}" if last else "chưa có dữ liệu"
    title = (
        "Miền Nam — lô 2 số giải Đặc biệt (00–99)"
        if gdb_only
        else "Miền Nam — lô 2 số mọi giải (00–99)"
    )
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
    )
    _CACHE[cache_key] = bundle
    return bundle
