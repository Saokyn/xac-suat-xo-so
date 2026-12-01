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
                    "soft": bool(result.get("soft")),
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
    short = format_update_short(reports, total_inserted, all_conflicts)
    details = format_update_details(reports, total_inserted, all_conflicts)
    return {
        "inserted": total_inserted,
        "reports": reports,
        "conflicts": all_conflicts,
        "message": short,
        "short": short,
        "details": details,
        "all_failed": update_all_failed(reports, total_inserted, 0),
        "at": utc_now(),
    }


def _end_punct(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    if text[-1] in ".!?…":
        return text
    return text + "."


def _source_line(r: dict) -> str:
    name = r.get("source") or "nguồn"
    if r.get("ok"):
        extra = f", thêm {r.get('inserted', 0)}"
        line = f"{name}: thành công{extra}"
        note = (r.get("note") or "").strip()
        src = name.lower()
        if note and (src.startswith("xsmn") or "miền nam" in note.lower()) and note not in line:
            # ghi chú miền Nam (vd. không có ngày thiếu) đáng hiện trong chi tiết
            line = f"{line} — {note.rstrip('.')}"
        return _end_punct(line)
    err = (r.get("error") or r.get("note") or "không rõ").strip()
    err = _end_punct(err)
    if r.get("soft"):
        return f"{name}: không lấy được — {err}"
    return f"{name}: lỗi — {err}"


def _mega_source_reports(reports) -> list:
    """Ba nguồn Mega, loại dòng xsmn."""
    out = []
    for r in reports or []:
        src = (r.get("source") or "").lower()
        if src.startswith("xsmn") or src.startswith("miền nam") or src.startswith("mien nam"):
            continue
        out.append(r)
    return out


def format_update_short(reports, inserted, conflicts=None, mn_inserted=0, mn_message=None) -> str:
    """Tóm tắt một dòng: «Không có kỳ mới · đã kiểm tra 3 nguồn» hoặc «Thêm 2 kỳ Mega»."""
    parts: list[str] = []
    if inserted:
        parts.append(f"Thêm {inserted} kỳ Mega")
    if mn_inserted:
        parts.append(f"thêm {mn_inserted} ngày miền Nam")
    if parts:
        text = " · ".join(parts)
        return text[0].upper() + text[1:] if text else text
    n = len(_mega_source_reports(reports))
    if n:
        return f"Không có kỳ mới · đã kiểm tra {n} nguồn"
    if mn_message and "không có ngày thiếu" in (mn_message or "").lower():
        return "Không có kỳ mới · miền Nam đã đủ ngày"
    return "Không có kỳ mới."


def format_update_details(reports, inserted, conflicts=None, mn_message=None) -> str:
    """Chi tiết từng nguồn — dùng cho tooltip / hộp thoại. Không thêm chấm kép."""
    parts = []
    if inserted:
        parts.append(_end_punct(f"Đã thêm {inserted} kỳ mới"))
    else:
        parts.append("Không có kỳ mới.")
    for r in reports or []:
        parts.append(_source_line(r))
    if mn_message and not any(
        (r.get("source") or "").lower().startswith("xsmn") for r in (reports or [])
    ):
        parts.append(_end_punct(mn_message))
    if conflicts:
        parts.append("Cảnh báo đối chiếu: " + " | ".join(conflicts[:5]))
    return "\n".join(parts)


def update_all_failed(reports, inserted: int = 0, mn_inserted: int = 0) -> bool:
    """True chỉ khi mọi nguồn Mega đều thất bại (kể cả soft) và không thêm được gì."""
    mega = _mega_source_reports(reports)
    if inserted or mn_inserted:
        return False
    if not mega:
        return False
    return all(not r.get("ok") for r in mega)


def _format_report(reports, inserted, conflicts) -> str:
    """Bản tóm tắt ngắn (tương thích chỗ còn đọc message). Chi tiết: format_update_details."""
    return format_update_short(reports, inserted, conflicts)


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
    reports = (mega.get("reports") or []) + (mn.get("reports") or [])
    mega_ins = mega.get("inserted") or 0
    mn_ins = mn.get("inserted") or 0
    conflicts = mega.get("conflicts") or []
    short = format_update_short(
        mega.get("reports") or [],
        mega_ins,
        conflicts,
        mn_inserted=mn_ins,
        mn_message=mn.get("message"),
    )
    details = format_update_details(
        reports,
        mega_ins,
        conflicts,
        mn_message=None,  # đã có dòng xsmn trong reports
    )
    all_failed = update_all_failed(reports, mega_ins, mn_ins)
    vl = _update_vl(conn)
    if vl.get("short"):
        short = (short.rstrip(".") + " · " + vl["short"]) if mega_ins or mn_ins else vl["short"][0].upper() + vl["short"][1:]
    if vl.get("details"):
        details = details + "\n" + vl["details"]
    set_meta(conn, "last_update_at", utc_now())
    set_meta(conn, "last_update_report", short)
    conn.commit()
    return {
        "inserted": mega_ins + mn_ins,
        "reports": reports,
        "conflicts": conflicts,
        "message": short,
        "short": short,
        "details": details,
        "all_failed": all_failed,
        "at": utc_now(),
        "mega": mega,
        "xsmn": mn,
        "vl": vl,
    }


def _update_vl(conn: sqlite3.Connection) -> dict:
    """Các trò Vietlott khác + đối chiếu lịch sử dự đoán. Lỗi không làm hỏng cập nhật Mega/MN."""
    try:
        from xsxs.vl_update import update_vietlott_games

        return update_vietlott_games(conn)
    except Exception as e:  # pragma: no cover - phòng hờ
        return {"inserted": 0, "short": "", "details": f"Vietlott khác: lỗi — {e}."}


def _update_to_today_core(conn: sqlite3.Connection, progress=None) -> dict:
    """Bổ sung đúng các kỳ/ngày/đài còn thiếu đến hôm nay (giờ VN).

    progress(done, total, message) — tuỳ chọn, để hiện tiến độ trên giao diện.
    Nếu không thiếu gì: message = "Đã đủ dữ liệu".
    """
    from xsxs.gaps import scan_gaps
    from xsxs.db import replace_xsmn_draw, upsert_xsmn_day
    from xsxs.fetchers.minhngoc import fetch_day as fetch_mn
    from xsxs.fetchers.xskt_mn import fetch_day as fetch_xskt

    def report(done, total, msg):
        if progress:
            progress(done, total, msg)

    scan = scan_gaps(conn)
    mega_missing = scan["mega"]
    mn_missing = scan["xsmn"]
    if scan["complete"]:
        report(1, 1, "Đã đủ dữ liệu")
        return {
            "inserted": 0,
            "mega_inserted": 0,
            "xsmn_inserted": 0,
            "complete": True,
            "message": "Đã đủ dữ liệu",
            "scan": scan,
            "reports": [],
            "conflicts": [],
            "at": utc_now(),
        }

    total_steps = (1 if mega_missing else 0) + len(mn_missing)
    total_steps = max(total_steps, 1)
    done = 0
    reports = []
    all_conflicts = []
    mega_inserted = 0
    mn_days = 0
    mn_draws = 0
    no_draw = 0
    errors = []

    if mega_missing:
        report(done, total_steps, f"Đang tải {len(mega_missing)} kỳ Mega còn thiếu…")
        start = min(mega_missing)
        end = max(mega_missing)
        # Dùng các nguồn hiện có (lọc khi apply — chỉ thêm kỳ chưa có).
        def run(name, fn):
            nonlocal mega_inserted
            try:
                result = fn()
            except Exception as e:
                reports.append({"source": name, "ok": False, "error": str(e), "inserted": 0})
                return
            if not result.get("ok"):
                reports.append({
                    "source": result.get("source") or name,
                    "ok": False,
                    "error": result.get("error"),
                    "note": result.get("note"),
                    "inserted": 0,
                })
                return
            # chỉ giữ kỳ nằm trong khoảng thiếu (cộng vài ngày đệm)
            wanted = {d.isoformat() for d in mega_missing}
            draws = [d for d in result.get("draws") or [] if d.get("draw_date") in wanted]
            applied = apply_draws(conn, draws if draws else result.get("draws") or [])
            mega_inserted += applied["inserted"]
            all_conflicts.extend(applied["conflicts"])
            reports.append({
                "source": result.get("source") or name,
                "ok": True,
                "error": None,
                "note": result.get("note"),
                "inserted": applied["inserted"],
                "skipped": applied["skipped"],
            })

        run("vietlott.vn", fetch_vietlott)
        run("github:vietvudanh/vietlott-data", fetch_github_jsonl)

        def kqd():
            return fetch_ketquadientoan(start.isoformat(), end.isoformat())

        run("ketquadientoan.com", kqd)
        from xsxs.gaps import mega_gaps as _mega_gaps
        still = _mega_gaps(conn)
        done += 1
        report(done, total_steps, f"Mega: đã thêm {mega_inserted} kỳ, còn thiếu {len(still)}.")

    for d, stations in mn_missing:
        iso = d.isoformat()
        report(done, total_steps, f"Miền Nam {d.strftime('%d/%m/%Y')}: đang tải {', '.join(stations)}…")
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
                done += 1
                continue
            else:
                err = mn.get("error") or xs.get("error") or "không lấy được"
                upsert_xsmn_day(conn, iso, "missing", reason=str(err), source=None)
                errors.append(f"{iso}: {err}")
                done += 1
                continue
        want = set(stations)
        added_this = 0
        for st in chosen["stations"]:
            if want and st["code"] not in want:
                # vẫn lưu nếu ngày chưa có đài này (an toàn); nếu chỉ muốn đài thiếu thì lọc
                if st["code"] not in want:
                    # đã có đài khác rồi; bỏ qua để không đụng dữ liệu cũ? replace an toàn
                    pass
            replace_xsmn_draw(
                conn,
                iso,
                st["code"],
                st["name"],
                st["prizes"],
                source=src,
                fetched_at=chosen.get("fetched_at"),
            )
            if st["code"] in want or not want:
                added_this += 1
                mn_draws += 1
        upsert_xsmn_day(conn, iso, "ok", reason=None, source=src, fetched_at=chosen.get("fetched_at"))
        mn_days += 1
        done += 1

    conn.commit()
    from xsxs.gaps import scan_gaps as _scan
    after = _scan(conn)
    if after["complete"]:
        # Nếu lúc đầu có thiếu nhưng đã bổ sung hết, hoặc không còn thiếu
        if mega_inserted or mn_days or no_draw:
            parts = []
            if mega_inserted:
                parts.append(f"đã thêm {mega_inserted} kỳ Mega")
            if mn_days:
                parts.append(f"đã thêm {mn_days} ngày miền Nam ({mn_draws} lượt đài)")
            if no_draw:
                parts.append(f"{no_draw} ngày không có kết quả")
            msg = "Đã đủ dữ liệu" + (" — " + "; ".join(parts) if parts else "")
        else:
            msg = "Đã đủ dữ liệu"
    else:
        msg = after["message"]
        if mega_inserted or mn_days:
            msg = f"Đã thêm Mega {mega_inserted} kỳ, miền Nam {mn_days} ngày. Còn lại: {msg}"
        if errors:
            msg += " Lỗi: " + " | ".join(errors[:3])

    set_meta(conn, "last_update_at", utc_now())
    set_meta(conn, "last_update_report", msg)
    conn.commit()
    report(total_steps, total_steps, msg)
    return {
        "inserted": mega_inserted + mn_days,
        "mega_inserted": mega_inserted,
        "xsmn_inserted": mn_days,
        "xsmn_draws": mn_draws,
        "no_draw": no_draw,
        "complete": after["complete"],
        "message": msg,
        "scan": after,
        "reports": reports,
        "conflicts": all_conflicts,
        "errors": errors,
        "at": utc_now(),
    }


def update_to_today(conn: sqlite3.Connection, progress=None) -> dict:
    """Bổ sung kỳ/ngày còn thiếu (Mega, miền Nam) rồi cập nhật các trò Vietlott khác."""
    res = _update_to_today_core(conn, progress)
    if progress:
        progress(0, 0, "Đang cập nhật Power 6/55, Lotto 5/35, Max 3D, Keno, Bingo18…")
    vl = _update_vl(conn)
    res["vl"] = vl
    short = res.get("short") or res.get("message") or ""
    details = res.get("details") or res.get("message") or short
    if vl.get("short"):
        if short in ("", "Đã đủ dữ liệu"):
            short = vl["short"][0].upper() + vl["short"][1:] + (" · Mega/miền Nam đã đủ" if short else "")
        else:
            short = short.rstrip(".") + " · " + vl["short"]
    if vl.get("details"):
        details = (details + "\n" if details else "") + vl["details"]
    res["short"] = short
    res["details"] = details
    res["inserted"] = (res.get("inserted") or 0) + (vl.get("inserted") or 0)
    return res
