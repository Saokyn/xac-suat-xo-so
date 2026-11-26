# -*- coding: utf-8 -*-
"""Walk-forward: gieo/rút xác định theo ngày (và đài) so với chọn ngẫu nhiên."""
from __future__ import annotations

import sqlite3

from xsxs.oracle.cast import perform_cast, perform_tarot, tarot_unique_picks, unique_picks
from xsxs.predict import BacktestRow, binomial_sf


def backtest_deterministic_mega(conn: sqlite3.Connection) -> dict[str, BacktestRow]:
    rows = conn.execute(
        "SELECT draw_id, draw_date, n1,n2,n3,n4,n5,n6 FROM mega645 ORDER BY draw_id"
    ).fetchall()
    return _run(rows, game="mega", k=6, n_symbols=45, pick_actual=lambda r: [r["n1"], r["n2"], r["n3"], r["n4"], r["n5"], r["n6"]],
                date_of=lambda r: r["draw_date"], station_of=lambda r: "")


def backtest_deterministic_mn(conn: sqlite3.Connection, gdb_only: bool = True) -> dict[str, BacktestRow]:
    if gdb_only:
        q = "SELECT draw_date, station_code, value FROM xsmn_prize WHERE prize='GDB' ORDER BY draw_date, station_code, position"
    else:
        q = "SELECT draw_date, station_code, value FROM xsmn_prize ORDER BY draw_date, station_code, prize, position"
    rows = conn.execute(q).fetchall()
    # gộp theo ngày+đài, lấy lô 2 số
    from collections import OrderedDict
    grouped = OrderedDict()
    for r in rows:
        key = (r["draw_date"], r["station_code"])
        digits = "".join(ch for ch in str(r["value"] or "") if ch.isdigit())
        if len(digits) < 2:
            continue
        grouped.setdefault(key, []).append(int(digits[-2:]))
    items = list(grouped.items())

    class R(dict):
        pass

    packed = []
    for (d, s), vals in items:
        packed.append({"draw_date": d, "station_code": s, "vals": vals})
    k = 10
    return _run(
        packed, game="mn", k=k, n_symbols=100,
        pick_actual=lambda r: r["vals"],
        date_of=lambda r: r["draw_date"],
        station_of=lambda r: r["station_code"],
        hit_each=True,
    )


def _run(rows, game, k, n_symbols, pick_actual, date_of, station_of, hit_each=False):
    tallies = {
        "iching": [0, 0, 0],
        "tarot": [0, 0, 0],
    }
    for r in rows:
        actual = pick_actual(r)
        if not actual:
            continue
        iso = date_of(r)
        st = station_of(r)
        g = "mega" if game == "mega" else "mn"
        cast = perform_cast("daily", g, iso, st)
        picks_i = unique_picks(cast.derived, k)
        tarot = perform_tarot("daily", g, iso, st, n_cards=3)
        picks_t = tarot_unique_picks(tarot, k)
        for key, pred in (("iching", picks_i), ("tarot", picks_t)):
            if hit_each:
                h = sum(1 for x in actual if x in set(pred))
                opp = len(actual)
            else:
                h = len(set(pred) & set(actual))
                opp = k
            tallies[key][0] += h
            tallies[key][1] += opp
            tallies[key][2] += 1
    p0 = k / n_symbols
    out = {}
    labels = {"iching": "Kinh Dịch (theo ngày/đài)", "tarot": "Tarot (theo ngày/đài)"}
    for key, (hits, opp, trials) in tallies.items():
        rate = hits / opp if opp else 0.0
        pv = binomial_sf(hits, opp, p0) if opp else 1.0
        out[key] = BacktestRow(key, labels[key], trials, hits, opp, rate, p0, pv)
    return out
