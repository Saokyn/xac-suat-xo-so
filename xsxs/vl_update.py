# -*- coding: utf-8 -*-
"""Cập nhật dữ liệu các trò Vietlott khác (6/55, 5/35, Max 3D, 3D Pro, Keno, Bingo18)."""
from __future__ import annotations

import gzip
import json
import pkgutil
import sqlite3
from datetime import date

from xsxs.fetchers import vl_sources as src
from xsxs.games import GAME_ORDER, GAMES
from xsxs.vl_store import (
    draw_summary,
    fast_cutoff,
    get_fast_cap_days,
    insert_many,
    last_draw,
    prune_fast,
    reconcile_predictions,
)

SEED_RESOURCE = "seed_extra/vl_seed.json.gz"


def fix_slots(conn: sqlite3.Connection, game: str) -> None:
    """Lotto 5/35: slot = thứ tự kỳ trong ngày (0 = 13:00, 1 = 21:00)."""
    spec = GAMES[game]
    if len(spec.draw_times) < 2:
        return
    rows = conn.execute(
        "SELECT draw_id, draw_date FROM vl_draw WHERE game=? ORDER BY draw_date, CAST(draw_id AS INTEGER)",
        (game,),
    ).fetchall()
    cur_day, idx = None, 0
    for r in rows:
        if r["draw_date"] != cur_day:
            cur_day, idx = r["draw_date"], 0
        conn.execute("UPDATE vl_draw SET slot=? WHERE game=? AND draw_id=?", (min(idx, len(spec.draw_times) - 1), game, r["draw_id"]))
        idx += 1


def _known_keys(conn, game: str) -> dict[tuple[str, int], str]:
    rows = conn.execute("SELECT draw_id, draw_date, COALESCE(slot,0) AS s FROM vl_draw WHERE game=?", (game,)).fetchall()
    return {(r["draw_date"], int(r["s"])): r["draw_id"] for r in rows}


def update_game(conn: sqlite3.Connection, game: str) -> dict:
    """Trả về {game, name, inserted, reports[], pruned, note}."""
    spec = GAMES[game]
    reports = []
    inserted = 0
    cap = get_fast_cap_days(conn) if spec.fast else None
    since = None
    if spec.fast:
        since = fast_cutoff(date.today().isoformat(), cap)

    if game in src.AJAXPRO:
        r = src.fetch_ajaxpro(spec)
        n = insert_many(conn, game, r["draws"], src.VIETLOTT_SOURCE) if r.get("ok") else 0
        inserted += n
        reports.append({**_strip(r), "inserted": n})

    r = src.fetch_mirror(spec, since=since, cap_days=cap)
    n = insert_many(conn, game, r["draws"], src.MIRROR_SOURCE) if r.get("ok") else 0
    inserted += n
    reports.append({**_strip(r), "inserted": n})
    fix_slots(conn, game)

    if game in src.KQD_URLS:
        r = src.fetch_kqd(spec)
        n = 0
        if r.get("ok"):
            last = last_draw(conn, game)
            if last:
                known = _known_keys(conn, game)
                key = (last["draw_date"], int(last["slot"] or 0))
                rows = src.assign_ids(known, last["draw_id"], key, r["draws"])
                n = insert_many(conn, game, rows, src.KQD_SOURCE)
                fix_slots(conn, game)
        inserted += n
        reports.append({**_strip(r), "inserted": n})

    pruned = prune_fast(conn, game, cap) if spec.fast else 0
    conn.commit()
    return {"game": game, "name": spec.name, "inserted": inserted, "reports": reports, "pruned": pruned}


def _strip(r: dict) -> dict:
    return {k: v for k, v in r.items() if k != "draws"}


def update_vietlott_games(conn: sqlite3.Connection, games=GAME_ORDER) -> dict:
    results = []
    for g in games:
        try:
            results.append(update_game(conn, g))
        except Exception as e:  # một trò lỗi không chặn trò khác
            results.append({"game": g, "name": GAMES[g].name, "inserted": 0, "reports": [
                {"source": "cập nhật", "ok": False, "error": str(e)}], "pruned": 0})
    resolved = reconcile_predictions(conn)
    conn.commit()
    total = sum(r["inserted"] for r in results)
    return {"inserted": total, "results": results, "resolved": resolved,
            "short": short_line(results), "details": details_text(results, resolved)}


def short_line(results) -> str:
    total = sum(r["inserted"] for r in results)
    if total:
        return f"thêm {total} kỳ Vietlott khác"
    return ""


def details_text(results, resolved: int = 0) -> str:
    lines = []
    for r in results:
        oks = [x for x in r["reports"] if x.get("ok")]
        bad = [x for x in r["reports"] if not x.get("ok")]
        head = f"{r['name']}: +{r['inserted']} kỳ"
        if oks:
            head += " (" + ", ".join(x["source"] for x in oks) + ")"
        if r.get("pruned"):
            head += f", xoá {r['pruned']} kỳ cũ ngoài giới hạn ngày"
        if bad:
            head += "; " + "; ".join(f"{x['source']} không lấy được — {(x.get('error') or '').rstrip('.')}" for x in bad)
        if not oks:
            head += ". Có thể nhập tay ở tab Dữ liệu."
        lines.append(head.rstrip(".") + ".")
    if resolved:
        lines.append(f"Đã đối chiếu {resolved} dự đoán với kết quả thực tế.")
    return "\n".join(lines)


# ---------------------------------------------------------------- dữ liệu kèm ứng dụng

def import_bundled_seed(conn: sqlite3.Connection) -> int:
    """Lần đầu: nạp lịch sử 6/55, 5/35, Max 3D, 3D Pro gói kèm ứng dụng (chạy offline được).

    Keno/Bingo18 không gói kèm (đổi từng phút) — lấy khi bấm Cập nhật.
    """
    try:
        raw = pkgutil.get_data("xsxs", SEED_RESOURCE)
    except (FileNotFoundError, OSError):
        raw = None
    if not raw:
        return 0
    data = json.loads(gzip.decompress(raw).decode("utf-8"))
    added = 0
    for game, rows in data.get("games", {}).items():
        if game not in GAMES:
            continue
        if draw_summary(conn, game)["n"] >= len(rows):
            continue
        draws = []
        for row in rows:
            draws.append({"draw_id": row[0], "draw_date": row[1], "nums": row[2], "bonus": row[3] if len(row) > 3 else None})
        added += insert_many(conn, game, draws, data.get("source", src.MIRROR_SOURCE))
        fix_slots(conn, game)
    conn.commit()
    return added
