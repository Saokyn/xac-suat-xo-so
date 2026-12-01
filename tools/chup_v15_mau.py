# -*- coding: utf-8 -*-
"""Chụp giao diện v1.5 (mẫu, không phát hành): header gọn, thông báo ngắn, thống kê Mega."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "/usr/share/fonts")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QScrollArea, QToolTip

from xsxs.ui.main_window import MainWindow

OUT = ROOT / "screenshots-v1.5-mau"
SEED = ROOT / "data" / "xsxs-seed.db"

from xsxs.updater import format_update_details, format_update_short

_DEMO_REPORTS = [
    {"ok": False, "soft": True, "source": "vietlott.vn",
     "error": "Không lấy được kỳ từ trang chính thức.", "inserted": 0},
    {"ok": True, "source": "github:vietvudanh/vietlott-data", "inserted": 0},
    {"ok": True, "source": "ketquadientoan.com", "inserted": 0},
    {"ok": True, "source": "xsmn", "inserted": 0,
     "note": "Miền Nam: không có ngày thiếu đến 2026-12-01."},
]
SHORT = format_update_short(_DEMO_REPORTS, 0)
DETAILS = format_update_details(_DEMO_REPORTS, 0)


def _scroll_of(tabs) -> QScrollArea | None:
    w = tabs.widget(tabs.currentIndex())
    if isinstance(w, QScrollArea):
        return w
    return w.findChild(QScrollArea) if w else None


def grab(app, path: Path, widget):
    app.processEvents()
    pix = widget.grab()
    path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(path), "PNG")
    print(f"wrote {path} {pix.width()}x{pix.height()}")


def shoot(app, win, w: int, h: int, prefix: str):
    win.resize(w, h)
    win.game.setCurrentIndex(0)
    win.tabs.setCurrentIndex(1)
    win.update_notice.set_report(SHORT, DETAILS, "warn")
    app.processEvents()
    win._toast.hide()

    scroll = _scroll_of(win.tabs)
    if scroll:
        scroll.verticalScrollBar().setValue(0)
    app.processEvents()
    grab(app, OUT / f"{prefix}-header-va-thong-ke-dau-trang.png", win)

    # popup chi tiết mở, vẫn thấy hàng trạng thái và ⓘ
    dlg = win.update_notice.show_details()
    app.processEvents()
    grab(app, OUT / f"{prefix}-hop-chi-tiet.png", dlg)
    # offscreen không raise được hộp thoại; ghép vào ảnh cửa sổ để thấy vị trí
    app.processEvents()
    base = win.grab()
    pop = dlg.grab()
    x = max(24, base.width() - pop.width() - 36)
    y = 56
    from PySide6.QtGui import QPainter, QColor, QPen
    from PySide6.QtCore import QRect
    composite = base.copy()
    painter = QPainter(composite)
    painter.fillRect(QRect(x - 1, y - 1, pop.width() + 2, pop.height() + 2), QColor("#E4E2DC"))
    painter.drawPixmap(x, y, pop)
    painter.end()
    dest = OUT / f"{prefix}-thong-bao-chi-tiet.png"
    composite.save(str(dest), "PNG")
    print(f"wrote {dest} {composite.width()}x{composite.height()} (ghép hộp thoại)")
    dlg.close()
    app.processEvents()

    # tooltip cạnh nút ⓘ
    btn = win.update_notice.btn
    gp = btn.mapToGlobal(btn.rect().bottomLeft())
    QToolTip.showText(gp, btn.toolTip(), btn)
    app.processEvents()
    grab(app, OUT / f"{prefix}-tooltip.png", win)
    QToolTip.hideText()
    app.processEvents()

    # thống kê: đầu trang đã chụp; cuộn qua thẻ, biểu đồ, gap, cặp
    if scroll:
        bar = scroll.verticalScrollBar()
        # khoảng giữa: biểu đồ + chú thích
        mid = max(bar.maximum() // 3, 280)
        bar.setValue(mid)
        app.processEvents()
        grab(app, OUT / f"{prefix}-thong-ke-bieu-do.png", win)
        bar.setValue(bar.maximum())
        app.processEvents()
        grab(app, OUT / f"{prefix}-thong-ke-cuon-het.png", win)
        bar.setValue(0)
        app.processEvents()


def main() -> int:
    app = QApplication(sys.argv)
    win = MainWindow(db_path=SEED)
    win.show()
    app.processEvents()
    shoot(app, win, 1024, 768, "1024")
    shoot(app, win, 1366, 768, "1366")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
