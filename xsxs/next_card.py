# -*- coding: utf-8 -*-
"""Dữ liệu thẻ «Dự đoán kỳ tới» cho Mega 6/45 và miền Nam (lô 2 số GĐB, GĐB 6 chữ số).

Tính trong luồng nền; lưu dự đoán vào prediction_log (giữ bản đầu tiên).
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from xsxs.calendar_mega import is_mega_no_draw, is_scheduled_mega_weekday
from xsxs.games import next_draw_id
from xsxs.predict import MODEL_LABELS, bundle_for_slice, load_predict_source
from xsxs.stats_mega import format_vn
from xsxs.vl_analysis import p_label as format_p
from xsxs.vl_store import reconcile_predictions, save_prediction

CARD_KEYS_MEGA = ("bayes", "recency", "markov", "gap", "weekday")
CARD_KEYS_MN = ("bayes", "recency", "markov", "gap", "weekday", "station")
GDB6_MODEL = "digit_mode"
GDB6_LABEL = "Chữ số phổ biến nhất từng hàng (Bayes)"


@dataclass
class CardData:
    game: str
    title: str
    target_id: str
    target_date: str | None
    target_time: str | None
    target_note: str
    picks: dict  # model key -> list[str]
    labels: dict  # model key -> nhãn
    honest: dict  # model key -> câu backtest
    default: str = "bayes"
    extra: dict = field(default_factory=dict)
    saved: int = 0


def next_mega_date(last_iso: str) -> str:
    d = date.fromisoformat(last_iso)
    for i in range(1, 30):
        nd = d + timedelta(days=i)
        if is_scheduled_mega_weekday(nd) and not is_mega_no_draw(nd):
            return nd.isoformat()
    return (d + timedelta(days=2)).isoformat()


def _line_mega(bt, k: int) -> str:
    if bt is None or bt.opportunities <= 0:
        return "Chưa đủ dữ liệu để backtest."
    mean = bt.hits / bt.n_trials if bt.n_trials else 0.0
    chance = k * bt.random_rate
    verdict = "không tốt hơn chọn ngẫu nhiên" if bt.p_value >= 0.05 else \
        "nhỉnh hơn ngẫu nhiên trên dữ liệu cũ, nhưng có thể do may (đã thử nhiều mô hình)"
    n = f"{bt.n_trials:,}".replace(",", ".")
    return (f"Backtest {n} kỳ: trung bình trùng {format_vn(mean, 2)}/{k} số mỗi kỳ, ngẫu nhiên "
            f"{format_vn(chance, 2)} ({format_p(bt.p_value)}) — {verdict}.")


def mega_card(conn: sqlite3.Connection, save: bool = True) -> CardData | None:
    last = conn.execute("SELECT draw_id, draw_date FROM mega645 ORDER BY draw_id DESC LIMIT 1").fetchone()
    if not last:
        return None
    source = load_predict_source(conn, "mega")
    bundle = bundle_for_slice(source)
    bt = {r.key: r for r in bundle.backtest}
    target_id = next_draw_id(last["draw_id"])
    tdate = next_mega_date(last["draw_date"])
    picks, labels, honest = {}, {}, {}
    for key in CARD_KEYS_MEGA:
        if key not in bundle.models:
            continue
        m = bundle.models[key]
        picks[key] = [f"{x:02d}" for x in sorted(m.top)]
        labels[key] = MODEL_LABELS[key]
        honest[key] = _line_mega(bt.get(key), 6)
    card = CardData("mega", "Mega 6/45", target_id, tdate, "18:00",
                    f"sau kỳ {last['draw_id']}", picks, labels, honest,
                    extra={"after_id": last["draw_id"], "after_date": last["draw_date"], "n": bundle.n_history})
    if save:
        for key, nums in picks.items():
            card.saved += int(save_prediction(
                conn, game="mega", target_draw=target_id, target_date=tdate, target_time="18:00",
                model=key, model_label=labels[key], predicted=nums, k=6, chance=36 / 45,
                data_last=last["draw_id"]))
        reconcile_predictions(conn)
        conn.commit()
    return card


def _expected_max_binom(s: int, n: int = 6, p: float = 0.1) -> float:
    """E[max của s biến Binomial(n, p) độc lập] — mức ngẫu nhiên cho «đài khớp nhất»."""
    if s <= 0:
        return 0.0
    cdf = []
    acc = 0.0
    for k in range(n + 1):
        acc += math.comb(n, k) * p ** k * (1 - p) ** (n - k)
        cdf.append(min(acc, 1.0))
    return sum(1 - cdf[m - 1] ** s for m in range(1, n + 1))


def mn_card(conn: sqlite3.Connection, gdb6_sample=None, sched=None, save: bool = True) -> CardData | None:
    from xsxs.predict_gdb6 import load_gdb6_sample, make_view
    from xsxs.weekday_map import load_schedule
    from xsxs.xsmn_stations import CODE_TO_NAME

    r = conn.execute("SELECT MAX(draw_date) AS d FROM xsmn_day").fetchone()
    if not r or not r["d"]:
        return None
    last_day = r["d"]
    tdate = (date.fromisoformat(last_day) + timedelta(days=1)).isoformat()
    wd = date.fromisoformat(tdate).weekday()
    sched = sched or load_schedule(conn)
    allowed = tuple(sched.stations_on(wd))
    source = load_predict_source(conn, "mn", gdb_only=True)
    bundle = bundle_for_slice(source, weekday=wd, allowed_stations=allowed or None,
                              filter_label="các đài quay ngày đó")
    bt = {x.key: x for x in bundle.backtest}
    picks, labels, honest = {}, {}, {}
    for key in CARD_KEYS_MN:
        if key not in bundle.models:
            continue
        m = bundle.models[key]
        picks[key] = [f"{x:02d}" for x in sorted(m.top)]
        labels[key] = MODEL_LABELS[key]
        b = bt.get(key)
        if b is None or b.opportunities <= 0:
            honest[key] = "Chưa đủ dữ liệu để backtest."
        else:
            n = f"{b.opportunities:,}".replace(",", ".")
            verdict = "không tốt hơn ngẫu nhiên" if b.p_value >= 0.05 else "nhỉnh hơn trên mẫu cũ — có thể do may"
            honest[key] = (f"Backtest {n} lượt đài-ngày: lô GĐB rơi vào 10 số dự đoán "
                           f"{format_vn(100 * b.hit_rate, 1)}% (ngẫu nhiên 10%, {format_p(b.p_value)}) — {verdict}.")
    sample = gdb6_sample or load_gdb6_sample(conn)
    gdb6 = None
    if sample is not None and sample.n > 0:
        view = make_view(sample, weekday=wd, station=None, allowed_stations=allowed or None)
        bt6 = view.backtest
        if bt6.enough and bt6.positions:
            mean = sum(p.hit_rate for p in bt6.positions)
            n6 = f"{bt6.n_trials:,}".replace(",", ".")
            p_full = bt6.full_p_value
            line6 = (f"Backtest {n6} lượt: trung bình đúng {format_vn(mean, 2)}/6 chữ số đúng hàng mỗi đài, "
                     f"ngẫu nhiên 0,60. Trúng cả 6 số: {bt6.full_hits} lần (ngẫu nhiên ~1/1.000.000).")
        else:
            line6 = "Chưa đủ dữ liệu GĐB 6 chữ số để backtest."
        gdb6 = {"number": view.predicted, "line": line6}
    names = [CODE_TO_NAME.get(c, c) for c in allowed]
    card = CardData("mn", "Miền Nam", tdate, tdate, "16:15",
                    f"{len(allowed)} đài: " + ", ".join(names), picks, labels, honest,
                    extra={"gdb6": gdb6, "stations": allowed, "after_date": last_day})
    if save:
        s = max(1, len(allowed))
        for key, nums in picks.items():
            card.saved += int(save_prediction(
                conn, game="mn_lo2", target_draw=tdate, target_date=tdate, target_time="16:15",
                model=key, model_label=labels[key], predicted=nums, k=s, chance=0.1 * s,
                data_last=last_day, note=", ".join(allowed)))
        if gdb6:
            card.saved += int(save_prediction(
                conn, game="mn_gdb6", target_draw=tdate, target_date=tdate, target_time="16:15",
                model=GDB6_MODEL, model_label=GDB6_LABEL, predicted=[gdb6["number"]], k=6,
                chance=_expected_max_binom(s), data_last=last_day, note=", ".join(allowed)))
        reconcile_predictions(conn)
        conn.commit()
    return card
