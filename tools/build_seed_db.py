#!/usr/bin/env python3
"""Dựng data/xsxs-seed.db từ nguồn đã tải và kiểm chứng. Không bịa số."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.db import audit_mega, init_schema, insert_draw, set_meta, utc_now  # noqa: E402

KQD = ROOT / "data" / "kqd_2016_2017.json"
GH = ROOT / "data" / "power645.jsonl"
OUT = ROOT / "data" / "xsxs-seed.db"

CROSSCHECK_NOTE = """
Nguồn:
- 00001 (20/07/2016) → 00197 (22/10/2017): ketquadientoan.com
  (danh sách ?datef=20-07-2016&datet=31-12-2017). Số kỳ được gán theo thứ tự
  ngày tăng dần, khớp trang chi tiết: 20/07/2016 = #00001, 25/10/2017 = #00198.
- 00198 (25/10/2017) → hết file: GitHub vietvudanh/vietlott-data power645.jsonl.
- 27/01/2017 (Thứ 6, Tết Đinh Dậu) không có kỳ — lịch Wed/Fri/Sun khuyết đúng 1 ngày,
  số kỳ vẫn liên tục, không phải lỗ hổng ID.

Đối chiếu chéo (khớp cả ngày và 6 số):
- 30 kỳ 00198–00227: ketquadientoan ↔ GitHub jsonl (0 sai lệch, số kỳ cũng khớp).
- 00001: ketquadientoan ↔ xsmm.vn ↔ kqxsviet.vn = 02 17 33 37 38 45, ngày 20/07/2016.
- 00069: ketquadientoan ↔ kqxsviet.vn = 05 12 20 29 34 36, ngày 25/12/2016.
- 00095: ketquadientoan ↔ kqxsviet.vn = 07 11 16 19 38 39, ngày 26/02/2017.
- 00197: ketquadientoan (trang ngày 25/10/2017 liệt kê kỳ trước) ↔ kqxsviet.vn
  = 08 14 16 17 31 42, ngày 22/10/2017.
- 00198: ketquadientoan ↔ GitHub ↔ kqxsviet.vn ↔ xsmm.vn = 12 17 23 25 34 38.

Jackpot (tùy chọn) lấy từ ketquadientoan cho 00001–00227; chưa đối chiếu chéo
(kqxsviet đưa số jackpot khác ở kỳ 00069). 00198 trở đi trên GitHub không có jackpot.
""".strip()


def load_kqd_early():
    data = json.loads(KQD.read_text())
    out = []
    for r in data:
        if int(r["id"]) <= 197:
            out.append(r)
    return out


def load_github():
    rows = []
    for line in GH.read_text().splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def main():
    if OUT.exists():
        OUT.unlink()
    conn = sqlite3.connect(str(OUT))
    conn.row_factory = sqlite3.Row
    init_schema(conn)

    early = load_kqd_early()
    gh = load_github()
    # jackpot for overlap from kqd
    kqd_all = {r["id"]: r for r in json.loads(KQD.read_text())}

    n_early = 0
    for r in early:
        insert_draw(
            conn,
            draw_id=r["id"],
            draw_date=r["date"],
            numbers=r["result"],
            source="ketquadientoan.com",
            jackpot=r.get("jackpot"),
            fetched_at=utc_now(),
        )
        n_early += 1

    n_gh = 0
    for r in gh:
        jp = None
        if r["id"] in kqd_all and kqd_all[r["id"]]["result"] == r["result"]:
            jp = kqd_all[r["id"]].get("jackpot")
        insert_draw(
            conn,
            draw_id=r["id"],
            draw_date=r["date"],
            numbers=r["result"],
            source="github:vietvudanh/vietlott-data",
            jackpot=jp,
            fetched_at=utc_now(),
        )
        n_gh += 1

    audit = audit_mega(conn)
    set_meta(conn, "seed_built_at", utc_now())
    set_meta(conn, "seed_note", CROSSCHECK_NOTE)
    set_meta(conn, "seed_early_count", str(n_early))
    set_meta(conn, "seed_github_count", str(n_gh))
    set_meta(conn, "user_data_dir_hint", "%LOCALAPPDATA%\\XSXS\\xsxs.db (Windows) hoặc ~/.local/share/XSXS/xsxs.db")
    conn.commit()

    print("early", n_early, "github", n_gh, "total", audit["count"])
    print("first", audit["first_id"], audit["first_date"], "last", audit["last_id"], audit["last_date"])
    print("audit_ok", audit["ok"], "issues", audit["issues"])
    if not audit["ok"] or audit["count"] != n_early + n_gh:
        raise SystemExit("Seed DB không đạt kiểm tra.")
    if audit["first_id"] != "00001" or audit["first_date"] != "2016-07-20":
        raise SystemExit("Kỳ đầu không đúng 00001 / 2016-07-20.")
    print("wrote", OUT, "bytes", OUT.stat().st_size)
    conn.close()


if __name__ == "__main__":
    main()
