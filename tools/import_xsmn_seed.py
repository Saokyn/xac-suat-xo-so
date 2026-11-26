#!/usr/bin/env python3
"""Nạp cache minhngoc/xskt vào seed DB, đối chiếu chéo, ghi ngày không quay."""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.db import (  # noqa: E402
    audit_mega,
    connect,
    init_schema,
    replace_xsmn_draw,
    set_meta,
    utc_now,
    upsert_xsmn_day,
    xsmn_summary,
)
from xsxs.xsmn_calendar import COVID_2020, COVID_2021, classify_no_draw  # noqa: E402
from xsxs.xsmn_parse import validate_station_prizes  # noqa: E402

CACHE = ROOT / "data" / "xsmn-cache"
SEED = ROOT / "data" / "xsxs-seed.db"


def load_dir(source: str) -> dict[str, dict]:
    folder = CACHE / source
    out = {}
    if not folder.exists():
        return out
    for p in folder.glob("*.json"):
        try:
            rec = json.loads(p.read_text())
        except Exception:
            continue
        out[p.stem] = rec
    return out


# xskt đôi khi mã hóa TP.HCM thành HOCHIM (tên "Hồ Chí Minh")
CODE_ALIAS = {"HOCHIM": "HCMC", "HOCHIMINH": "HCMC"}


def canon_code(code: str) -> str:
    return CODE_ALIAS.get(code, code)


def prizes_key(stations: list[dict]) -> dict:
    return {
        canon_code(s["code"]): {k: list(v) for k, v in (s.get("prizes") or {}).items()}
        for s in stations
    }


