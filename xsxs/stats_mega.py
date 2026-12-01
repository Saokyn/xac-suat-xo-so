"""Thống kê mẫu hình Mega 6/45 — tính từ dữ liệu đã lưu, không bịa số."""
from __future__ import annotations

import math
from collections import Counter
from itertools import combinations

from xsxs.db import all_draws, first_last, frequencies


def chi2_sf(x: float, df: float) -> float:
    """P(X ≥ x) với X ~ chi-bình phương (df bậc tự do) = Q(df/2, x/2)."""
    if x <= 0:
        return 1.0
    if df <= 0:
        return 0.0
    return _gammaincc(df / 2.0, x / 2.0)


def _gammaincc(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x)."""
    if x < 0 or a <= 0:
        return 1.0
    if x == 0:
        return 1.0
    if x < a + 1:
        return 1.0 - _gammainc_series(a, x)
    return _gammaincc_cf(a, x)


def _gammainc_series(a: float, x: float) -> float:
    # P(a,x) = x^a e^{-x} / Gamma(a) * Σ x^n / (a(a+1)…(a+n))
    gln = math.lgamma(a)
    term = 1.0 / a
    total = term
    for n in range(1, 400):
        term *= x / (a + n)
        total += term
        if abs(term) < abs(total) * 1e-15:
            break
    return math.exp(-x + a * math.log(x) - gln) * total


def _gammaincc_cf(a: float, x: float) -> float:
    # Lentz continued fraction for Q(a,x)
    gln = math.lgamma(a)
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 400):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return math.exp(-x + a * math.log(x) - gln) * h


def format_vn(n: float, digits: int = 1) -> str:
    fmt = f"{{:.{digits}f}}"
    return fmt.format(n).replace(".", ",")


def format_p(p: float) -> str:
    if p < 1e-4:
        return "p < 0,0001"
    if p < 0.01:
        return "p = " + format_vn(p, 4)
    return "p = " + format_vn(p, 2)


def chi_square_uniform(
    counts: list[int],
    n_draws: int,
    k_per_draw: int = 6,
    n_balls: int = 45,
) -> dict:
    expected = (n_draws * k_per_draw / n_balls) if n_draws else 0.0
    df = n_balls - 1
    if expected <= 0 or n_draws <= 0:
        return {
            "chi2": 0.0,
            "df": df,
            "p_value": 1.0,
            "expected": expected,
            "n_draws": n_draws,
            "sentence": "Chưa đủ dữ liệu để kiểm định chi-bình phương.",
        }
    chi2 = sum((c - expected) ** 2 / expected for c in counts)
    p = chi2_sf(chi2, df)
    p_s = format_p(p)
    chi_s = format_vn(chi2, 1)
    if p >= 0.05:
        sentence = (
            f"Tần suất {n_balls} số lệch khỏi mức đều trong phạm vi biến thiên "
            f"ngẫu nhiên thông thường (kiểm định chi-bình phương, {p_s}; "
            f"χ² = {chi_s} với {df} bậc tự do)."
        )
    else:
        sentence = (
            f"Tần suất {n_balls} số lệch khỏi mức đều nhiều hơn mức thường gặp "
            f"ở dữ liệu hoàn toàn ngẫu nhiên đều (kiểm định chi-bình phương, {p_s}; "
            f"χ² = {chi_s} với {df} bậc tự do). "
            f"Điều này không có nghĩa kỳ tới có thể đoán được."
        )
    return {
        "chi2": chi2,
        "df": df,
        "p_value": p,
        "expected": expected,
        "n_draws": n_draws,
        "sentence": sentence,
    }


def _row_numbers(row) -> list[int]:
    return [int(row[k]) for k in ("n1", "n2", "n3", "n4", "n5", "n6")]


def number_gaps(rows_newest_first) -> list[dict]:
    """Kỳ chưa về: số kỳ kể từ lần xuất hiện gần nhất (0 = có trong kỳ mới nhất)."""
    last_index: dict[int, int] = {}
    last_date: dict[int, str] = {}
    last_id: dict[int, str] = {}
    for i, row in enumerate(rows_newest_first):
        for n in _row_numbers(row):
            if n not in last_index:
                last_index[n] = i
                last_date[n] = row["draw_date"]
                last_id[n] = row["draw_id"]
    n_draws = len(rows_newest_first)
    out = []
    for n in range(1, 46):
        gap = last_index[n] if n in last_index else n_draws
        out.append(
            {
                "number": n,
                "gap": gap,
                "last_date": last_date.get(n),
                "last_id": last_id.get(n),
            }
        )
    out.sort(key=lambda r: (-r["gap"], r["number"]))
    return out


def top_combos(rows, k: int, limit: int = 10) -> list[tuple[tuple[int, ...], int]]:
    c: Counter = Counter()
    for row in rows:
        nums = sorted(_row_numbers(row))
        for comb in combinations(nums, k):
            c[tuple(comb)] += 1
    return c.most_common(limit)


def extremum(counts: list[int], expected: float, want: str) -> dict:
    """want='max' hoặc 'min'. counts[0] = số 1."""
    if not counts:
        return {"number": None, "count": 0, "delta": 0.0, "expected": expected}
    if want == "max":
        cnt = max(counts)
    else:
        cnt = min(counts)
    # nếu hòa, lấy số nhỏ nhất
    number = next(i + 1 for i, c in enumerate(counts) if c == cnt)
    return {
        "number": number,
        "count": cnt,
        "delta": cnt - expected,
        "expected": expected,
        "tied": [i + 1 for i, c in enumerate(counts) if c == cnt],
    }


def build_mega_stats(conn, last_n: int | None = None) -> dict:
    """Gom mọi số liệu tab Thống kê mẫu hình từ CSDL hiện có."""
    rows_all = all_draws(conn, newest_first=True)
    first, last = first_last(conn)
    counts, n = frequencies(conn, last_n=last_n)
    expected = (n * 6 / 45.0) if n else 0.0
    chi = chi_square_uniform(counts, n)
    rows_range = rows_all[:n] if last_n else rows_all
    counts_100, n100 = frequencies(conn, last_n=100) if len(rows_all) else ([], 0)
    exp100 = (n100 * 6 / 45.0) if n100 else 0.0
    gaps = number_gaps(rows_all)
    latest_nums = _row_numbers(last) if last else []
    return {
        "n": n,
        "n_all": len(rows_all),
        "first": first,
        "last": last,
        "latest_numbers": latest_nums,
        "counts": counts,
        "expected": expected,
        "chi": chi,
        "most": extremum(counts, expected, "max"),
        "least": extremum(counts, expected, "min"),
        "hot100": extremum(counts_100, exp100, "max") if n100 else None,
        "cold100": extremum(counts_100, exp100, "min") if n100 else None,
        "n100": n100,
        "expected100": exp100,
        "gaps": gaps,
        "pairs": top_combos(rows_range, 2, 10),
        "triples": top_combos(rows_range, 3, 10),
        "range_n": last_n,
    }
