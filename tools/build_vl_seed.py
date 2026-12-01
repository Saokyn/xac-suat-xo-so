# -*- coding: utf-8 -*-
"""Tạo xsxs/seed_extra/vl_seed.json.gz — lịch sử 6/55, 5/35, Max 3D, Max 3D Pro gói kèm app.

Nguồn: GitHub vietvudanh/vietlott-data. Keno/Bingo18 không gói (đổi từng phút).
Chạy:  python tools/build_vl_seed.py [thư_mục_jsonl_đã_tải]
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.fetchers.httputil import http_get  # noqa: E402
from xsxs.fetchers.vl_sources import MIRROR_BASE, MIRROR_SOURCE, parse_jsonl_text  # noqa: E402
from xsxs.games import GAMES  # noqa: E402

SMALL = ("power655", "lotto535", "max3d", "max3dpro")


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    local = Path(argv[0]) if argv else None
    out = {"source": MIRROR_SOURCE, "games": {}}
    for g in SMALL:
        spec = GAMES[g]
        if local and (local / spec.jsonl).exists():
            text = (local / spec.jsonl).read_text(encoding="utf-8")
        else:
            text = http_get(MIRROR_BASE + spec.jsonl, timeout=60)[1].decode("utf-8")
        draws, bad = parse_jsonl_text(spec, text)
        rows = []
        for d in sorted(draws, key=lambda r: int(r["draw_id"])):
            row = [d["draw_id"], d["draw_date"], d["nums"]]
            if d.get("bonus") is not None:
                row.append(d["bonus"])
            rows.append(row)
        out["games"][g] = rows
        print(f"{g}: {len(rows)} kỳ ({rows[0][1]} → {rows[-1][1]}), bỏ {bad}")
    dest = ROOT / "xsxs" / "seed_extra" / "vl_seed.json.gz"
    raw = json.dumps(out, separators=(",", ":")).encode("utf-8")
    dest.write_bytes(gzip.compress(raw, 9, mtime=0))
    print(f"wrote {dest} {dest.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
