# -*- coding: utf-8 -*-
"""Chụp giao diện v1.7 (mẫu, không phát hành): tab «Mô hình chứng khoán» + lịch sử dự đoán đồng thuận.

CSDL tạm riêng (/tmp/xsxs-v17-mau.db), không đụng data/xsxs-seed.db hay CSDL người dùng.
Các dòng «đã trùng» của mô hình đồng thuận trong Lịch sử được tạo bằng tái hiện trung thực:
tạm cất các kỳ cuối, tính + lưu dự đoán, rồi mới nạp kết quả thật và đối chiếu.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "/usr/share/fonts")

import chup_v16_mau as base  # noqa: E402

OUT = ROOT / "screenshots-v1.7-mau"
base.DB = Path("/tmp/xsxs-v17-mau.db")
REPLAY = 3


def stock_replay(conn) -> None:
    from xsxs import stock_models as sm
    from xsxs.games import GAME_ORDER
    from xsxs.vl_store import reconcile_predictions

    def save(keys):
        for k in keys:
            res = sm.compute(conn, k)
            info, _ = sm.save_ensemble(conn, res)
            conn.execute("UPDATE prediction_log SET note=COALESCE(note || ' · ', '') || ? "
                         "WHERE game=? AND target_draw=? AND model=?",
                         (base.NOTE, info.game, info.target_draw, sm.ENS_MODEL))

    for g in GAME_ORDER:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM vl_draw WHERE game=? ORDER BY CAST(draw_id AS INTEGER) DESC LIMIT ?", (g, REPLAY))]
        rows.reverse()
        for r in rows:
            conn.execute("DELETE FROM vl_draw WHERE game=? AND draw_id=?", (g, r["draw_id"]))
        for r in rows:
            save([g])
            conn.execute(f"INSERT INTO vl_draw({','.join(r)}) VALUES ({','.join('?' * len(r))})", list(r.values()))
            reconcile_predictions(conn)
        conn.commit()
    rows = [dict(r) for r in conn.execute("SELECT * FROM mega645 ORDER BY draw_id DESC LIMIT ?", (REPLAY,))]
    rows.reverse()
    for r in rows:
        conn.execute("DELETE FROM mega645 WHERE draw_id=?", (r["draw_id"],))
    for r in rows:
        save(["mega"])
        conn.execute(f"INSERT INTO mega645({','.join(r)}) VALUES ({','.join('?' * len(r))})", list(r.values()))
        reconcile_predictions(conn)
    conn.commit()
    days = [r["draw_date"] for r in conn.execute("SELECT draw_date FROM xsmn_day ORDER BY draw_date DESC LIMIT 2")]
    days.reverse()
    store = {}
    for d in days:
        store[d] = [[dict(x) for x in conn.execute(f"SELECT * FROM {t} WHERE draw_date=?", (d,))]
                    for t in ("xsmn_day", "xsmn_draw", "xsmn_prize")]
        for t in ("xsmn_prize", "xsmn_draw", "xsmn_day"):
            conn.execute(f"DELETE FROM {t} WHERE draw_date=?", (d,))
    for d in days:
        save(["mn_lo2", "mn_gdb6"])
        for t, rows_ in zip(("xsmn_day", "xsmn_draw", "xsmn_prize"), store[d]):
            for r in rows_:
                conn.execute(f"INSERT INTO {t}({','.join(r)}) VALUES ({','.join('?' * len(r))})", list(r.values()))
        reconcile_predictions(conn)
    conn.commit()
    sm.clear_cache()


def build_db() -> None:
    from xsxs.db import connect
    base.build_db()
    conn = connect(base.DB)
    stock_replay(conn)
    conn.close()


def _scroll_to(page, widget, app):
    from PySide6.QtWidgets import QScrollArea
    sc = page.findChild(QScrollArea)
    app.processEvents()
    y = widget.mapTo(sc.widget(), widget.rect().topLeft()).y()
    sc.verticalScrollBar().setValue(max(0, y - 8))
    app.processEvents()


def _shots(app, win, sp, prefix: str):
    sp.ensure_computed()
    sp.wait_all()
    app.processEvents()
    sp._fit_rows()
    win._toast.hide()
    base._scroll(sp, 0, app)
    base.grab(app, OUT / f"{prefix}-a-the-du-doan.png", win)
    _scroll_to(sp, sp.table, app)
    base.grab(app, OUT / f"{prefix}-b-bang-diem.png", win)
    base._scroll(sp, 1.0, app)
    base.grab(app, OUT / f"{prefix}-c-bieu-do-giai-thich.png", win)


def shoot(app, win, w: int, h: int):
    from xsxs.games import GAME_ORDER
    from xsxs import stock_models as sm

    win.resize(w, h)
    win._toast.hide()
    p = f"{w}"
    win.game.setCurrentIndex(0)
    win.tabs.setCurrentIndex(7)
    app.processEvents()
    _shots(app, win, win.mega_stock, f"{p}-01-mega")
    win.game.setCurrentIndex(1)
    win.mn_page.setCurrentIndex(7)
    app.processEvents()
    sp = win.mn_page.stock_page
    sp.sub_group.button(0).click()
    _shots(app, win, sp, f"{p}-02-mien-nam-lo")
    sp.sub_group.button(1).click()
    _shots(app, win, sp, f"{p}-03-mien-nam-gdb6")
    sp.sub_group.button(0).click()
    for i, g in enumerate(GAME_ORDER):
        win.game.setCurrentIndex(2 + i)
        page = win.vl_page(g)
        app.processEvents()
        page.setCurrentIndex(6)
        app.processEvents()
        _shots(app, win, page.stock_page, f"{p}-{4 + i:02d}-{g}")
        page.wait_worker()
    # Lịch sử: chỉ mô hình đồng thuận, mọi trò
    win.game.setCurrentIndex(2)
    page = win.vl_page("power655")
    page.setCurrentIndex(4)
    hv = page.history
    hv.set_game(None)
    hv.status_box.setCurrentIndex(0)
    hv.reload()
    i = hv.model_box.findData(sm.ENS_MODEL)
    if i >= 0:
        hv.model_box.setCurrentIndex(i)
    hv.reload()
    app.processEvents()
    base._scroll(hv, 0, app)
    base.grab(app, OUT / f"{p}-10-lich-su-dong-thuan.png", win)
    hv.model_box.setCurrentIndex(0)
    hv.set_game("power655")
    hv.reload()


def main() -> int:
    build_db()
    from PySide6.QtWidgets import QApplication
    from xsxs.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    win = MainWindow(db_path=base.DB)
    win.show()
    app.processEvents()
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    base.OUT = OUT
    shoot(app, win, 1024, 768)
    shoot(app, win, 1366, 768)
    for page in win.vl_pages.values():
        page.wait_worker()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
