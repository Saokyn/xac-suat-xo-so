# -*- coding: utf-8 -*-
"""Mô hình «kiểu chứng khoán» cho xổ số — chỉ dùng numpy.

Mỗi con số (hoặc chữ số ở một hàng) được xem như một «mã cổ phiếu»: chuỗi thời gian
số lần xuất hiện mỗi kỳ. Các mô hình kỹ thuật (giao cắt trung bình động, đà tăng,
làm trơn hàm mũ, hồi quy về trung bình, hồi quy logistic, hồi quy ridge) chấm điểm
từng ký hiệu CHỈ bằng các kỳ trước đó; chọn k ký hiệu điểm cao nhất.

Backtest walk-forward: ở mỗi kỳ t (từ min_hist), mô hình chỉ thấy dữ liệu < t.
Kiểm định so với chọn ngẫu nhiên bằng phương sai null CHÍNH XÁC của tổng k phần tử
lấy không hoàn lại (chọn ngẫu nhiên/độc lập với kết quả hoán vị được), cộng dồn
theo kỳ → z → p một phía. Hiệu chỉnh đa kiểm định Holm trong mỗi trò chơi.
«Chọn mô hình tốt nhất» là lồng walk-forward: tại kỳ t dùng mô hình có tổng trúng
cao nhất trên các kỳ < t.
"""
from __future__ import annotations

import math
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

ALPHA = 0.05

BASE_MODELS = ("ma_cross", "momentum", "ewma", "mean_rev", "logit", "ridge")
TESTED = BASE_MODELS + ("ensemble", "best_past")
ALL_ROWS = TESTED + ("random",)

MODEL_NAMES = {
    "ma_cross": "Giao cắt trung bình động (MA10/MA50)",
    "momentum": "Đà tăng (độ dốc 30 kỳ)",
    "ewma": "Làm trơn hàm mũ (EWMA)",
    "mean_rev": "Hồi quy về trung bình (z-score)",
    "logit": "Hồi quy logistic (biến trễ)",
    "ridge": "Hồi quy ridge (đặc trưng cuộn)",
    "ensemble": "Đồng thuận — chạy song song 6 mô hình",
    "best_past": "Chọn mô hình tốt nhất theo quá khứ",
    "random": "Chọn ngẫu nhiên (đối chứng)",
}
MODEL_SHORT = {
    "ma_cross": "MA", "momentum": "Đà tăng", "ewma": "EWMA", "mean_rev": "Hồi TB",
    "logit": "Logistic", "ridge": "Ridge", "ensemble": "Đồng thuận", "best_past": "Tốt nhất",
    "random": "Ngẫu nhiên",
}
MODEL_EXPLAIN = {
    "ma_cross": "Chọn số có tần suất 10 kỳ gần đây cao hơn tần suất 50 kỳ — như cổ phiếu vừa «cắt lên».",
    "momentum": "Chọn số có xu hướng ra ngày càng nhiều trong 30 kỳ gần nhất (đường xu hướng dốc lên).",
    "ewma": "Cộng dồn số lần ra, kỳ càng gần càng nặng ký; chọn số «nóng» nhất.",
    "mean_rev": "Chọn số đang ra ít hơn bình thường nhiều nhất (200 kỳ), đoán là sắp «bật lại».",
    "logit": "Học từ dữ liệu cũ: vừa ra, vắng bao lâu, tần suất gần đây ảnh hưởng ra sao đến kỳ sau.",
    "ridge": "Kết hợp tần suất 5–100 kỳ, độ dốc, số kỳ vắng với trọng số học từ dữ liệu cũ.",
    "ensemble": "Chạy cả 6 mô hình cùng lúc, cộng thứ hạng của từng số, chọn số được xếp cao nhất chung.",
    "best_past": "Mỗi kỳ dùng mô hình đang dẫn đầu tính đến kỳ trước — không nhìn trước kết quả.",
    "random": "Bốc thăm ngẫu nhiên — mốc để so sánh. Nếu dòng này cũng «nhỉnh hơn» thì đó chính là may rủi.",
}

