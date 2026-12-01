# -*- coding: utf-8 -*-
"""SQLite cho các trò Vietlott khác + lịch sử dự đoán (mọi trò, kể cả Mega và miền Nam).

Bảng vl_draw: một dòng mỗi kỳ, số lưu dạng JSON (mỗi trò có cấu trúc khác).
Bảng prediction_log: mỗi dự đoán (trò, kỳ đích, mô hình) — chỉ giữ BẢN ĐẦU TIÊN.

Vì sao giữ bản đầu tiên, không cập nhật: bản đầu được tạo khi mô hình biết ít nhất
về kỳ đích. Nếu cho ghi đè, một lần tính lại sau khi đã có thêm dữ liệu (hoặc sau giờ
quay) có thể «sửa» dự đoán cho khớp hơn và làm tỉ lệ trùng đẹp giả tạo. Bản ghi bất
biến thì đối chiếu với kết quả thật mới trung thực.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from xsxs.games import DEFAULT_FAST_CAP_DAYS, FAST_CAP_CHOICES, GAMES

VL_SCHEMA = """
CREATE TABLE IF NOT EXISTS vl_draw (
    game        TEXT NOT NULL,
    draw_id     TEXT NOT NULL,
    draw_date   TEXT NOT NULL,
    slot        INTEGER,
    nums        TEXT NOT NULL,
    bonus       INTEGER,
    extra       TEXT,
    source      TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (game, draw_id)
);
CREATE INDEX IF NOT EXISTS idx_vl_draw_date ON vl_draw(game, draw_date);

CREATE TABLE IF NOT EXISTS prediction_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    game          TEXT NOT NULL,
    target_draw   TEXT NOT NULL,
    target_date   TEXT,
    target_time   TEXT,
    model         TEXT NOT NULL,
    model_label   TEXT,
    predicted     TEXT NOT NULL,
    pred_bonus    TEXT,
    k             INTEGER NOT NULL,
    chance        REAL NOT NULL,
    created_at    TEXT NOT NULL,
    data_last     TEXT,
    note          TEXT,
    actual        TEXT,
    actual_bonus  TEXT,
    matched       TEXT,
    matches       INTEGER,
    bonus_hit     INTEGER,
    resolved_at   TEXT,
    UNIQUE (game, target_draw, model)
);
CREATE INDEX IF NOT EXISTS idx_pred_game ON prediction_log(game, target_draw);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def init_vl_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(VL_SCHEMA)


# ---------------------------------------------------------------- kỳ quay

def normalize_id(raw) -> str:
    s = "".join(ch for ch in str(raw) if ch.isdigit())
    if not s:
        raise ValueError(f"Số kỳ không hợp lệ: {raw!r}")
    return s.zfill(5)