def main():
    mn = load_dir("minhngoc")
    xs = load_dir("xskt")
    days = sorted(set(mn) | set(xs))
    print(f"cache minhngoc={len(mn)} xskt={len(xs)} union={len(days)}")
    if not days:
        raise SystemExit("Chưa có cache.")

    if not SEED.exists():
        raise SystemExit(f"Thiếu seed Mega: {SEED}")

    conn = connect(SEED)
    # xóa dữ liệu MN cũ (giữ Mega)
    conn.execute("DELETE FROM xsmn_prize")
    conn.execute("DELETE FROM xsmn_draw")
    conn.execute("DELETE FROM xsmn_day")

    cross_ok = 0
    cross_diff = []
    prize_warns = []
    used_source = Counter()
    gdb_len = Counter()
    only_mn = []
    only_xs = []

    for iso in days:
        d = date.fromisoformat(iso)
        a, b = mn.get(iso), xs.get(iso)
        a_ok = a and a.get("status") == "ok" and a.get("stations")
        b_ok = b and b.get("status") == "ok" and b.get("stations")

        if a_ok and b_ok:
            pa, pb = prizes_key(a["stations"]), prizes_key(b["stations"])
            if pa == pb:
                cross_ok += 1
            else:
                # chi tiết khác biệt
                codes = sorted(set(pa) | set(pb))
                details = []
                for c in codes:
                    if pa.get(c) != pb.get(c):
                        details.append(c)
                cross_diff.append((iso, details, sorted(pa), sorted(pb)))
            chosen, src = a, "minhngoc.net.vn"
        elif a_ok:
            chosen, src = a, "minhngoc.net.vn"
            only_mn.append((iso, (b or {}).get("status") if b else "thieu_file"))
        elif b_ok:
            chosen, src = b, "xskt.com.vn"
            only_xs.append((iso, (a or {}).get("status") if a else "thieu_file"))
        else:
            # không có kết quả
            a_no = a and a.get("status") == "no_result"
            b_no = b and b.get("status") == "no_result"
            if a_no or b_no:
                reason = classify_no_draw(d)
                srcs = []
                if a_no:
                    srcs.append("minhngoc")
                if b_no:
                    srcs.append("xskt")
                upsert_xsmn_day(conn, iso, "no_draw", reason=reason, source="+".join(srcs) or None)
            else:
                errs = []
                if a and a.get("error"):
                    errs.append("minhngoc:" + str(a.get("error")))
                if b and b.get("error"):
                    errs.append("xskt:" + str(b.get("error")))
                upsert_xsmn_day(conn, iso, "missing", reason="; ".join(errs) or "chua_tai", source=None)
            continue

        used_source[src] += 1
        for st in chosen["stations"]:
            code = canon_code(st["code"])
            name = "TP.HCM" if code == "HCMC" else st["name"]
            warns = validate_station_prizes(st["prizes"])
            if warns:
                prize_warns.append((iso, code, warns))
            for v in st["prizes"].get("GDB") or []:
                gdb_len[len(v)] += 1
            replace_xsmn_draw(
                conn,
                iso,
                code,
                name,
                st["prizes"],
                source=src,
                fetched_at=chosen.get("fetched_at") or utc_now(),
            )
        upsert_xsmn_day(conn, iso, "ok", reason=None, source=src, fetched_at=chosen.get("fetched_at") or utc_now())

    summ = xsmn_summary(conn)
    mega = audit_mega(conn)
    note = {
        "xsmn_ok_days": summ["ok_days"],
        "xsmn_first": summ["first"],
        "xsmn_last": summ["last"],
        "xsmn_station_draws": summ["station_draws"],
        "xsmn_stations": summ["stations"],
        "xsmn_no_draw": summ["no_draw_days"],
        "xsmn_missing": summ["missing_days"],
        "cross_ok": cross_ok,
        "cross_diff": len(cross_diff),
        "prize_warnings": len(prize_warns),
        "gdb_digit_lengths": dict(gdb_len),
        "used_source": dict(used_source),
        "only_minhngoc": len(only_mn),
        "only_xskt": len(only_xs),
        "covid_2020": f"{COVID_2020[0]} → {COVID_2020[1]}",
        "covid_2021": f"{COVID_2021[0]} → {COVID_2021[1]}",
        "mega_count": mega["count"],
    }
    set_meta(conn, "xsmn_import_at", utc_now())
    set_meta(conn, "xsmn_import_note", json.dumps(note, ensure_ascii=False))
    conn.commit()

    # báo cáo
    report = ROOT / "data" / "xsmn-import-report.txt"
    lines = [
        f"Nạp XSMN vào {SEED}",
        f"Ngày có kết quả: {summ['ok_days']} ({summ['first']} → {summ['last']})",
        f"Lượt đài: {summ['station_draws']}  ·  số đài: {summ['stations']}",
        f"Ngày không quay: {summ['no_draw_days']}  ·  ngày thiếu/lỗi: {summ['missing_days']}",
        f"Đối chiếu minhngoc↔xskt (cùng có kết quả, khớp cả đài và số): {cross_ok}",
        f"Khác biệt: {len(cross_diff)}",
        f"Cảnh báo cấu trúc giải: {len(prize_warns)}",
        f"Độ dài G.ĐB: {dict(gdb_len)}",
        f"Nguồn khi nạp: {dict(used_source)}",
        f"Mega vẫn: {mega['count']} kỳ, ok={mega['ok']}",
        "",
    ]
    if cross_diff:
        lines.append("Chi tiết khác biệt (tối đa 30):")
        for iso, codes, ca, cb in cross_diff[:30]:
            lines.append(f"  {iso} đài khác: {codes}  mn={ca} xskt={cb}")
        lines.append("")
    if prize_warns:
        lines.append("Cảnh báo giải (tối đa 30):")
        for iso, code, w in prize_warns[:30]:
            lines.append(f"  {iso} {code}: {'; '.join(w)}")
        lines.append("")
    if only_mn:
        lines.append(f"Chỉ minhngoc có kết quả, bù cho xskt thiếu/không có ({len(only_mn)}): " + ", ".join(f"{d}({st})" for d,st in only_mn[:80]))
        if len(only_mn) > 80:
            lines.append(f"  … và {len(only_mn)-80} ngày nữa")
        lines.append("")
    if only_xs:
        lines.append(f"Chỉ xskt có kết quả, bù cho minhngoc thiếu/không có ({len(only_xs)}): " + ", ".join(f"{d}({st})" for d,st in only_xs[:80]))
        if len(only_xs) > 80:
            lines.append(f"  … và {len(only_xs)-80} ngày nữa")
        lines.append("")
    # list no_draw by reason
    rows = conn.execute("SELECT reason, COUNT(*) AS n FROM xsmn_day WHERE status='no_draw' GROUP BY reason").fetchall()
    lines.append("Ngày không quay theo lý do:")
    for r in rows:
        lines.append(f"  {r['reason']}: {r['n']}")
    # list non-covid no_draw dates
    extra = conn.execute(
        "SELECT draw_date, reason FROM xsmn_day WHERE status='no_draw' AND IFNULL(reason,'') NOT IN ('covid_2020','covid_2021') ORDER BY draw_date"
    ).fetchall()
    lines.append(f"Ngày không quay ngoài hai đợt COVID ({len(extra)}): " + ", ".join(r["draw_date"] for r in extra))
    miss = conn.execute("SELECT draw_date, reason FROM xsmn_day WHERE status='missing' ORDER BY draw_date").fetchall()
    lines.append(f"Ngày thiếu/lỗi ({len(miss)}): " + ", ".join(f"{r['draw_date']}({r['reason']})" for r in miss))
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print("wrote", report)
    conn.close()


if __name__ == "__main__":
    main()