VERDICT_REAL = "Tốt hơn thật"
VERDICT_LUCK = "Nhỉnh hơn nhưng có thể do may"
VERDICT_SAME = "Ngang ngẫu nhiên"
VERDICT_WORSE = "Kém hơn ngẫu nhiên"

ENS_MODEL = "stock_ens"
ENS_LABEL = "Đồng thuận mô hình chứng khoán"

PROBLEM_KEYS = ("mega", "power655", "lotto535", "max3d", "max3dpro", "mn_lo2", "mn_gdb6")
PROBLEM_TITLES = {
    "mega": "Mega 6/45",
    "power655": "Power 6/55",
    "lotto535": "Lotto 5/35",
    "max3d": "Max 3D",
    "max3dpro": "Max 3D Pro",
    "mn_lo2": "Miền Nam — lô 2 số GĐB",
    "mn_gdb6": "Miền Nam — GĐB 6 chữ số",
}


# ======================================================================== dữ liệu

@dataclass
class Problem:
    key: str
    title: str
    subs: list  # list[np.ndarray T×N_j] số lần xuất hiện
    ks: list  # k_j ký hiệu chọn ở mỗi chuỗi con
    sub_names: list  # tên chuỗi con ("" nếu chỉ một)
    ids: list
    dates: list
    min_hist: int = 100
    norm: np.ndarray | None = None  # mẫu số hiển thị mỗi kỳ (MN: số đài) — không ảnh hưởng kiểm định
    offset: int = 1  # nhãn = chỉ số + offset
    width: int = 2
    extra: dict = field(default_factory=dict)

    @property
    def T(self) -> int:
        return int(self.subs[0].shape[0]) if self.subs else 0

    @property
    def k_total(self) -> int:
        return int(sum(self.ks))

    def signature(self) -> tuple:
        tot = int(sum(int(c.sum()) for c in self.subs))
        return (self.key, self.T, self.ids[-1] if self.ids else None, tot)


def _binary(T: int, N: int, rows) -> np.ndarray:
    C = np.zeros((T, N), dtype=np.float64)
    for t, idx in enumerate(rows):
        C[t, idx] = 1.0
    return C


