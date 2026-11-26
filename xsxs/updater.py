"""Cập nhật kỳ mới: vietlott.vn → GitHub JSONL → ketquadientoan. Chỉ thêm kỳ chưa có."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from xsxs.db import insert_draw, set_meta, utc_now
from xsxs.xsmn_calendar import classify_no_draw
from xsxs.fetchers.github_jsonl import fetch_github_jsonl
from xsxs.fetchers.ketquadientoan import fetch_ketquadientoan
from xsxs.fetchers.vietlott import fetch_vietlott


def _existing_ids_dates(conn: sqlite3.Connection) -> tuple[set[str], set[str], str | None]:
    rows = conn.execute("SELECT draw_id, draw_date FROM mega645").fetchall()
    ids = {r["draw_id"] for r in rows}
    dates = {r["draw_date"] for r in rows}
    last = conn.execute("SELECT draw_date FROM mega645 ORDER BY draw_id DESC LIMIT 1").fetchone()
    return ids, dates, (last["draw_date"] if last else None)


def _assign_ids_by_date(conn: sqlite3.Connection, draws: list[dict]) -> list[dict]:
    """Nếu nguồn không có số kỳ, gán theo ngày: khớp ngày đã có, hoặc last_id+1 nếu ngày mới hơn."""
    rows = conn.execute("SELECT draw_id, draw_date FROM mega645 ORDER BY draw_id").fetchall()
    date_to_id = {r["draw_date"]: r["draw_id"] for r in rows}
    last_id = int(rows[-1]["draw_id"]) if rows else 0
    last_date = rows[-1]["draw_date"] if rows else "0000-01-01"
    out = []
    # process chronologically
    pending = sorted(draws, key=lambda d: d["draw_date"])
    next_id = last_id
    for d in pending:
        if d.get("draw_id"):
            out.append(d)
            continue
        if d["draw_date"] in date_to_id:
            d = dict(d)
            d["draw_id"] = date_to_id[d["draw_date"]]
            out.append(d)
            continue
        if d["draw_date"] > last_date:
            next_id += 1
            d = dict(d)
            d["draw_id"] = f"{next_id:05d}"
            last_date = d["draw_date"]
            date_to_id[d["draw_date"]] = d["draw_id"]
            out.append(d)
        # ngày cũ hơn last mà chưa có id: bỏ, không đoán số kỳ
    return out


def apply_draws(conn: sqlite3.Connection, draws: list[dict], replace: bool = False) -> dict:
    ids, dates, _ = _existing_ids_dates(conn)
    draws = _assign_ids_by_date(conn, draws)
    inserted = 0
    skipped = 0
    conflicts = []
    for d in draws:
        if not d.get("draw_id"):
            skipped += 1
            continue
        if d["draw_id"] in ids and not replace:
            # nếu cùng ngày cùng số thì skip; nếu khác thì ghi nhận
            row = conn.execute(
                "SELECT draw_date, n1,n2,n3,n4,n5,n6 FROM mega645 WHERE draw_id=?",
                (d["draw_id"],),
            ).fetchone()
            existing = [row["n1"], row["n2"], row["n3"], row["n4"], row["n5"], row["n6"]]
            if row["draw_date"] == d["draw_date"] and existing == list(d["numbers"]):
                skipped += 1
            else:
                conflicts.append(
                    f"Kỳ {d['draw_id']}: DB {row['draw_date']} {existing} ≠ nguồn {d['draw_date']} {d['numbers']}"
                )
            continue
        if d["draw_date"] in dates and d["draw_id"] not in ids:
            conflicts.append(f"Ngày {d['draw_date']} đã có kỳ khác, bỏ kỳ {d['draw_id']}.")
            skipped += 1
            continue
        insert_draw(
            conn,
            draw_id=d["draw_id"],
            draw_date=d["draw_date"],
            numbers=d["numbers"],
            source=d.get("source") or "unknown",
            jackpot=d.get("jackpot"),
            replace=replace,
        )
        inserted += 1
        ids.add(d["draw_id"])
        dates.add(d["draw_date"])
    return {"inserted": inserted, "skipped": skipped, "conflicts": conflicts}


def update_mega(conn: sqlite3.Connection) -> dict:
    """Thử lần lượt 3 nguồn. Dừng bổ sung khi đã thêm được kỳ mới, nhưng vẫn ghi nhận nguồn nào lỗi/thành công."""
    reports = []
    total_inserted = 0
    all_conflicts = []
    first_success = None

    def run(name, fn):
        nonlocal total_inserted, first_success
        try:
            result = fn()
        except Exception as e:
            reports.append({"source": name, "ok": False, "error": str(e), "note": None, "inserted": 0})
            return
        if not result.get("ok"):
            reports.append(
                {
                    "source": result.get("source") or name,
                    "ok": False,
                    "error": result.get("error"),
                    "note": result.get("note"),
                    "inserted": 0,
                }
            )
            return
        applied = apply_draws(conn, result["draws"])
        total_inserted += applied["inserted"]
        all_conflicts.extend(applied["conflicts"])
        reports.append(
            {
                "source": result.get("source") or name,
                "ok": True,
                "error": None,
                "note": result.get("note"),
                "inserted": applied["inserted"],
                "skipped": applied["skipped"],
            }
        )
        if first_success is None and result["ok"]:
            first_success = result.get("source") or name

    run("vietlott.vn", fetch_vietlott)
    run("github:vietvudanh/vietlott-data", fetch_github_jsonl)

    last = conn.execute("SELECT draw_date FROM mega645 ORDER BY draw_id DESC LIMIT 1").fetchone()
    start = last["draw_date"] if last else "2016-07-20"
    # lùi vài ngày để vừa đối chiếu vừa lấy kỳ mới
    start_dt = date.fromisoformat(start) - timedelta(days=14)

    def kqd():
        return fetch_ketquadientoan(start_dt.isoformat(), date.today().isoformat())

    run("ketquadientoan.com", kqd)

    conn.execute("BEGIN") if False else None
    set_meta(conn, "last_update_at", utc_now())
    set_meta(conn, "last_update_report", _format_report(reports, total_inserted, all_conflicts))
    conn.commit()
    return {
        "inserted": total_inserted,
        "reports": reports,
        "conflicts": all_conflicts,
        "message": _format_report(reports, total_inserted, all_conflicts),
        "at": utc_now(),
    }


def _format_report(reports, inserted, conflicts) -> str:
    parts = []
    if inserted:
        parts.append(f"Đã thêm {inserted} kỳ mới.")
    else:
        parts.append("Không có kỳ mới.")
    for r in reports:
        if r["ok"]:
            extra = f", thêm {r.get('inserted', 0)}"
            parts.append(f"{r['source']}: thành công{extra}.")
        else:
            parts.append(f"{r['source']}: lỗi — {r.get('error') or 'không rõ'}.")
    if conflicts:
        parts.append("Cảnh báo đối chiếu: " + " | ".join(conflicts[:5]))
    return " ".join(parts)


def update_xsmn(conn: sqlite3.Connection) -> dict:
    """Tải các ngày còn thiếu từ ngày mới nhất (hoặc lỗ hổng) đến hôm nay (sau 16:45 giờ VN)."""
    from datetime import date, timedelta

    from xsxs.db import replace_xsmn_draw, upsert_xsmn_day
    from xsxs.fetchers.minhngoc import fetch_day as fetch_mn
    from xsxs.fetchers.xskt_mn import fetch_day as fetch_xskt
    from xsxs.vn_time import last_complete_xsmn_date

    end = last_complete_xsmn_date()
    row = conn.execute("SELECT MAX(draw_date) AS d FROM xsmn_day").fetchone()
    if row and row["d"]:
        start = date.fromisoformat(row["d"]) + timedelta(days=1)
    else:
        # chưa có dữ liệu MN — không tải 18 năm trong lần mở app; chỉ vài ngày gần
        start = end - timedelta(days=14)
    holes = [
        date.fromisoformat(r["draw_date"])
        for r in conn.execute("SELECT draw_date FROM xsmn_day WHERE status='missing' ORDER BY draw_date").fetchall()
    ]
    days = list(holes)
    d = start
    while d <= end:
        if d not in days:
            days.append(d)
        d += timedelta(days=1)
    days = sorted(set(days))

    added_days = 0
    added_draws = 0
    no_draw = 0
    errors = []
    reports = []
    if not days:
        msg = f"Miền Nam: không có ngày thiếu đến {end.isoformat()}."
        reports.append({"source": "xsmn", "ok": True, "error": None, "note": msg, "inserted": 0})
        return {"inserted": 0, "reports": reports, "message": msg}

    for d in days:
        iso = d.isoformat()
        mn = fetch_mn(d)
        chosen = None
        src = None
        if mn.get("status") == "ok" and mn.get("stations"):
            chosen, src = mn, "minhngoc.net.vn"
        else:
            xs = fetch_xskt(d)
            if xs.get("status") == "ok" and xs.get("stations"):
                chosen, src = xs, "xskt.com.vn"
            elif mn.get("status") == "no_result" or xs.get("status") == "no_result":
                reason = classify_no_draw(d)
                upsert_xsmn_day(conn, iso, "no_draw", reason=reason, source="minhngoc+xskt")
                no_draw += 1
                continue
            else:
                err = mn.get("error") or xs.get("error") or "không lấy được"
                upsert_xsmn_day(conn, iso, "missing", reason=str(err), source=None)
                errors.append(f"{iso}: {err}")
                continue
        for st in chosen["stations"]:
            replace_xsmn_draw(
                conn,
                iso,
                st["code"],
                st["name"],
                st["prizes"],
                source=src,
                fetched_at=chosen.get("fetched_at"),
            )
            added_draws += 1
        upsert_xsmn_day(conn, iso, "ok", reason=None, source=src, fetched_at=chosen.get("fetched_at"))
        added_days += 1
    conn.commit()
    parts = [f"Miền Nam đến {end.isoformat()}: thêm {added_days} ngày ({added_draws} lượt đài)."]
    if no_draw:
        parts.append(f"{no_draw} ngày không có kết quả.")
    if errors:
        parts.append("Lỗi: " + " | ".join(errors[:3]))
        ok = False
    else:
        ok = True
    msg = " ".join(parts)
    reports.append({"source": "xsmn (minhngoc→xskt)", "ok": ok, "error": ("; ".join(errors) if errors else None), "note": msg, "inserted": added_days})
    return {"inserted": added_days, "reports": reports, "message": msg}


def update_all(conn: sqlite3.Connection) -> dict:
    mega = update_mega(conn)
    mn = update_xsmn(conn)
    message = (mega.get("message") or "") + "  " + (mn.get("message") or "")
    set_meta(conn, "last_update_at", utc_now())
    set_meta(conn, "last_update_report", message)
    conn.commit()
    return {
        "inserted": (mega.get("inserted") or 0) + (mn.get("inserted") or 0),
        "reports": (mega.get("reports") or []) + (mn.get("reports") or []),
        "conflicts": mega.get("conflicts") or [],
        "message": message.strip(),
        "at": utc_now(),
        "mega": mega,
        "xsmn": mn,
    }
