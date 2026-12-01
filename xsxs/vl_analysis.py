# -*- coding: utf-8 -*-
"""Bốn lớp phân tích cho các trò Vietlott khác — chỉ numpy.

1. Kiểm định ngẫu nhiên: chi-bình phương tần suất, trùng với kỳ trước, runs test,
   tự tương quan bậc 1 của tổng số mỗi kỳ (và kiểm định riêng từng trò).
2. Thống kê mẫu hình: tần suất, vắng lâu, nóng/lạnh gần đây.
3. Mô hình: Bayes tần suất, gần đây (mũ), chu kỳ/khoảng nghỉ, Markov (N ≤ 80).
4. Walk-forward: mỗi kỳ chỉ dùng dữ liệu trước đó, so với chọn ngẫu nhiên, p nhị thức
   một phía (H1: trùng nhiều hơn ngẫu nhiên).

Xổ số được thiết kế để ngẫu nhiên; kết quả ở đây không phải công cụ bắt số.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field

import numpy as np

from xsxs.games import GAMES, GameSpec, bingo_total_probs, next_draw_id, next_scheduled
from xsxs.predict import binomial_sf
from xsxs.stats_mega import chi2_sf, format_p, format_vn
from xsxs.vl_store import load_draws

MODEL_ORDER = ("bayes", "recency", "gap", "markov")
MODEL_LABELS = {
    "random": "Chọn ngẫu nhiên (đối chứng)",
    "bayes": "Tần suất (Bayes)",
    "recency": "Gần đây (mũ)",
    "gap": "Chu kỳ / khoảng nghỉ",
    "markov": "Markov (từ kỳ trước)",
}
DEFAULT_MODEL = "bayes"
GAP_PRIOR = 8.0
RNG_SEED = 2026


@dataclass
class Series:
    spec: GameSpec
    ids: list[str]
    dates: list[str]
    slots: list[int | None]
    present: list[np.ndarray]  # chỉ số 0-based các ký hiệu có mặt (không lặp)
    values: list[list[int]]  # giá trị (có lặp) theo thứ tự quay
    bonus: list[int | None]
    raw: list = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.ids)


def load_series(conn: sqlite3.Connection, game: str) -> Series:
    spec = GAMES[game]
    rows = load_draws(conn, game)
    return series_from_draws(spec, rows)


def series_from_draws(spec: GameSpec, rows: list[dict]) -> Series:
    ids, dates, slots, present, values, bonus, raw = [], [], [], [], [], [], []
    for r in rows:
        nums = r["nums"]
        if spec.kind == "3d":
            flat = [int(x) for grp in nums for x in grp]
        else:
            flat = [int(x) for x in nums]
        idx = np.unique(np.asarray(flat, dtype=np.int64) - spec.offset)
        ids.append(r["draw_id"])
        dates.append(r["draw_date"])
        slots.append(r.get("slot"))
        present.append(idx)
        values.append(flat)
        bonus.append(r.get("bonus"))
        raw.append(nums)
    return Series(spec, ids, dates, slots, present, values, bonus, raw)


def tail(series: Series, last_n: int | None) -> Series:
    if not last_n or last_n >= series.n:
        return series
    s = slice(series.n - last_n, series.n)
    return Series(series.spec, series.ids[s], series.dates[s], series.slots[s], series.present[s],
                  series.values[s], series.bonus[s], series.raw[s])


# ================================================================ 1. kiểm định

@dataclass
class TestRow:
    name: str
    statistic: str
    p_value: float | None
    verdict: str
    explain: str


def _verdict(p: float | None) -> str:
    if p is None:
        return "chưa đủ dữ liệu"
    if p >= 0.05:
        return "phù hợp ngẫu nhiên"
    if p >= 0.001:
        return "lệch nhẹ — có thể do may (nhiều kiểm định)"
    return "lệch rõ — nên kiểm tra dữ liệu"


def _norm_sf2(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


def value_counts(series: Series) -> np.ndarray:
    spec = series.spec
    c = np.zeros(spec.n_symbols, dtype=np.float64)
    for vals in series.values:
        np.add.at(c, np.asarray(vals, dtype=np.int64) - spec.offset, 1)
    return c


def chi_square_counts(series: Series) -> dict:
    spec = series.spec
    n = series.n
    counts = value_counts(series)
    expected = n * spec.k_draw / spec.n_symbols
    if n == 0 or expected <= 0:
        return {"chi2": 0.0, "df": spec.n_symbols - 1, "p": None, "expected": 0.0, "counts": counts}
    chi2 = float(((counts - expected) ** 2 / expected).sum())
    if not spec.with_replacement and spec.k_draw > 1:
        # rút không hoàn lại k/N: phương sai mỗi ô nhỏ hơn đa thức → hiệu chỉnh (N−1)/(N−k)
        chi2 *= (spec.n_symbols - 1) / (spec.n_symbols - spec.k_draw)
    df = spec.n_symbols - 1
    return {"chi2": chi2, "df": df, "p": chi2_sf(chi2, df), "expected": expected, "counts": counts}


def randomness_tests(series: Series) -> list[TestRow]:
    spec = series.spec
    rows: list[TestRow] = []
    n = series.n
    if n < 30:
        return [TestRow("Chưa đủ dữ liệu", "—", None, "chưa đủ dữ liệu", f"Cần ít nhất 30 kỳ (đang có {n}).")]
    cs = chi_square_counts(series)
    rows.append(TestRow(
        "Tần suất đều (chi-bình phương)",
        f"χ² = {format_vn(cs['chi2'], 1)}, df = {cs['df']}",
        cs["p"],
        _verdict(cs["p"]),
        f"So số lần ra của {spec.n_symbols} giá trị với mức đều {format_vn(cs['expected'], 1)} lần/giá trị.",
    ))
    # trùng với kỳ ngay trước
    ov = np.array([len(np.intersect1d(series.present[i], series.present[i - 1], assume_unique=True)) for i in range(1, n)], dtype=np.float64)
    if spec.with_replacement:
        exp_ov = spec.n_symbols * spec.p_present ** 2
    else:
        exp_ov = spec.k_draw ** 2 / spec.n_symbols
    sd = float(ov.std(ddof=1)) if len(ov) > 1 else 0.0
    z = (float(ov.mean()) - exp_ov) / (sd / math.sqrt(len(ov))) if sd > 0 else 0.0
    p = _norm_sf2(z)
    rows.append(TestRow(
        "Trùng với kỳ ngay trước",
        f"TB {format_vn(ov.mean(), 3)} (kỳ vọng {format_vn(exp_ov, 3)}), z = {format_vn(z, 2)}",
        p,
        _verdict(p),
        "Nếu các kỳ phụ thuộc nhau, số giá trị lặp lại từ kỳ trước sẽ lệch khỏi kỳ vọng.",
    ))
    sums = np.array([sum(v) for v in series.values], dtype=np.float64)
    med = float(np.median(sums))
    signs = [s > med for s in sums if s != med]
    n1 = sum(signs)
    n2 = len(signs) - n1
    if n1 > 0 and n2 > 0:
        runs = 1 + sum(1 for a, b in zip(signs, signs[1:]) if a != b)
        mu = 2 * n1 * n2 / (n1 + n2) + 1
        var = 2 * n1 * n2 * (2 * n1 * n2 - n1 - n2) / ((n1 + n2) ** 2 * (n1 + n2 - 1))
        zr = (runs - mu) / math.sqrt(var) if var > 0 else 0.0
        pr = _norm_sf2(zr)
        rows.append(TestRow(
            "Runs test (tổng trên/dưới trung vị)",
            f"{runs} chuỗi (kỳ vọng {format_vn(mu, 1)}), z = {format_vn(zr, 2)}",
            pr,
            _verdict(pr),
            "Đếm số đoạn liên tiếp tổng cao/thấp; quá ít hoặc quá nhiều đoạn là dấu hiệu không độc lập.",
        ))
    if len(sums) > 3 and sums.std() > 0:
        x = sums - sums.mean()
        r1 = float((x[1:] * x[:-1]).sum() / (x * x).sum())
        za = r1 * math.sqrt(len(sums))
        pa = _norm_sf2(za)
        rows.append(TestRow(
            "Tự tương quan bậc 1 (tổng mỗi kỳ)",
            f"r₁ = {format_vn(r1, 4)}, z = {format_vn(za, 2)}",
            pa,
            _verdict(pa),
            "Tương quan giữa tổng kỳ này và kỳ trước; ngẫu nhiên thì gần 0.",
        ))
    rows.extend(_game_specific_tests(series))
    return rows


def _game_specific_tests(series: Series) -> list[TestRow]:
    spec = series.spec
    n = series.n
    out = []
    if spec.key == "lotto535":
        b = [x for x in series.bonus if x is not None]
        if len(b) >= 30:
            c = np.bincount(np.asarray(b) - 1, minlength=12).astype(float)
            e = len(b) / 12
            chi = float(((c - e) ** 2 / e).sum())
            p = chi2_sf(chi, 11)
            out.append(TestRow("Số đặc biệt 1–12 đều", f"χ² = {format_vn(chi, 1)}, df = 11", p, _verdict(p),
                               f"Số đặc biệt quay riêng từ 12 số; kỳ vọng {format_vn(e, 1)} lần mỗi số."))
    if spec.key == "power655":
        b = [x for x in series.bonus if x is not None]
        if len(b) >= 30:
            c = np.bincount(np.asarray(b) - 1, minlength=55).astype(float)
            e = len(b) / 55
            chi = float(((c - e) ** 2 / e).sum())
            p = chi2_sf(chi, 54)
            out.append(TestRow("Số Power đều 01–55", f"χ² = {format_vn(chi, 1)}, df = 54", p, _verdict(p),
                               "Số Power lấy từ 49 số còn lại nên xét riêng toàn bộ 55 số (mỗi số như nhau)."))
    if spec.kind == "3d":
        chi_tot, df_tot = 0.0, 0
        for pos in range(3):
            c = np.zeros(10)
            for vals in series.values:
                for v in vals:
                    c[(v // (10 ** (2 - pos))) % 10] += 1
            e = c.sum() / 10
            chi_tot += float(((c - e) ** 2 / e).sum())
            df_tot += 9
        p = chi2_sf(chi_tot, df_tot)
        out.append(TestRow("Chữ số từng hàng (trăm/chục/đơn vị)", f"χ² = {format_vn(chi_tot, 1)}, df = {df_tot}", p,
                           _verdict(p), "Mỗi hàng của bộ ba số phải đều 0–9."))
    if spec.kind == "bingo":
        tp = bingo_total_probs()
        tot = np.array([sum(v) for v in series.values])
        obs = np.array([(tot == s).sum() for s in range(3, 19)], dtype=float)
        exp = np.array([tp[s] * n for s in range(3, 19)])
        chi = float(((obs - exp) ** 2 / exp).sum())
        p = chi2_sf(chi, 15)
        out.append(TestRow("Phân bố tổng 3–18 đúng lý thuyết", f"χ² = {format_vn(chi, 1)}, df = 15", p, _verdict(p),
                           "So với xác suất đúng của tổng 3 xúc xắc (ví dụ tổng 10 = 27/216)."))
        trip = sum(1 for v in series.values if v[0] == v[1] == v[2])
        e = n * 6 / 216
        z = (trip - e) / math.sqrt(e * (1 - 6 / 216)) if e > 0 else 0.0
        pt = _norm_sf2(z)
        out.append(TestRow("Tần suất ba số trùng nhau", f"{trip} lần (kỳ vọng {format_vn(e, 1)})", pt, _verdict(pt),
                           "Kết quả dạng 111, 222, … có xác suất 6/216 mỗi kỳ."))
    if spec.kind == "keno":
        big = np.array([sum(1 for v in vals if v > 40) for vals in series.values], dtype=float)
        ev = np.array([sum(1 for v in vals if v % 2 == 0) for vals in series.values], dtype=float)
        # siêu bội 80/40/20: TB 10, phương sai 20·0,5·0,5·60/79
        var = 20 * 0.25 * 60 / 79
        for name, arr in (("Số lớn (41–80) mỗi kỳ", big), ("Số chẵn mỗi kỳ", ev)):
            z = (arr.mean() - 10) / math.sqrt(var / len(arr))
            p = _norm_sf2(z)
            out.append(TestRow(name, f"TB {format_vn(arr.mean(), 3)} (kỳ vọng 10), z = {format_vn(z, 2)}", p, _verdict(p),
                               "Lớn/Nhỏ, Chẵn/Lẻ của Keno dựa trên đếm này."))
    return out


def tests_summary(rows: list[TestRow]) -> str:
    ps = [r.p_value for r in rows if r.p_value is not None]
    if not ps:
        return "Chưa đủ dữ liệu để kiểm định."
    low = [r for r in rows if r.p_value is not None and r.p_value < 0.05]
    m = len(ps)
    bonf = 0.05 / m
    strong = [r for r in rows if r.p_value is not None and r.p_value < bonf]
    if not low:
        return f"Cả {m} kiểm định đều phù hợp với quay số ngẫu nhiên (p ≥ 0,05)."
    if not strong:
        return (f"{len(low)}/{m} kiểm định có p < 0,05 nhưng không còn ý nghĩa sau hiệu chỉnh Bonferroni "
                f"(ngưỡng {format_vn(bonf, 4)}) — mức lệch này thường gặp khi chạy nhiều kiểm định.")
    return (f"{len(strong)}/{m} kiểm định lệch kể cả sau hiệu chỉnh Bonferroni. Có thể do dữ liệu thiếu/sai "
            f"ở nguồn — không có nghĩa là đoán được kỳ tới.")


# ================================================================ 2. thống kê mẫu hình

def pattern_stats(series: Series) -> dict:
    spec = series.spec
    n = series.n
    counts = value_counts(series)
    expected = n * spec.k_draw / spec.n_symbols if n else 0.0
    last_seen = np.full(spec.n_symbols, -1, dtype=np.int64)
    for t, idx in enumerate(series.present):
        last_seen[idx] = t
    gaps = np.where(last_seen >= 0, (n - 1) - last_seen, n)
    recent = tail(series, 100)
    rc = value_counts(recent)
    rexp = recent.n * spec.k_draw / spec.n_symbols if recent.n else 0.0
    order = np.lexsort((np.arange(spec.n_symbols), -counts))
    rorder = np.lexsort((np.arange(spec.n_symbols), -rc))
    gorder = np.lexsort((np.arange(spec.n_symbols), -gaps))
    lab = spec.label
    out = {
        "n": n,
        "counts": counts,
        "expected": expected,
        "most": [(lab(int(i) + spec.offset), int(counts[i])) for i in order[:5]],
        "least": [(lab(int(i) + spec.offset), int(counts[i])) for i in order[::-1][:5]],
        "hot": [(lab(int(i) + spec.offset), int(rc[i])) for i in rorder[:5]],
        "cold": [(lab(int(i) + spec.offset), int(rc[i])) for i in rorder[::-1][:5]],
        "recent_n": recent.n,
        "recent_expected": rexp,
        "gaps": [(lab(int(i) + spec.offset), int(gaps[i])) for i in gorder[:15]],
        "mean_gap": (1.0 / spec.p_present) - 1.0,
    }
    if spec.kind == "3d":
        dig = np.zeros((3, 10))
        for vals in series.values:
            for v in vals:
                dig[0, v // 100] += 1
                dig[1, (v // 10) % 10] += 1
                dig[2, v % 10] += 1
        out["digits"] = dig
    if spec.kind == "bingo":
        tp = bingo_total_probs()
        tot = np.array([sum(v) for v in series.values]) if n else np.array([])
        out["totals"] = [(s, int((tot == s).sum()), tp[s] * n) for s in range(3, 19)]
        small = int((tot <= 9).sum())
        draw = int(((tot == 10) | (tot == 11)).sum())
        out["lhn"] = {"Nhỏ": small, "Hòa": draw, "Lớn": n - small - draw}
    if spec.bonus_n and spec.key == "lotto535":
        b = [x for x in series.bonus if x is not None]
        out["bonus_counts"] = np.bincount(np.asarray(b, dtype=np.int64) - 1, minlength=12) if b else np.zeros(12)
    return out


# ================================================================ 3–4. mô hình + walk-forward

def _top(scores: np.ndarray, k: int) -> np.ndarray:
    order = np.lexsort((np.arange(len(scores)), -scores))
    return order[:k]


@dataclass
class BtRow:
    key: str
    label: str
    n_trials: int
    hits: int
    opportunities: int
    hit_rate: float
    random_rate: float
    p_value: float
    mean_hits: float
    chance_mean: float


@dataclass
class Prediction:
    key: str
    label: str
    symbols: list[int]  # giá trị thật (1–55, 0–999, …)
    scores: np.ndarray
    bonus: int | None = None


class _State:
    """Trạng thái tăng dần cho mọi mô hình (dùng cho cả walk-forward và dự đoán cuối)."""

    def __init__(self, n_sym: int, halflife: float, p_present: float, use_markov: bool):
        self.n = n_sym
        self.counts = np.zeros(n_sym)
        self.rec = np.zeros(n_sym)
        self.decay = math.exp(-math.log(2.0) / max(halflife, 1e-9))
        self.last_seen = np.full(n_sym, -1, dtype=np.int64)
        self.gap_sum = np.zeros(n_sym)
        self.gap_n = np.zeros(n_sym)
        self.mu0 = 1.0 / max(p_present, 1e-9)
        self.t = 0
        self.use_markov = use_markov
        self.trans = np.ones((n_sym, n_sym)) if use_markov else None
        self.prev: np.ndarray | None = None

    def add(self, idx: np.ndarray) -> None:
        self.counts[idx] += 1
        self.rec *= self.decay
        self.rec[idx] += 1
        seen = self.last_seen[idx]
        m = seen >= 0
        if m.any():
            self.gap_sum[idx[m]] += self.t - seen[m]
            self.gap_n[idx[m]] += 1
        self.last_seen[idx] = self.t
        if self.use_markov and self.prev is not None and len(self.prev) and len(idx):
            self.trans[np.ix_(self.prev, idx)] += 1.0 / len(self.prev)
        self.prev = idx
        self.t += 1

    def scores(self, key: str) -> np.ndarray:
        if key == "bayes":
            return (self.counts + 1.0) / (self.counts.sum() + self.n)
        if key == "recency":
            w = self.rec + 1e-6
            return w / w.sum()
        if key == "gap":
            mu = (self.gap_sum + GAP_PRIOR * self.mu0) / (self.gap_n + GAP_PRIOR)
            open_gap = np.where(self.last_seen >= 0, self.t - 1 - self.last_seen, self.t)
            s = (open_gap + 0.5) / np.maximum(mu, 1e-9)
            return s / s.sum()
        if key == "markov" and self.use_markov:
            if self.prev is None or not len(self.prev):
                return np.full(self.n, 1.0 / self.n)
            rows = self.trans[self.prev]
            rows = rows / rows.sum(axis=1, keepdims=True)
            s = rows.sum(axis=0)
            return s / s.sum()
        return np.full(self.n, 1.0 / self.n)


def model_keys(spec: GameSpec) -> tuple[str, ...]:
    return tuple(k for k in MODEL_ORDER if k != "markov" or spec.n_symbols <= 80)


def walk_forward(series: Series, k: int | None = None, min_hist: int | None = None) -> list[BtRow]:
    spec = series.spec
    k = k or spec.k_pred
    n = series.n
    keys = model_keys(spec)
    min_hist = min(min_hist or spec.min_hist, max(10, n // 3))
    p0 = spec.p_present
    st = _State(spec.n_symbols, spec.recency_halflife, p0, "markov" in keys)
    rng = np.random.default_rng(RNG_SEED)
    hits = {key: 0 for key in ("random",) + keys}
    trials = 0
    for t in range(n):
        ev = series.present[t]
        if t >= min_hist:
            trials += 1
            mask = np.zeros(spec.n_symbols, dtype=bool)
            mask[ev] = True
            for key in keys:
                hits[key] += int(mask[_top(st.scores(key), k)].sum())
            hits["random"] += int(mask[rng.choice(spec.n_symbols, size=k, replace=False)].sum())
        st.add(ev)
    out = []
    for key in ("random",) + keys:
        opp = trials * k
        h = hits[key]
        out.append(BtRow(
            key=key,
            label=MODEL_LABELS[key],
            n_trials=trials,
            hits=h,
            opportunities=opp,
            hit_rate=h / opp if opp else 0.0,
            random_rate=p0,
            p_value=binomial_sf(h, opp, p0) if opp else 1.0,
            mean_hits=h / trials if trials else 0.0,
            chance_mean=k * p0,
        ))
    return out


def bonus_walk_forward(series: Series, min_hist: int = 100) -> list[BtRow]:
    """Lotto 5/35: dự đoán 1 số đặc biệt (1–12) mỗi kỳ."""
    b = [x for x in series.bonus if x is not None]
    if len(b) < 30:
        return []
    min_hist = min(min_hist, len(b) // 3)
    st = _State(12, series.spec.recency_halflife, 1 / 12, True)
    rng = np.random.default_rng(RNG_SEED + 1)
    keys = MODEL_ORDER
    hits = {key: 0 for key in ("random",) + keys}
    trials = 0
    for t, x in enumerate(b):
        if t >= min_hist:
            trials += 1
            for key in keys:
                hits[key] += int(_top(st.scores(key), 1)[0] == x - 1)
            hits["random"] += int(rng.integers(12) == x - 1)
        st.add(np.array([x - 1]))
    return [BtRow(key, MODEL_LABELS[key], trials, hits[key], trials, hits[key] / trials if trials else 0.0,
                  1 / 12, binomial_sf(hits[key], trials, 1 / 12) if trials else 1.0,
                  hits[key] / trials if trials else 0.0, 1 / 12) for key in ("random",) + keys]


def predict_next(series: Series) -> dict[str, Prediction]:
    spec = series.spec
    keys = model_keys(spec)
    st = _State(spec.n_symbols, spec.recency_halflife, spec.p_present, "markov" in keys)
    for idx in series.present:
        st.add(idx)
    bst = None
    if spec.key == "lotto535":
        bst = _State(12, spec.recency_halflife, 1 / 12, True)
        for x in series.bonus:
            if x is not None:
                bst.add(np.array([x - 1]))
    out = {}
    for key in keys:
        sc = st.scores(key)
        top = _top(sc, spec.k_pred)
        syms = sorted(int(i) + spec.offset for i in top) if spec.kind in ("pick", "keno") else [int(i) + spec.offset for i in top]
        bonus = int(_top(bst.scores(key), 1)[0]) + 1 if bst is not None else None
        out[key] = Prediction(key, MODEL_LABELS[key], syms, sc, bonus)
    return out


# ================================================================ kỳ tới + câu trung thực

@dataclass
class NextTarget:
    draw_id: str
    date: str | None
    time: str | None
    after_id: str
    after_date: str
    note: str = ""


def next_target(series: Series) -> NextTarget | None:
    if series.n == 0:
        return None
    spec = series.spec
    last_id, last_date = series.ids[-1], series.dates[-1]
    nid = next_draw_id(last_id)
    if spec.interval_min:
        return NextTarget(nid, None, None, last_id, last_date,
                          note=f"kỳ ngay sau #{last_id} ({spec.interval_min} phút/kỳ). Nguồn chậm vài giờ nên kỳ này có thể đã quay — "
                               "mô hình vẫn chưa thấy kết quả, đối chiếu vẫn công bằng.")
    slot = None
    if len(spec.draw_times) > 1:
        slot = sum(1 for d in series.dates if d == last_date) - 1
    d, tm = next_scheduled(spec, last_date, slot)
    return NextTarget(nid, d, tm, last_id, last_date)


def honest_line(bt: BtRow | None, k: int, unit: str = "số") -> str:
    if bt is None or bt.n_trials <= 0:
        return "Chưa đủ dữ liệu để backtest."
    p = bt.p_value
    if p >= 0.05:
        verdict = "không tốt hơn chọn ngẫu nhiên"
    else:
        verdict = "nhỉnh hơn ngẫu nhiên trên dữ liệu cũ, nhưng có thể do may (đã thử nhiều mô hình)"
    n = f"{bt.n_trials:,}".replace(",", ".")
    if k == 1:
        return (f"Backtest {n} kỳ: số dự đoán có mặt {format_vn(100 * bt.hit_rate, 1)}% số kỳ, "
                f"ngẫu nhiên {format_vn(100 * bt.random_rate, 1)}% ({p_label(p)}) — {verdict}.")
    return (f"Backtest {n} kỳ: trung bình trùng {format_vn(bt.mean_hits, 2)}/{k} {unit} mỗi kỳ, "
            f"ngẫu nhiên {format_vn(bt.chance_mean, 2)} ({p_label(p)}) — {verdict}.")


def p_label(p: float) -> str:
    """«p = 0,047» thay vì làm tròn thành 0,05 khi sát ngưỡng."""
    if 0.01 <= p < 0.1:
        return "p = " + f"{p:.3f}".replace(".", ",")
    return format_p(p)


@dataclass
class GameAnalysis:
    spec: GameSpec
    series: Series
    tests: list[TestRow]
    stats: dict
    backtest: list[BtRow]
    bonus_backtest: list[BtRow]
    predictions: dict[str, Prediction]
    target: NextTarget | None


def analyze(conn: sqlite3.Connection, game: str) -> GameAnalysis:
    series = load_series(conn, game)
    return analyze_series(series)


def analyze_series(series: Series) -> GameAnalysis:
    spec = series.spec
    if series.n == 0:
        return GameAnalysis(spec, series, [], pattern_stats(series), [], [], {}, None)
    return GameAnalysis(
        spec=spec,
        series=series,
        tests=randomness_tests(series),
        stats=pattern_stats(series),
        backtest=walk_forward(series),
        bonus_backtest=bonus_walk_forward(series) if spec.key == "lotto535" else [],
        predictions=predict_next(series),
        target=next_target(series),
    )


def bt_row(analysis: GameAnalysis, key: str) -> BtRow | None:
    for r in analysis.backtest:
        if r.key == key:
            return r
    return None


def save_next_predictions(conn: sqlite3.Connection, analysis: GameAnalysis) -> int:
    """Lưu dự đoán kỳ tới của mọi mô hình (giữ bản đầu nếu đã có)."""
    from xsxs.vl_store import save_prediction

    if analysis.target is None:
        return 0
    spec = analysis.spec
    saved = 0
    for key, pred in analysis.predictions.items():
        ok = save_prediction(
            conn,
            game=spec.key,
            target_draw=analysis.target.draw_id,
            target_date=analysis.target.date,
            target_time=analysis.target.time,
            model=key,
            model_label=pred.label,
            predicted=[spec.label(s) for s in pred.symbols],
            pred_bonus=spec.label(pred.bonus) if pred.bonus is not None else None,
            k=spec.k_pred,
            chance=spec.chance_matches,
            data_last=analysis.target.after_id,
            note=None,
        )
        saved += int(ok)
    conn.commit()
    return saved