def load_problem(conn: sqlite3.Connection, key: str) -> Problem | None:
    conn.row_factory = sqlite3.Row
    if key == "mega":
        rows = conn.execute(
            "SELECT draw_id, draw_date, n1,n2,n3,n4,n5,n6 FROM mega645 ORDER BY draw_id").fetchall()
        if not rows:
            return None
        idx = [[int(r[f"n{i}"]) - 1 for i in range(1, 7)] for r in rows]
        return Problem(key, PROBLEM_TITLES[key], [_binary(len(rows), 45, idx)], [6], [""],
                       [r["draw_id"] for r in rows], [r["draw_date"] for r in rows])
    if key in ("power655", "lotto535", "max3d", "max3dpro"):
        from xsxs.vl_analysis import load_series
        ser = load_series(conn, key)
        if ser.n == 0:
            return None
        spec = ser.spec
        if spec.kind == "3d":
            subs = []
            for pos in range(3):
                C = np.zeros((ser.n, 10))
                for t, vals in enumerate(ser.values):
                    for v in vals:
                        d = (int(v) // (10 ** (2 - pos))) % 10
                        C[t, d] += 1.0
                subs.append(C)
            return Problem(key, PROBLEM_TITLES[key], subs, [1, 1, 1],
                           ["Hàng trăm", "Hàng chục", "Hàng đơn vị"], list(ser.ids), list(ser.dates),
                           offset=0, width=1, extra={"series": ser})
        C = _binary(ser.n, spec.n_symbols, [list(p) for p in ser.present])
        return Problem(key, PROBLEM_TITLES[key], [C], [spec.k_pred], [""], list(ser.ids), list(ser.dates),
                       extra={"series": ser})
    if key in ("mn_lo2", "mn_gdb6"):
        rows = conn.execute(
            "SELECT draw_date, value FROM xsmn_prize WHERE prize='GDB' ORDER BY draw_date").fetchall()
        by_day: dict = {}
        for r in rows:
            digits = "".join(ch for ch in str(r["value"]) if ch.isdigit())
            if key == "mn_gdb6" and len(digits) != 6:
                continue
            if len(digits) < 2:
                continue
            by_day.setdefault(r["draw_date"], []).append(digits)
        days = sorted(by_day)
        if not days:
            return None
        T = len(days)
        S = np.array([len(by_day[d]) for d in days], dtype=np.float64)
        if key == "mn_lo2":
            C = np.zeros((T, 100))
            for t, d in enumerate(days):
                for v in by_day[d]:
                    C[t, int(v[-2:])] += 1.0
            return Problem(key, PROBLEM_TITLES[key], [C], [10], [""], days, days, min_hist=200,
                           norm=S, offset=0, width=2)
        subs = [np.zeros((T, 10)) for _ in range(6)]
        for t, d in enumerate(days):
            for v in by_day[d]:
                for pos in range(6):
                    subs[pos][t, int(v[pos])] += 1.0
        names = ["Hàng trăm nghìn", "Hàng chục nghìn", "Hàng nghìn", "Hàng trăm", "Hàng chục", "Hàng đơn vị"]
        return Problem(key, PROBLEM_TITLES[key], subs, [1] * 6, names, days, days, min_hist=200,
                       norm=S, offset=0, width=1)
    raise KeyError(key)


# ======================================================================== đặc trưng

def _window_sum(A: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray]:
    """A: cumsum có hàng 0 = 0, shape (T+1, N). Trả (tổng w kỳ trước t, số kỳ thực có)."""
    T1 = A.shape[0]
    tt = np.arange(T1)
    lo = np.maximum(tt - w, 0)
    return A - A[lo], (tt - lo).astype(np.float64)[:, None]


def features(C: np.ndarray) -> dict:
    """Mọi đặc trưng ở hàng t chỉ dùng C[:t] (hàng T = dự đoán kỳ tới). Shape (T+1, N)."""
    T, N = C.shape
    A = np.zeros((T + 1, N))
    A[1:] = np.cumsum(C, axis=0)
    tt = np.arange(T + 1, dtype=np.float64)[:, None]
    pbar = A.sum(axis=1, keepdims=True) / (np.maximum(tt, 1.0) * N)
    pbar = np.where(pbar > 0, pbar, 1.0)

    def rate(w):
        s, n = _window_sum(A, w)
        return s / np.maximum(n, 1.0)

    f = {"pbar": pbar}
    for w in (5, 10, 20, 50, 100):
        f[f"r{w}"] = rate(w)
    s200, n200 = _window_sum(A, 200)
    mu = s200.mean(axis=1, keepdims=True)
    sd = s200.std(axis=1, keepdims=True)
    f["z200"] = np.where(sd > 0, (s200 - mu) / np.where(sd > 0, sd, 1.0), 0.0)

    # độ dốc hồi quy tuyến tính 30 kỳ (cumsum có trọng số)
    L = 30
    sidx = np.arange(T, dtype=np.float64)[:, None]
    B = np.zeros((T + 1, N))
    B[1:] = np.cumsum(C * sidx, axis=0)
    t_i = np.arange(T + 1)
    n = np.minimum(t_i, L)
    lo = t_i - n
    Sy = A - A[lo]
    Sxy = (B - B[lo]) - lo[:, None] * Sy
    nf = n.astype(np.float64)[:, None]
    xm = (nf - 1) / 2
    Sxx = nf * (nf * nf - 1) / 12
    f["slope"] = np.where(Sxx > 0, (Sxy - xm * Sy) / np.where(Sxx > 0, Sxx, 1.0), 0.0)

    # EWMA (half-life 15 kỳ) và số kỳ vắng
    a = 1 - 0.5 ** (1 / 15)
    E = np.zeros((T + 1, N))
    G = np.zeros((T + 1, N))
    e = np.zeros(N)
    g = np.zeros(N)
    for t in range(T):
        e = (1 - a) * e + a * C[t]
        g = np.where(C[t] > 0, 0.0, g + 1.0)
        E[t + 1] = e
        G[t + 1] = g
    f["ewma"] = E
    f["gap"] = G
    lag1 = np.zeros((T + 1, N))
    lag1[1:] = C
    lag2 = np.zeros((T + 1, N))
    lag2[2:] = C[:-1]
    f["lag1"] = lag1
    f["lag2"] = lag2
    return f


def _design_logit(f: dict) -> np.ndarray:
    pb = f["pbar"]
    cols = [np.ones_like(f["r10"]), f["r10"] / pb, f["r50"] / pb, f["ewma"] / pb,
            np.minimum(f["gap"] * pb, 10.0), f["lag1"] / pb, f["lag2"] / pb]
    return np.stack(cols, axis=-1)


def _design_ridge(f: dict) -> np.ndarray:
    pb = f["pbar"]
    cols = [np.ones_like(f["r5"])] + [f[f"r{w}"] / pb for w in (5, 10, 20, 50, 100)] + [
        f["ewma"] / pb, np.minimum(f["gap"] * pb, 10.0), f["slope"] / pb, f["z200"]]
    return np.stack(cols, axis=-1)


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def logit_scores(C: np.ndarray, f: dict, start: int, refit: int = 0, window: int = 500,
                 lam: float = 1.0) -> np.ndarray:
    """Hồi quy logistic gộp mọi ký hiệu, khớp lại mỗi `refit` kỳ trên `window` kỳ gần nhất (< t)."""
    T, N = C.shape
    X = _design_logit(f)  # (T+1, N, d)
    d = X.shape[-1]
    Y = (C > 0).astype(np.float64)
    refit = refit or max(10, T // 60)
    beta = np.zeros(d)
    betas = np.zeros((T + 1, d))
    first = max(20, min(start, 60))
    for t in range(T + 1):
        if t >= first and (t == first or (t - first) % refit == 0 or t == T):
            s0 = max(1, t - window)
            Xs = X[s0:t].reshape(-1, d)
            ys = Y[s0:t].reshape(-1)
            b = beta.copy()
            for _ in range(5):
                p = _sigmoid(Xs @ b)
                W = p * (1 - p)
                H = Xs.T @ (Xs * W[:, None]) + lam * np.eye(d)
                g = Xs.T @ (ys - p) - lam * b
                step = np.linalg.solve(H, g)
                b = b + step
                if np.max(np.abs(step)) < 1e-6:
                    break
            beta = b
        betas[t] = beta
    return np.einsum("tnd,td->tn", X, betas)


def ridge_scores(C: np.ndarray, f: dict, lam_rel: float = 1e-3) -> np.ndarray:
    """Ridge mở rộng dần: beta_t khớp trên mọi cặp (đặc trưng hàng s, C[s]) với s < t."""
    T, N = C.shape
    X = _design_ridge(f)  # (T+1, N, d)
    d = X.shape[-1]
    Xt = X[:T]
    G = np.einsum("tnd,tne->tde", Xt, Xt)
    b = np.einsum("tnd,tn->td", Xt, C)
    cG = np.zeros((T + 1, d, d))
    cb = np.zeros((T + 1, d))
    cG[1:] = np.cumsum(G, axis=0)
    cb[1:] = np.cumsum(b, axis=0)
    tr = np.trace(cG, axis1=1, axis2=2) / d
    lam = lam_rel * np.maximum(tr, 1.0)
    A = cG + lam[:, None, None] * np.eye(d)[None]
    beta = np.linalg.solve(A, cb[..., None])[..., 0]
    return np.einsum("tnd,td->tn", X, beta)


def model_scores(C: np.ndarray, start: int) -> dict:
    f = features(C)
    sc = {
        "ma_cross": f["r10"] - f["r50"],
        "momentum": f["slope"],
        "ewma": f["ewma"],
        "mean_rev": -f["z200"],
        "logit": logit_scores(C, f, start),
        "ridge": ridge_scores(C, f),
    }
    ranks = [np.argsort(np.argsort(sc[m], axis=1, kind="stable"), axis=1, kind="stable") for m in BASE_MODELS]
    sc["ensemble"] = np.mean(ranks, axis=0)
    return sc


def top_k(scores: np.ndarray, k: int) -> np.ndarray:
    """Chỉ số k ký hiệu điểm cao nhất mỗi hàng (hoà → chỉ số nhỏ hơn)."""
    return np.argsort(-scores, axis=1, kind="stable")[:, :k]


# ======================================================================== kiểm định

def holm(pvals) -> list:
    p = np.asarray(pvals, dtype=float)
    m = len(p)
    order = np.argsort(p, kind="stable")
    adj = np.empty(m)
    run = 0.0
    for i, j in enumerate(order):
        run = max(run, min(1.0, (m - i) * p[j]))
        adj[j] = run
    return adj.tolist()


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2))


