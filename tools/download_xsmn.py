#!/usr/bin/env python3
"""Tải lịch sử XSMN (minhngoc + xskt) có checkpoint, retry, chạy song song."""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.fetchers.minhngoc import fetch_day as fetch_mn  # noqa: E402
from xsxs.fetchers.xskt_mn import fetch_day as fetch_xskt  # noqa: E402
from xsxs.vn_time import last_complete_xsmn_date, now_vn  # noqa: E402

CACHE = ROOT / "data" / "xsmn-cache"
START_DEFAULT = date(2008, 1, 1)


def last_complete_draw_date() -> date:
    return last_complete_xsmn_date()


def daterange(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def path_for(source: str, d: date) -> Path:
    return CACHE / source / f"{d.isoformat()}.json"


def load_done(source: str) -> set[str]:
    folder = CACHE / source
    if not folder.exists():
        return set()
    return {p.stem for p in folder.glob("*.json")}


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(path)


def fetch_with_retry(fn, d: date, tries: int = 3) -> dict:
    last = None
    for i in range(tries):
        try:
            rec = fn(d)
            rec["fetched_at"] = now_vn().isoformat()
            if rec.get("status") != "error":
                return rec
            last = rec
        except Exception as e:
            last = {
                "date": d.isoformat(),
                "status": "error",
                "error": f"{type(e).__name__}: {e}",
                "stations": [],
                "fetched_at": now_vn().isoformat(),
            }
        time.sleep(1.5 * (i + 1))
    return last or {"date": d.isoformat(), "status": "error", "error": "unknown", "stations": []}


def run_source(name: str, fn, dates: list[date], workers: int, log) -> dict:
    done = load_done(name)
    todo = [d for d in dates if d.isoformat() not in done]
    log(f"[{name}] đã có {len(done)} ngày, còn tải {len(todo)}")
    stats = {"ok": 0, "no_result": 0, "error": 0}
    # recount existing
    # only new ones in this run
    lock = Lock()
    t0 = time.time()

    def work(d: date):
        rec = fetch_with_retry(fn, d)
        rec.setdefault("source", name)
        write_json(path_for(name, d), rec)
        return rec

    if not todo:
        return {"already": len(done), "ok": 0, "no_result": 0, "error": 0, "seconds": 0}

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, d): d for d in todo}
        n = 0
        for fut in as_completed(futs):
            d = futs[fut]
            n += 1
            try:
                rec = fut.result()
                st = rec.get("status") or "error"
                with lock:
                    stats[st] = stats.get(st, 0) + 1
            except Exception as e:
                with lock:
                    stats["error"] = stats.get("error", 0) + 1
                log(f"[{name}] LỖI {d}: {e}")
            if n % 50 == 0 or n == len(todo):
                elapsed = time.time() - t0
                rate = n / elapsed if elapsed else 0
                remain = (len(todo) - n) / rate if rate else 0
                log(
                    f"[{name}] {n}/{len(todo)} ({100*n/len(todo):.1f}%) "
                    f"ok={stats.get('ok',0)} no={stats.get('no_result',0)} err={stats.get('error',0)} "
                    f"{rate:.2f} ngày/s, còn ~{remain/60:.1f} phút"
                )
    return {**stats, "already": len(done), "seconds": time.time() - t0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="date_from", default=START_DEFAULT.isoformat())
    ap.add_argument("--to", dest="date_to", default=None)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--source", choices=["minhngoc", "xskt", "both"], default="both")
    args = ap.parse_args()
    start = date.fromisoformat(args.date_from)
    end = date.fromisoformat(args.date_to) if args.date_to else last_complete_draw_date()
    dates = list(daterange(start, end))
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "minhngoc").mkdir(exist_ok=True)
    (CACHE / "xskt").mkdir(exist_ok=True)
    log_path = CACHE / "download.log"

    def log(msg: str):
        line = f"{now_vn().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    log(f"Bắt đầu tải {start} → {end} ({len(dates)} ngày), workers={args.workers}, source={args.source}")
    results = {}
    try:
        if args.source in ("minhngoc", "both"):
            results["minhngoc"] = run_source("minhngoc", fetch_mn, dates, args.workers, log)
        if args.source in ("xskt", "both"):
            results["xskt"] = run_source("xskt", fetch_xskt, dates, args.workers, log)
    except KeyboardInterrupt:
        log("Đã dừng (checkpoint giữ lại, chạy lại để tiếp tục).")
        raise
    log(f"XONG {json.dumps(results, ensure_ascii=False)}")
    (CACHE / "progress.json").write_text(json.dumps({"from": start.isoformat(), "to": end.isoformat(), "results": results}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