def insert_vl_draw(conn, game: str, draw: dict, source: str, fetched_at: str | None = None) -> str:
    """draw = {draw_id, draw_date, nums, bonus?, slot?, extra?}. Không ghi đè kỳ đã có."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO vl_draw(game, draw_id, draw_date, slot, nums, bonus, extra, source, fetched_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (
            game,
            draw["draw_id"],
            draw["draw_date"],
            draw.get("slot"),
            json.dumps(draw["nums"], separators=(",", ":")),
            draw.get("bonus"),
            json.dumps(draw["extra"], ensure_ascii=False, separators=(",", ":")) if draw.get("extra") else None,
            source,
            fetched_at or utc_now(),
        ),
    )
    return "inserted" if cur.rowcount else "exists"


def insert_many(conn, game: str, draws: list[dict], source: str) -> int:
    now = utc_now()
    added = 0
    for d in draws:
        if insert_vl_draw(conn, game, d, d.get("source") or source, now) == "inserted":
            added += 1
    return added


def load_draws(conn, game: str) -> list[dict]:
    rows = conn.execute(
        "SELECT draw_id, draw_date, slot, nums, bonus, extra, source FROM vl_draw "
        "WHERE game=? ORDER BY CAST(draw_id AS INTEGER)",
        (game,),
    ).fetchall()
    out = []
    for r in rows:
        out.append(
            {
                "draw_id": r["draw_id"],
                "draw_date": r["draw_date"],
                "slot": r["slot"],
                "nums": json.loads(r["nums"]),
                "bonus": r["bonus"],
                "extra": json.loads(r["extra"]) if r["extra"] else None,
                "source": r["source"],
            }
        )
    return out


def draw_summary(conn, game: str) -> dict:
    r = conn.execute(
        "SELECT COUNT(*) AS n, MIN(draw_date) AS d0, MAX(draw_date) AS d1, "
        "MIN(CAST(draw_id AS INTEGER)) AS i0, MAX(CAST(draw_id AS INTEGER)) AS i1 FROM vl_draw WHERE game=?",
        (game,),
    ).fetchone()
    return {"n": r["n"] or 0, "first_date": r["d0"], "last_date": r["d1"], "first_id": r["i0"], "last_id": r["i1"]}


def last_draw(conn, game: str) -> dict | None:
    r = conn.execute(
        "SELECT draw_id, draw_date, slot FROM vl_draw WHERE game=? ORDER BY CAST(draw_id AS INTEGER) DESC LIMIT 1",
        (game,),
    ).fetchone()
    return dict(r) if r else None


def get_draw(conn, game: str, draw_id: str) -> dict | None:
    r = conn.execute(
        "SELECT draw_id, draw_date, nums, bonus FROM vl_draw WHERE game=? AND draw_id=?",
        (game, draw_id),
    ).fetchone()
    if not r:
        return None
    return {"draw_id": r["draw_id"], "draw_date": r["draw_date"], "nums": json.loads(r["nums"]), "bonus": r["bonus"]}


# ---------------------------------------------------------------- giới hạn Keno / Bingo18

def get_fast_cap_days(conn) -> int:
    r = conn.execute("SELECT value FROM meta WHERE key='vl_fast_cap_days'").fetchone()
    try:
        v = int(r["value"]) if r else DEFAULT_FAST_CAP_DAYS
    except (TypeError, ValueError):
        v = DEFAULT_FAST_CAP_DAYS
    return v if v in FAST_CAP_CHOICES else DEFAULT_FAST_CAP_DAYS


def set_fast_cap_days(conn, days: int) -> None:
    if days not in FAST_CAP_CHOICES:
        raise ValueError(f"Giới hạn phải là một trong {FAST_CAP_CHOICES}")
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('vl_fast_cap_days', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(days),),
    )


def prune_fast(conn, game: str, cap_days: int) -> int:
    """Xoá kỳ cũ hơn (ngày mới nhất − cap_days). Mốc tính theo dữ liệu, không theo đồng hồ,
    để máy để lâu không mở vẫn giữ được dữ liệu cũ."""
    r = conn.execute("SELECT MAX(draw_date) AS d FROM vl_draw WHERE game=?", (game,)).fetchone()
    if not r or not r["d"]:
        return 0
    cutoff = (date.fromisoformat(r["d"]) - timedelta(days=cap_days - 1)).isoformat()
    cur = conn.execute("DELETE FROM vl_draw WHERE game=? AND draw_date < ?", (game, cutoff))
    return cur.rowcount or 0


def fast_cutoff(latest: str | None, cap_days: int) -> str:
    base = date.fromisoformat(latest) if latest else date.today()
    return (base - timedelta(days=cap_days - 1)).isoformat()


# ---------------------------------------------------------------- lịch sử dự đoán

def save_prediction(
    conn,
    *,
    game: str,
    target_draw: str,
    target_date: str | None,
    target_time: str | None,
    model: str,
    model_label: str,
    predicted: list[str],
    k: int,
    chance: float,
    pred_bonus: str | None = None,
    data_last: str | None = None,
    note: str | None = None,
    created_at: str | None = None,
) -> bool:
    """Lưu một dự đoán. Đã có (cùng trò + kỳ + mô hình) → giữ bản đầu, trả về False."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO prediction_log(game, target_draw, target_date, target_time, model, model_label, "
        "predicted, pred_bonus, k, chance, created_at, data_last, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            game,
            str(target_draw),
            target_date,
            target_time,
            model,
            model_label,
            json.dumps(list(predicted), ensure_ascii=False),
            pred_bonus,
            int(k),
            float(chance),
            created_at or utc_now(),
            data_last,
            note,
        ),
    )
    return bool(cur.rowcount)


def _actual_for(conn, game: str, row) -> tuple[list[str], str | None, dict | None] | None:
    """Kết quả thật cho kỳ đích, hoặc None nếu chưa có."""
    tgt = row["target_draw"]
    if game == "mega":
        r = conn.execute("SELECT n1,n2,n3,n4,n5,n6 FROM mega645 WHERE draw_id=?", (tgt,)).fetchone()
        if not r:
            return None
        return [f"{int(r[i]):02d}" for i in range(6)], None, None
    if game in ("mn_lo2", "mn_gdb6"):
        day = row["target_date"] or tgt
        st = conn.execute("SELECT status FROM xsmn_day WHERE draw_date=?", (day,)).fetchone()
        rows = conn.execute(
            "SELECT station_code, value FROM xsmn_prize WHERE prize='GDB' AND draw_date=? ORDER BY station_code",
            (day,),
        ).fetchall()
        if not rows:
            if st is not None and st["status"] not in (None, "ok", "partial"):
                return [], None, {"no_draw": st["status"]}
            return None
        vals = []
        per = {}
        for r in rows:
            digits = "".join(ch for ch in str(r["value"]) if ch.isdigit())
            if not digits:
                continue
            per[r["station_code"]] = digits
            vals.append(digits[-2:] if game == "mn_lo2" else digits)
        return vals, None, {"stations": per}
    if game in GAMES:
        d = get_draw(conn, game, tgt)
        if not d:
            return None
        spec = GAMES[game]
        nums = d["nums"]
        if spec.kind == "3d":
            flat = [str(x).zfill(3) for grp in nums for x in grp]
            return flat, None, None
        vals = [spec.label(int(x)) for x in nums]
        bonus = spec.label(int(d["bonus"])) if d.get("bonus") is not None and spec.bonus_n else None
        return vals, bonus, None
    return None