@dataclass
class Row:
    key: str
    name: str
    explain: str
    hits: float  # tổng trúng (có trọng số)
    mean: float  # trung bình trúng mỗi kỳ (có trọng số)
    chance: float  # mức ngẫu nhiên mỗi kỳ
    z: float
    p: float  # một phía (tốt hơn ngẫu nhiên)
    p_holm: float | None
    verdict: str
    picks: list  # dự đoán kỳ tới: list theo chuỗi con của nhãn
    note: str = ""


@dataclass
class StockResult:
    key: str
    title: str
    n_draws: int
    n_trials: int
    first_trial: str
    last_date: str
    last_id: str
    k_total: int
    rows: list
    seconds: float
    unit: str
    best_choice: str  # mô hình mà «tốt nhất theo quá khứ» chọn cho kỳ tới
    sub_names: list
    width: int
    headline: str = ""
    extra: dict = field(default_factory=dict)

    def row(self, key: str) -> Row | None:
        for r in self.rows:
            if r.key == key:
                return r
        return None


def _verdict(diff: float, p: float, p_holm: float | None, m: int) -> str:
    if p_holm is not None and diff > 0 and p_holm < ALPHA:
        return VERDICT_REAL
    if diff > 0 and p < ALPHA:
        return VERDICT_LUCK
    if diff < 0 and (1 - p) < ALPHA / max(1, m):
        return VERDICT_WORSE
    return VERDICT_SAME


