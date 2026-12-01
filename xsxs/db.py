"""SQLite: Mega 6/45 + khung sẵn cho xổ số miền Nam."""
from __future__ import annotations

import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from xsxs.paths import runtime_db_path, seed_db_path, user_data_dir
from xsxs.validate import validate_draw

SCHEMA = """
CREATE TABLE IF NOT EXISTS mega645 (
    draw_id     TEXT PRIMARY KEY,
    draw_date   TEXT NOT NULL,
    n1          INTEGER NOT NULL,
    n2          INTEGER NOT NULL,
    n3          INTEGER NOT NULL,
    n4          INTEGER NOT NULL,
    n5          INTEGER NOT NULL,
    n6          INTEGER NOT NULL,
    jackpot     INTEGER,
    source      TEXT NOT NULL,
    fetched_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_mega645_date ON mega645(draw_date);
CREATE INDEX IF NOT EXISTS idx_mega645_source ON mega645(source);

-- Xổ số miền Nam
CREATE TABLE IF NOT EXISTS xsmn_draw (
    draw_date     TEXT NOT NULL,
    station_code  TEXT NOT NULL,
    station_name  TEXT,
    source        TEXT NOT NULL,
    fetched_at    TEXT NOT NULL,
    PRIMARY KEY (draw_date, station_code)
);
CREATE TABLE IF NOT EXISTS xsmn_prize (
    draw_date     TEXT NOT NULL,
    station_code  TEXT NOT NULL,
    prize         TEXT NOT NULL,
    position      INTEGER NOT NULL,
    value         TEXT NOT NULL,
    PRIMARY KEY (draw_date, station_code, prize, position),
    FOREIGN KEY (draw_date, station_code)
        REFERENCES xsmn_draw(draw_date, station_code)
);

CREATE TABLE IF NOT EXISTS xsmn_day (
    draw_date   TEXT PRIMARY KEY,
    status      TEXT NOT NULL,
    reason      TEXT,
    source      TEXT,
    fetched_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_xsmn_prize_date ON xsmn_prize(draw_date);
CREATE INDEX IF NOT EXISTS idx_xsmn_prize_station ON xsmn_prize(station_code);
CREATE INDEX IF NOT EXISTS idx_xsmn_prize_prize ON xsmn_prize(prize);

CREATE TABLE IF NOT EXISTS meta (
    key    TEXT PRIMARY KEY,
    value  TEXT
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path) if path else ensure_user_db()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    from xsxs.vl_store import init_vl_schema

    init_vl_schema(conn)
    conn.commit()


def ensure_user_db() -> Path:
    dest = runtime_db_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        seed = seed_db_path()
        if seed.exists():
            shutil.copy2(seed, dest)
        else:
            # Tạo DB trống (sẽ cần cập nhật hoặc nhập tay)
            conn = sqlite3.connect(str(dest))
            init_schema(conn)
            set_meta(conn, "created_at", utc_now())
            set_meta(conn, "note", "DB trống — không tìm thấy file seed.")
            conn.commit()
            conn.close()
    return dest


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def insert_draw(conn: sqlite3.Connection, *, draw_id, draw_date, numbers, source,
                jackpot=None, fetched_at=None, replace=False) -> str:
    """Thêm một kỳ. Trả về 'inserted' | 'exists' | 'replaced'."""
    v = validate_draw(draw_id, draw_date, numbers)
    n = v["numbers"]
    fetched_at = fetched_at or utc_now()
    exists = conn.execute("SELECT 1 FROM mega645 WHERE draw_id=?", (v["draw_id"],)).fetchone()
    if exists and not replace:
        return "exists"
    conn.execute(
        """INSERT INTO mega645(draw_id, draw_date, n1, n2, n3, n4, n5, n6, jackpot, source, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(draw_id) DO UPDATE SET
             draw_date=excluded.draw_date,
             n1=excluded.n1, n2=excluded.n2, n3=excluded.n3,
             n4=excluded.n4, n5=excluded.n5, n6=excluded.n6,
             jackpot=COALESCE(excluded.jackpot, mega645.jackpot),
             source=excluded.source,
             fetched_at=excluded.fetched_at
        """ if replace else
        """INSERT INTO mega645(draw_id, draw_date, n1, n2, n3, n4, n5, n6, jackpot, source, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (v["draw_id"], v["draw_date"], n[0], n[1], n[2], n[3], n[4], n[5], jackpot, source, fetched_at),
    )
    return "replaced" if exists else "inserted"


def all_draws(conn: sqlite3.Connection, newest_first: bool = True) -> list[sqlite3.Row]:
    order = "DESC" if newest_first else "ASC"
    return conn.execute(f"SELECT * FROM mega645 ORDER BY draw_id {order}").fetchall()


def draw_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM mega645").fetchone()["n"]


def first_last(conn: sqlite3.Connection) -> tuple[sqlite3.Row | None, sqlite3.Row | None]:
    first = conn.execute("SELECT * FROM mega645 ORDER BY draw_id ASC LIMIT 1").fetchone()
    last = conn.execute("SELECT * FROM mega645 ORDER BY draw_id DESC LIMIT 1").fetchone()
    return first, last


def frequencies(conn: sqlite3.Connection, last_n: int | None = None) -> tuple[list[int], int]:
    """Trả về (counts[1..45] dưới dạng list 45 phần tử, số kỳ dùng)."""
    if last_n:
        rows = conn.execute(
            "SELECT n1,n2,n3,n4,n5,n6 FROM mega645 ORDER BY draw_id DESC LIMIT ?",
            (last_n,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT n1,n2,n3,n4,n5,n6 FROM mega645").fetchall()
    counts = [0] * 46
    for r in rows:
        for k in ("n1", "n2", "n3", "n4", "n5", "n6"):
            counts[int(r[k])] += 1
    return counts[1:], len(rows)


def audit_mega(conn: sqlite3.Connection) -> dict:
    """Kiểm tra lỗ hổng số kỳ, 6 số hợp lệ, ngày tăng dần."""
    rows = conn.execute(
        "SELECT draw_id, draw_date, n1,n2,n3,n4,n5,n6 FROM mega645 ORDER BY draw_id ASC"
    ).fetchall()
    issues: list[str] = []
    ids = [int(r["draw_id"]) for r in rows]
    if ids:
        missing = [i for i in range(ids[0], ids[-1] + 1) if i not in set(ids)]
        if missing:
            issues.append(
                "Thiếu kỳ: " + ", ".join(f"{i:05d}" for i in missing[:20])
                + ("…" if len(missing) > 20 else "")
            )
    prev_date = None
    for r in rows:
        nums = [r["n1"], r["n2"], r["n3"], r["n4"], r["n5"], r["n6"]]
        if len(set(nums)) != 6 or any(n < 1 or n > 45 for n in nums):
            issues.append(f"Kỳ {r['draw_id']} có bộ số không hợp lệ: {nums}")
        if prev_date and r["draw_date"] <= prev_date:
            issues.append(f"Kỳ {r['draw_id']} ngày {r['draw_date']} không tăng so với {prev_date}")
        prev_date = r["draw_date"]
    first, last = (rows[0], rows[-1]) if rows else (None, None)
    return {
        "count": len(rows),
        "first_id": first["draw_id"] if first else None,
        "first_date": first["draw_date"] if first else None,
        "last_id": last["draw_id"] if last else None,
        "last_date": last["draw_date"] if last else None,
        "issues": issues,
        "ok": not issues,
    }


# ----- Xổ số miền Nam -----

def upsert_xsmn_day(conn: sqlite3.Connection, draw_date: str, status: str, reason=None, source=None, fetched_at=None) -> None:
    conn.execute(
        """INSERT INTO xsmn_day(draw_date, status, reason, source, fetched_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(draw_date) DO UPDATE SET
             status=excluded.status,
             reason=excluded.reason,
             source=excluded.source,
             fetched_at=excluded.fetched_at""",
        (draw_date, status, reason, source, fetched_at or utc_now()),
    )


def replace_xsmn_draw(conn: sqlite3.Connection, draw_date: str, station_code: str, station_name: str,
                      prizes: dict, source: str, fetched_at=None) -> None:
    """Ghi đè một lượt đài (dùng khi nhập tay hoặc nạp seed)."""
    fetched_at = fetched_at or utc_now()
    conn.execute("DELETE FROM xsmn_prize WHERE draw_date=? AND station_code=?", (draw_date, station_code))
    conn.execute("DELETE FROM xsmn_draw WHERE draw_date=? AND station_code=?", (draw_date, station_code))
    conn.execute(
        "INSERT INTO xsmn_draw(draw_date, station_code, station_name, source, fetched_at) VALUES (?,?,?,?,?)",
        (draw_date, station_code, station_name, source, fetched_at),
    )
    from xsxs.xsmn_parse import PRIZE_ORDER
    for prize in PRIZE_ORDER:
        for pos, val in enumerate(prizes.get(prize) or []):
            conn.execute(
                "INSERT INTO xsmn_prize(draw_date, station_code, prize, position, value) VALUES (?,?,?,?,?)",
                (draw_date, station_code, prize, pos, str(val)),
            )


def xsmn_summary(conn: sqlite3.Connection) -> dict:
    ok = conn.execute("SELECT COUNT(*) AS n, MIN(draw_date) AS a, MAX(draw_date) AS b FROM xsmn_day WHERE status='ok'").fetchone()
    nd = conn.execute("SELECT COUNT(*) AS n FROM xsmn_day WHERE status='no_draw'").fetchone()["n"]
    miss = conn.execute("SELECT COUNT(*) AS n FROM xsmn_day WHERE status='missing'").fetchone()["n"]
    draws = conn.execute("SELECT COUNT(*) AS n FROM xsmn_draw").fetchone()["n"]
    stations = conn.execute("SELECT COUNT(DISTINCT station_code) AS n FROM xsmn_draw").fetchone()["n"]
    return {
        "ok_days": ok["n"] or 0,
        "first": ok["a"],
        "last": ok["b"],
        "no_draw_days": nd,
        "missing_days": miss,
        "station_draws": draws,
        "stations": stations,
    }


def xsmn_stations(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT station_code, MIN(station_name) AS station_name, COUNT(*) AS n "
        "FROM xsmn_draw GROUP BY station_code ORDER BY station_name"
    ).fetchall()


def xsmn_day_status(conn: sqlite3.Connection, draw_date: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM xsmn_day WHERE draw_date=?", (draw_date,)).fetchone()


def xsmn_results_for_date(conn: sqlite3.Connection, draw_date: str) -> list[dict]:
    """Không nạp cả lịch sử — chỉ một ngày. Trả về list đài kèm giải."""
    draws = conn.execute(
        "SELECT * FROM xsmn_draw WHERE draw_date=? ORDER BY station_name",
        (draw_date,),
    ).fetchall()
    prizes = conn.execute(
        "SELECT * FROM xsmn_prize WHERE draw_date=? ORDER BY station_code, prize, position",
        (draw_date,),
    ).fetchall()
    by: dict[str, dict] = {}
    for d in draws:
        by[d["station_code"]] = {
            "code": d["station_code"],
            "name": d["station_name"],
            "source": d["source"],
            "prizes": {},
        }
    from xsxs.xsmn_parse import PRIZE_ORDER
    for p in prizes:
        rec = by.setdefault(p["station_code"], {"code": p["station_code"], "name": p["station_code"], "source": "", "prizes": {}})
        rec["prizes"].setdefault(p["prize"], []).append(p["value"])
    return list(by.values())


def xsmn_loto_freq(conn: sqlite3.Connection, *, date_from: str | None, date_to: str | None,
                   station_code: str | None, gdb_only: bool) -> tuple[list[int], int]:
    """Đếm 2 số cuối 00–99. Trả về (counts[100], tổng lượt số dùng để tính kỳ vọng)."""
    sql = (
        "SELECT substr(value, -2) AS loto, COUNT(*) AS n FROM xsmn_prize "
        "WHERE length(value) >= 2"
    )
    args: list = []
    if date_from:
        sql += " AND draw_date >= ?"
        args.append(date_from)
    if date_to:
        sql += " AND draw_date <= ?"
        args.append(date_to)
    if station_code:
        sql += " AND station_code = ?"
        args.append(station_code)
    if gdb_only:
        sql += " AND prize = 'GDB'"
    sql += " GROUP BY substr(value, -2)"
    counts = [0] * 100
    used = 0
    for r in conn.execute(sql, args):
        s = r["loto"] or ""
        if len(s) == 2 and s.isdigit():
            counts[int(s)] += int(r["n"])
            used += int(r["n"])
    return counts, used
