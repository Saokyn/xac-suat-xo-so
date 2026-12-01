# -*- coding: utf-8 -*-
"""Chụp giao diện v1.6 (mẫu, không phát hành): trò Vietlott mới, thẻ «Dự đoán kỳ tới», lịch sử dự đoán.

Dùng một CSDL tạm riêng cho ảnh (không đụng data/xsxs-seed.db, không đụng CSDL người dùng):
seed + lịch sử gói kèm + Keno/Bingo18 60 ngày từ file JSONL đã tải.

Ví dụ «đã trùng» trong Lịch sử dự đoán được tạo bằng tái hiện trung thực: tạm cất 3 kỳ cuối
của mỗi trò, lưu dự đoán cho kỳ kế tiếp, rồi mới nạp kết quả thật và đối chiếu. Mô hình không
thấy kết quả trước khi dự đoán; các dòng này ghi chú «tái hiện cho ảnh mẫu».
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "/usr/share/fonts")

OUT = ROOT / "screenshots-v1.6-mau"
SEED = ROOT / "data" / "xsxs-seed.db"
DB = Path("/tmp/xsxs-v16-mau.db")
JSONL_DIR = Path(os.environ.get("XSXS_JSONL_DIR", "/tmp/vl-data"))
REPLAY = 3
NOTE = "tái hiện cho ảnh mẫu: dự đoán tạo trước khi nạp kết quả kỳ này"


def build_db() -> None:
    from xsxs.db import connect
    from xsxs.fetchers.vl_sources import parse_jsonl_text
    from xsxs.games import GAMES
    from xsxs.vl_store import fast_cutoff, get_fast_cap_days, insert_many, prune_fast
    from xsxs.vl_update import fix_slots, import_bundled_seed

    for p in (DB, DB.with_suffix(".db-wal"), DB.with_suffix(".db-shm")):
        if p.exists():
            p.unlink()
    shutil.copy2(SEED, DB)
    conn = connect(DB)
    import_bundled_seed(conn)
    cap = get_fast_cap_days(conn)
    for g in ("keno", "bingo18"):
        spec = GAMES[g]
        text = (JSONL_DIR / spec.jsonl).read_text(encoding="utf-8")
        draws, _ = parse_jsonl_text(spec, text, since=fast_cutoff("2026-12-01", cap))
        insert_many(conn, g, draws, "github:vietvudanh/vietlott-data")
        prune_fast(conn, g, cap)
    for g in GAMES:
        fix_slots(conn, g)
    conn.commit()
    replay(conn)
    conn.close()


def _mark(conn, game, target):
    conn.execute("UPDATE prediction_log SET note=? WHERE game=? AND target_draw=?", (NOTE, game, target))


def replay(conn) -> None:
    from xsxs.games import GAME_ORDER
    from xsxs.next_card import mega_card, mn_card
    from xsxs.vl_analysis import analyze, save_next_predictions
    from xsxs.vl_store import reconcile_predictions

    # trò Vietlott mới
    for g in GAME_ORDER:
        rows = conn.execute(
            "SELECT * FROM vl_draw WHERE game=? ORDER BY CAST(draw_id AS INTEGER) DESC LIMIT ?", (g, REPLAY)
        ).fetchall()
        rows = [dict(r) for r in reversed(rows)]
        conn.execute(
            f"DELETE FROM vl_draw WHERE game=? AND draw_id IN ({','.join('?' * len(rows))})",
            [g] + [r["draw_id"] for r in rows],
        )
        for r in rows:
            a = analyze(conn, g)
            save_next_predictions(conn, a)
            _mark(conn, g, a.target.draw_id)
            cols = ",".join(r.keys())
            conn.execute(f"INSERT INTO vl_draw({cols}) VALUES ({','.join('?' * len(r))})", list(r.values()))
            reconcile_predictions(conn)
        conn.commit()
    # Mega 6/45
    rows = [dict(r) for r in conn.execute("SELECT * FROM mega645 ORDER BY draw_id DESC LIMIT ?", (REPLAY,)).fetchall()]
    rows.reverse()
    for r in rows:
        conn.execute("DELETE FROM mega645 WHERE draw_id=?", (r["draw_id"],))
    for r in rows:
        from xsxs.predict import clear_cache

        clear_cache()
        c = mega_card(conn)
        _mark(conn, "mega", c.target_id)
        cols = ",".join(r.keys())
        conn.execute(f"INSERT INTO mega645({cols}) VALUES ({','.join('?' * len(r))})", list(r.values()))
        reconcile_predictions(conn)
    conn.commit()
    # Miền Nam: 2 ngày cuối
    days = [r["draw_date"] for r in conn.execute("SELECT draw_date FROM xsmn_day ORDER BY draw_date DESC LIMIT 2")]
    days.reverse()
    store = {}
    for d in days:
        store[d] = (
            [dict(x) for x in conn.execute("SELECT * FROM xsmn_day WHERE draw_date=?", (d,))],
            [dict(x) for x in conn.execute("SELECT * FROM xsmn_draw WHERE draw_date=?", (d,))],
            [dict(x) for x in conn.execute("SELECT * FROM xsmn_prize WHERE draw_date=?", (d,))],
        )
        conn.execute("DELETE FROM xsmn_prize WHERE draw_date=?", (d,))
        conn.execute("DELETE FROM xsmn_draw WHERE draw_date=?", (d,))
        conn.execute("DELETE FROM xsmn_day WHERE draw_date=?", (d,))
    for d in days:
        c = mn_card(conn)
        for g in ("mn_lo2", "mn_gdb6"):
            _mark(conn, g, c.target_id)
        for table, rows_ in zip(("xsmn_day", "xsmn_draw", "xsmn_prize"), store[d]):
            for r in rows_:
                cols = ",".join(r.keys())
                conn.execute(f"INSERT INTO {table}({cols}) VALUES ({','.join('?' * len(r))})", list(r.values()))
        reconcile_predictions(conn)
    conn.commit()


def grab(app, path: Path, widget):
    app.processEvents()
    pix = widget.grab()
    path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(path), "PNG")
    print(f"wrote {path.name} {pix.width()}x{pix.height()}")


def _scroll(widget, frac: float, app):
    from PySide6.QtWidgets import QScrollArea

    sc = widget if isinstance(widget, QScrollArea) else widget.findChild(QScrollArea)
    if sc:
        bar = sc.verticalScrollBar()
        bar.setValue(int(bar.maximum() * frac))
        app.processEvents()


def shoot(app, win, w: int, h: int):
    from xsxs.games import GAME_ORDER

    win.resize(w, h)
    win._toast.hide()
    p = f"{w}"
    names = {"power655": "power655", "lotto535": "lotto535", "max3d": "max3d", "max3dpro": "max3dpro",
             "keno": "keno", "bingo18": "bingo18"}
    for i, g in enumerate(GAME_ORDER):
        win.game.setCurrentIndex(2 + i)
        page = win.vl_page(g)
        app.processEvents()
        page.ensure_computed()
        page.wait_worker()
        app.processEvents()
        page.setCurrentIndex(2)
        _scroll(page.currentWidget(), 0, app)
        win._toast.hide()
        grab(app, OUT / f"{p}-{i + 1:02d}-{names[g]}-du-doan-ky-toi.png", win)
        page.setCurrentIndex(1)
        app.processEvents()
        _scroll(page.currentWidget(), 0, app)
        grab(app, OUT / f"{p}-{i + 1:02d}-{names[g]}-thong-ke.png", win)
        if g in ("keno", "max3d", "lotto535", "bingo18"):
            _scroll(page.currentWidget(), 0.55, app)
            grab(app, OUT / f"{p}-{i + 1:02d}-{names[g]}-thong-ke-bieu-do.png", win)
        if g in ("max3d", "keno"):
            page.setCurrentIndex(0)
            app.processEvents()
            grab(app, OUT / f"{p}-{i + 1:02d}-{names[g]}-kiem-dinh.png", win)
        if g in ("lotto535", "keno"):
            page.setCurrentIndex(3)
            app.processEvents()
            grab(app, OUT / f"{p}-{i + 1:02d}-{names[g]}-backtest.png", win)
        if g == "power655":
            page.setCurrentIndex(4)
            page.history.status_box.setCurrentIndex(1)  # đã có kết quả
            app.processEvents()
            grab(app, OUT / f"{p}-{i + 1:02d}-{names[g]}-lich-su-du-doan.png", win)
        if g == "keno":
            page.setCurrentIndex(5)
            app.processEvents()
            grab(app, OUT / f"{p}-{i + 1:02d}-{names[g]}-du-lieu-gioi-han.png", win)
    # Mega
    win.game.setCurrentIndex(0)
    win.tabs.setCurrentIndex(2)
    app.processEvents()
    win.predict_page.ensure_computed()
    if win.predict_page._worker:
        win.predict_page._worker.wait(60000)
    app.processEvents()
    _scroll(win.predict_page, 0, app)
    grab(app, OUT / f"{p}-20-mega-du-doan-ky-toi.png", win)
    win.tabs.setCurrentIndex(6)
    win.mega_history.status_box.setCurrentIndex(1)
    app.processEvents()
    grab(app, OUT / f"{p}-21-mega-lich-su-du-doan.png", win)
    # Miền Nam
    win.game.setCurrentIndex(1)
    win.mn_page.setCurrentIndex(2)
    app.processEvents()
    pp = win.mn_page.predict_page
    pp.ensure_computed()
    if pp._worker:
        pp._worker.wait(120000)
    app.processEvents()
    _scroll(pp, 0, app)
    grab(app, OUT / f"{p}-22-mien-nam-du-doan-ky-toi.png", win)
    win.mn_page.setCurrentIndex(6)
    win.mn_page.history.status_box.setCurrentIndex(1)
    app.processEvents()
    grab(app, OUT / f"{p}-23-mien-nam-lich-su-du-doan.png", win)
    # Lịch sử: tất cả trò
    win.game.setCurrentIndex(2)
    page = win.vl_page("power655")
    page.setCurrentIndex(4)
    page.history.set_game(None)
    page.history.status_box.setCurrentIndex(0)
    page.history.reload()
    app.processEvents()
    from PySide6.QtWidgets import QScrollArea
    w = page.history.parentWidget()
    while w is not None and not isinstance(w, QScrollArea):
        w = w.parentWidget()
    if w is not None:
        w.verticalScrollBar().setValue(0)
    app.processEvents()
    grab(app, OUT / f"{p}-24-lich-su-tat-ca-tro.png", win)
    _scroll(page.history, 1.0, app)
    grab(app, OUT / f"{p}-25-lich-su-tat-ca-cuon.png", win)
    page.history.set_game("power655")
    page.history.reload()


def main() -> int:
    build_db()
    from PySide6.QtWidgets import QApplication

    from xsxs.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    win = MainWindow(db_path=DB)
    win.show()
    app.processEvents()
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    shoot(app, win, 1024, 768)
    shoot(app, win, 1366, 768)
    for page in win.vl_pages.values():
        page.wait_worker()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