def _match(game: str, predicted: list[str], actual: list[str]) -> tuple[list[str], int]:
    if game == "mn_gdb6":
        # số chữ số trùng đúng hàng, lấy đài trùng nhiều nhất
        pred = predicted[0] if predicted else ""
        best, best_val = 0, None
        for a in actual:
            if len(a) != len(pred):
                continue
            m = sum(1 for x, y in zip(pred, a) if x == y)
            if m > best or best_val is None:
                best, best_val = m, a
        return ([best_val] if best_val and best > 0 else []), best
    if game == "mn_lo2":
        ps = set(predicted)
        hit = [a for a in actual if a in ps]
        return sorted(set(hit)), len(hit)  # số đài có lô GĐB nằm trong dàn dự đoán
    ac = set(actual)
    hit = [p for p in predicted if p in ac]
    return hit, len(hit)


def reconcile_predictions(conn) -> int:
    """Điền «Kết quả thực tế» và «Trùng» cho các dự đoán đã có kết quả. Trả về số dòng đã điền."""
    rows = conn.execute(
        "SELECT id, game, target_draw, target_date, predicted, pred_bonus FROM prediction_log WHERE actual IS NULL"
    ).fetchall()
    done = 0
    now = utc_now()
    for row in rows:
        got = _actual_for(conn, row["game"], row)
        if got is None:
            continue
        actual, actual_bonus, extra = got
        predicted = json.loads(row["predicted"])
        matched, n = _match(row["game"], predicted, actual)
        bonus_hit = None
        if row["pred_bonus"] is not None and actual_bonus is not None:
            bonus_hit = 1 if row["pred_bonus"] == actual_bonus else 0
        conn.execute(
            "UPDATE prediction_log SET actual=?, actual_bonus=?, matched=?, matches=?, bonus_hit=?, resolved_at=?, "
            "note=COALESCE(note, ?) WHERE id=?",
            (
                json.dumps(actual),
                actual_bonus,
                json.dumps(matched),
                n,
                bonus_hit,
                now,
                ("Không quay: " + extra["no_draw"]) if extra and extra.get("no_draw") else None,
                row["id"],
            ),
        )
        done += 1
    return done


def list_predictions(conn, game: str | None = None, model: str | None = None, limit: int = 400,
                     status: str | None = None) -> list[dict]:
    """status: None = tất cả, 'done' = đã có kết quả, 'pending' = đang chờ. Mới nhất (kỳ đích) trước."""
    q = "SELECT * FROM prediction_log"
    cond, args = [], []
    if status == "done":
        cond.append("actual IS NOT NULL")
    elif status == "pending":
        cond.append("actual IS NULL")
    if game:
        cond.append("game=?")
        args.append(game)
    if model:
        cond.append("model=?")
        args.append(model)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += (" ORDER BY COALESCE(target_date, '') DESC, LENGTH(target_draw) DESC, target_draw DESC, "
          "game, model LIMIT ?")
    args.append(limit)
    out = []
    for r in conn.execute(q, args).fetchall():
        d = dict(r)
        d["predicted"] = json.loads(d["predicted"]) if d["predicted"] else []
        d["actual"] = json.loads(d["actual"]) if d["actual"] else None
        d["matched"] = json.loads(d["matched"]) if d["matched"] else []
        out.append(d)
    return out


def history_summary(conn, game: str | None = None, model: str | None = None) -> list[dict]:
    """Theo (trò, mô hình): số kỳ đã đối chiếu, trung bình trùng, mức ngẫu nhiên, p một phía."""
    from xsxs.predict import binomial_sf

    q = (
        "SELECT game, model, MAX(model_label) AS label, COUNT(*) AS n, SUM(matches) AS hits, "
        "AVG(matches) AS avg_m, AVG(chance) AS avg_c, MAX(k) AS k, SUM(chance) AS sum_c, "
        "SUM(CASE WHEN bonus_hit IS NOT NULL THEN 1 ELSE 0 END) AS nb, SUM(COALESCE(bonus_hit,0)) AS bh "
        "FROM prediction_log WHERE actual IS NOT NULL AND matches IS NOT NULL"
    )
    args = []
    if game:
        q += " AND game=?"
        args.append(game)
    if model:
        q += " AND model=?"
        args.append(model)
    q += " GROUP BY game, model ORDER BY game, model"
    out = []
    for r in conn.execute(q, args).fetchall():
        d = dict(r)
        n, k = d["n"] or 0, d["k"] or 1
        hits = int(d["hits"] or 0)
        p = None
        if d["game"] not in ("mn_gdb6",) and n > 0:
            # mỗi số dự đoán là một «lượt», xác suất trúng = chance / k
            opp = n * k
            p0 = min(max((d["sum_c"] or 0) / opp, 1e-9), 1.0)
            p = binomial_sf(hits, opp, p0)
        d["p_value"] = p
        out.append(d)
    return out


def pending_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM prediction_log WHERE actual IS NULL").fetchone()["n"]