def evaluate(prob: Problem, seed: int = 20261209) -> StockResult:
    t0c = time.perf_counter()
    T = prob.T
    start = min(prob.min_hist, max(10, T // 3))
    trials = np.arange(start, T)
    norm = prob.norm if prob.norm is not None else np.ones(T)
    chance_t = np.zeros(T)
    var_t = np.zeros(T)
    for C, k in zip(prob.subs, prob.ks):
        N = C.shape[1]
        chance_t += k * C.mean(axis=1)
        var_t += k * (N - k) / (N - 1) * C.var(axis=1)

    hits = {m: np.zeros(T) for m in BASE_MODELS + ("ensemble", "random")}
    nxt = {m: [] for m in BASE_MODELS + ("ensemble", "random")}
    rng = np.random.default_rng(seed)
    for C, k in zip(prob.subs, prob.ks):
        sc = model_scores(C, start)
        Cp = np.vstack([C, np.zeros((1, C.shape[1]))])
        for m in BASE_MODELS + ("ensemble",):
            pk = top_k(sc[m], k)
            hits[m] += np.take_along_axis(Cp, pk, axis=1).sum(axis=1)[:T]
            nxt[m].append(sorted(int(x) for x in pk[T]))
        rnd = np.argsort(rng.random((T + 1, C.shape[1])), axis=1)[:, :k]
        hits["random"] += np.take_along_axis(Cp, rnd, axis=1).sum(axis=1)[:T]
        nxt["random"].append(sorted(int(x) for x in rnd[T]))

    # lồng walk-forward: tại t dùng mô hình có tổng trúng cao nhất trên các kỳ thử < t
    cand = BASE_MODELS + ("ensemble",)
    H = np.stack([hits[m] for m in cand])  # (M, T)
    Hm = np.zeros_like(H)
    Hm[:, start:] = H[:, start:]
    cum = np.cumsum(Hm, axis=1)
    before = np.zeros_like(cum)
    before[:, 1:] = cum[:, :-1]
    # hoà → ưu tiên «ensemble» (đứng cuối) rồi tới thứ tự liệt kê; dùng nhiễu xác định rất nhỏ
    tie = np.array([0.0] * (len(cand) - 1) + [1e-9])[:, None]
    choice = np.argmax(before + tie, axis=0)
    hits["best_past"] = H[choice, np.arange(T)]
    final_choice = int(np.argmax(cum[:, -1] + tie[:, 0]))
    nxt["best_past"] = nxt[cand[final_choice]]
    hits["best_past_choice"] = choice

    cs = float(np.sum(chance_t[trials]))
    sd = math.sqrt(float(np.sum(var_t[trials]))) or 1.0
    wsum = float(np.sum(norm[trials])) or 1.0
    raw = {}
    for m in ALL_ROWS:
        h = float(np.sum(hits[m][trials]))
        z = (h - cs) / sd
        raw[m] = (h, z, _norm_sf(z))
    adj = holm([raw[m][2] for m in TESTED])
    padj = dict(zip(TESTED, adj))
    rows = []
    for m in ALL_ROWS:
        h, z, p = raw[m]
        mean = h / wsum
        chance = cs / wsum
        ph = padj.get(m)
        v = _verdict(mean - chance, p, ph, len(TESTED)) if m != "random" else (
            VERDICT_SAME if p >= ALPHA and p <= 1 - ALPHA else _verdict(mean - chance, p, None, 1))
        labels = [[str(x + prob.offset).zfill(prob.width) for x in sub] for sub in nxt[m]]
        note = ""
        if m == "best_past":
            note = f"Kỳ tới dùng: {MODEL_NAMES[cand[final_choice]]}"
        rows.append(Row(m, MODEL_NAMES[m], MODEL_EXPLAIN[m], h, mean, chance, z, p, ph, v, labels, note))
    unit = {
        "mega": "số trùng / 6", "power655": "số trùng / 6", "lotto535": "số trùng / 5",
        "max3d": "chữ số đúng hàng / 60", "max3dpro": "chữ số đúng hàng / 60",
        "mn_lo2": "tỉ lệ đài có lô GĐB trong 10 số", "mn_gdb6": "chữ số đúng hàng / 6 (mỗi đài)",
    }[prob.key]
    res = StockResult(prob.key, prob.title, T, len(trials), prob.dates[start] if len(trials) else "",
                      prob.dates[-1], prob.ids[-1], prob.k_total, rows, 0.0, unit,
                      cand[final_choice], prob.sub_names, prob.width)
    res.extra["trial_hits"] = {m: hits[m][trials].copy() for m in ALL_ROWS}
    res.extra["choice"] = [cand[i] for i in choice[trials]]
    res.headline = headline(res)
    res.seconds = time.perf_counter() - t0c
    return res


def headline(res: StockResult) -> str:
    tested = [r for r in res.rows if r.key in TESTED]
    real = [r for r in tested if r.verdict == VERDICT_REAL]
    luck = [r for r in tested if r.verdict == VERDICT_LUCK]
    best = min(tested, key=lambda r: r.p)
    if real:
        names = ", ".join(MODEL_SHORT[r.key] for r in real)
        return (f"Có {len(real)} mô hình tốt hơn ngẫu nhiên sau hiệu chỉnh Holm ({names}). "
                f"Mức chênh vẫn nhỏ — xem cột «Chênh» trước khi tin.")
    if luck:
        return (f"Không mô hình nào tốt hơn ngẫu nhiên sau hiệu chỉnh cho {len(tested)} phép thử. "
                f"{MODEL_SHORT[best.key]} nhỉnh hơn (p gốc {fmt_p(best.p)}) nhưng sau hiệu chỉnh "
                f"{fmt_p(best.p_holm)} — có thể chỉ do may.")
    return (f"Không mô hình nào tốt hơn chọn ngẫu nhiên (thử {len(tested)} cách, "
            f"p nhỏ nhất sau hiệu chỉnh {fmt_p(best.p_holm)}).")


def fmt_p(p: float | None) -> str:
    if p is None:
        return "—"
    if p < 0.001:
        return "p < 0,001"
    return "p = " + f"{p:.3f}".replace(".", ",")


# ======================================================================== bộ nhớ đệm

_CACHE: dict = {}
_LOCK = threading.Lock()


def compute(conn: sqlite3.Connection, key: str, use_cache: bool = True) -> StockResult | None:
    prob = load_problem(conn, key)
    if prob is None or prob.T < 30:
        return None
    sig = prob.signature()
    with _LOCK:
        if use_cache and sig in _CACHE:
            return _CACHE[sig]
    res = evaluate(prob)
    res.extra["problem_extra"] = {k: v for k, v in prob.extra.items() if k == "series"}
    with _LOCK:
        for old in [s for s in _CACHE if s[0] == key]:
            _CACHE.pop(old, None)
        _CACHE[sig] = res
    return res


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


# ======================================================================== kỳ tới + lưu lịch sử

@dataclass
class NextInfo:
    game: str  # khoá prediction_log
    target_draw: str
    target_date: str | None
    target_time: str | None
    after: str
    predicted: list  # nhãn lưu vào lịch sử
    k: int
    chance: float
    note: str | None = None
    caption: str = ""


def next_info(conn: sqlite3.Connection, res: StockResult) -> NextInfo | None:
    ens = res.row("ensemble")
    if ens is None:
        return None
    conn.row_factory = sqlite3.Row
    if res.key == "mega":
        from xsxs.games import next_draw_id
        from xsxs.next_card import next_mega_date
        tid = next_draw_id(res.last_id)
        nums = sorted(ens.picks[0])
        return NextInfo("mega", tid, next_mega_date(res.last_date), "18:00", res.last_id, nums, 6, 36 / 45,
                        caption=f"Kỳ #{tid}")
    if res.key in ("power655", "lotto535", "max3d", "max3dpro"):
        from xsxs.games import GAMES
        from xsxs.vl_analysis import load_series, next_target
        spec = GAMES[res.key]
        ser = res.extra.get("problem_extra", {}).get("series") or load_series(conn, res.key)
        tgt = next_target(ser)
        if tgt is None:
            return None
        if spec.kind == "3d":
            num = "".join(sub[0] for sub in ens.picks)
            return NextInfo(res.key, tgt.draw_id, tgt.date, tgt.time, tgt.after_id, [num], 1,
                            1 - (1 - 1 / 1000) ** spec.k_draw, caption=f"Kỳ #{tgt.draw_id}")
        return NextInfo(res.key, tgt.draw_id, tgt.date, tgt.time, tgt.after_id, sorted(ens.picks[0]),
                        spec.k_pred, spec.chance_matches, caption=f"Kỳ #{tgt.draw_id}")
    if res.key in ("mn_lo2", "mn_gdb6"):
        from xsxs.next_card import _expected_max_binom
        from xsxs.weekday_map import load_schedule
        r = conn.execute("SELECT MAX(draw_date) AS d FROM xsmn_day").fetchone()
        last_day = (r["d"] if r and r["d"] else res.last_date)
        tdate = (date.fromisoformat(last_day) + timedelta(days=1)).isoformat()
        allowed = tuple(load_schedule(conn).stations_on(date.fromisoformat(tdate).weekday()))
        s = max(1, len(allowed))
        if res.key == "mn_lo2":
            return NextInfo("mn_lo2", tdate, tdate, "16:15", last_day, sorted(ens.picks[0]), s, 0.1 * s,
                            note=", ".join(allowed), caption=f"{len(allowed)} đài")
        num = "".join(sub[0] for sub in ens.picks)
        return NextInfo("mn_gdb6", tdate, tdate, "16:15", last_day, [num], 6, _expected_max_binom(s),
                        note=", ".join(allowed), caption=f"{len(allowed)} đài")
    return None


def save_ensemble(conn: sqlite3.Connection, res: StockResult) -> tuple[NextInfo | None, bool]:
    """Lưu dự đoán đồng thuận vào lịch sử (giữ bản đầu tiên nếu đã có)."""
    from xsxs.vl_store import reconcile_predictions, save_prediction
    info = next_info(conn, res)
    if info is None:
        return None, False
    ok = save_prediction(conn, game=info.game, target_draw=info.target_draw, target_date=info.target_date,
                         target_time=info.target_time, model=ENS_MODEL, model_label=ENS_LABEL,
                         predicted=info.predicted, k=info.k, chance=info.chance, data_last=info.after,
                         note=info.note)
    reconcile_predictions(conn)
    conn.commit()
    return info, bool(ok)


def problems_for_page(page: str) -> tuple:
    return {"mega": ("mega",), "mn": ("mn_lo2", "mn_gdb6")}.get(page, (page,))
