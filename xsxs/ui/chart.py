"""Biểu đồ tần suất vẽ bằng QPainter (không dùng matplotlib / WebEngine)."""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from xsxs.ui.styles import BAR, BAR_HILITE, BAR_LOW, CARD, LINE, MUTED


class FrequencyChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.counts: list[int] = [0] * 45
        self.n_units = 0
        self.expected = 0.0
        self.mode = "mega"  # mega | loto
        self.caption = ""
        self.unit = "count"  # count | prob
        self.color_mode = "minmax"  # minmax | expected
        self.sort_mode = "number"  # number | freq
        self.setMinimumHeight(340)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet(f"background:{CARD};")

    def set_data(self, counts: list[int], n_draws: int) -> None:
        """Mega 6/45: 45 cột, kỳ vọng = n_draws * 6 / 45."""
        self.counts = list(counts) if counts else [0] * 45
        self.n_units = n_draws
        self.expected = (n_draws * 6 / 45.0) if n_draws else 0
        self.mode = "mega"
        self.unit = "count"
        self.caption = f"{n_draws} kỳ"
        self.update()

    def set_loto(self, counts: list[int], n_values: int, caption: str = "") -> None:
        """Lô tô 00–99: 100 cột, kỳ vọng = n_values / 100."""
        self.counts = list(counts) if counts else [0] * 100
        if len(self.counts) != 100:
            self.counts = (self.counts + [0] * 100)[:100]
        self.n_units = n_values
        self.expected = (n_values / 100.0) if n_values else 0
        self.mode = "loto"
        self.unit = "count"
        self.caption = caption or f"{n_values} lượt số"
        self.update()


    def set_probs(self, probs: list[float], uniform: float, mode: str = "mega", caption: str = "") -> None:
        """Xác suất từng số so với đường cơ sở đều."""
        self.counts = [float(x) * 100.0 for x in (probs or [])]  # hiển thị %
        n = 45 if mode == "mega" else 100
        if len(self.counts) != n:
            self.counts = (self.counts + [0.0] * n)[:n]
        self.n_units = 1 if any(self.counts) else 0
        self.expected = float(uniform) * 100.0
        self.mode = mode
        self.unit = "prob"
        self.caption = caption or "xác suất (%)"
        self.update()

    def set_color_mode(self, mode: str) -> None:
        self.color_mode = mode if mode in ("minmax", "expected") else "minmax"
        self.update()

    def set_sort_mode(self, mode: str) -> None:
        self.sort_mode = mode if mode in ("number", "freq") else "number"
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(CARD))
        w, h = self.width(), self.height()
        n = len(self.counts) or 1
        left, right, top, bottom = 44, 16, 28, 44
        chart = QRect(left, top, max(10, w - left - right), max(10, h - top - bottom))
        values = self.counts
        expected = self.expected
        vmax = max(values) if values else 0
        vmin = min(values) if values else 0
        if self.n_units <= 0 or vmax <= 0:
            y_min, y_max = 0, 1
        else:
            # lô tô (100 cột) luôn từ 0 cho dễ đọc
            y_min = 0 if self.mode == "loto" or vmax <= 20 or self.n_units <= 200 else max(0, int(min(vmin, expected) * 0.75))
            y_max = max(vmax, expected, y_min + 1) * 1.08

        p.setFont(QFont("Noto Sans", 8))
        ticks = 4
        for i in range(ticks + 1):
            val = y_min + (y_max - y_min) * i / ticks
            y = chart.bottom() - (val - y_min) / (y_max - y_min) * chart.height()
            p.setPen(QPen(QColor(LINE), 1))
            p.drawLine(int(chart.left()), int(y), int(chart.right()), int(y))
            p.setPen(QColor(MUTED))
            fmt = f"{val:.2f}" if getattr(self, "unit", "count") == "prob" and val < 10 else f"{val:.0f}"
            p.drawText(QRect(0, int(y) - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, fmt)

        if expected > 0:
            ye = chart.bottom() - (expected - y_min) / (y_max - y_min) * chart.height()
            pen = QPen(QColor("#9A6B2F"))
            pen.setStyle(Qt.DashLine)
            pen.setWidth(1)
            p.setPen(pen)
            p.drawLine(int(chart.left()), int(ye), int(chart.right()), int(ye))

        # thứ tự vẽ: theo số (mặc định) hoặc theo tần suất giảm dần
        labels = list(range(n))
        if getattr(self, "sort_mode", "number") == "freq" and self.mode != "loto":
            labels = sorted(range(n), key=lambda i: (-values[i], i))

        slot = chart.width() / float(n)
        bar_w = max(3.0, slot * (0.72 if n >= 80 else 0.62))
        color_mode = getattr(self, "color_mode", "minmax")
        for pos, i in enumerate(labels):
            val = values[i]
            x = chart.left() + pos * slot + (slot - bar_w) / 2
            bh = (val - y_min) / (y_max - y_min) * chart.height() if y_max > y_min else 0
            y = chart.bottom() - bh
            if color_mode == "expected" and expected > 0:
                if val > expected + 0.25:
                    color = QColor(BAR_HILITE)
                elif val < expected - 0.25:
                    color = QColor(BAR_LOW)
                else:
                    color = QColor(BAR)
            else:
                color = QColor(BAR_HILITE) if val == vmax or (val == vmin and vmax != vmin) else QColor(BAR)
            p.setBrush(color)
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(x, y, bar_w, max(0, bh)), 1 if n >= 80 else 2, 1 if n >= 80 else 2)

        p.setPen(QColor(MUTED))
        p.setFont(QFont("Noto Sans", 7 if getattr(self, "sort_mode", "number") == "freq" and self.mode != "loto" else 8))
        if self.mode == "loto":
            for i in range(0, 100):
                if i == 0 or i % 10 == 0:
                    cx = chart.left() + (i + 0.5) * slot
                    p.drawText(QRect(int(cx) - 12, chart.bottom() + 4, 24, 16), Qt.AlignHCenter, f"{i:02d}")
        else:
            freq_sort = getattr(self, "sort_mode", "number") == "freq"
            for pos, i in enumerate(labels):
                num = i + 1
                if freq_sort or num == 1 or num % 5 == 0:
                    cx = chart.left() + (pos + 0.5) * slot
                    p.drawText(QRect(int(cx) - 10, chart.bottom() + 4, 20, 16), Qt.AlignHCenter, str(num))

        exp_s = f"{expected:.1f}" if expected else "—"
        p.drawText(
            QRect(left, 4, chart.width(), 20),
            Qt.AlignLeft,
            (("Xác suất (%)" if getattr(self, "unit", "count") == "prob" else "Số lần xuất hiện")
            + f"  ·  {self.caption}  ·  kỳ vọng đều = {exp_s}"
            + (f"  ·  thấp nhất {vmin:.2f}  ·  cao nhất {vmax:.2f}" if self.n_units and getattr(self, "unit", "count") == "prob"
               else (f"  ·  thấp nhất {vmin}  ·  cao nhất {vmax}" if self.n_units else ""))),
        )
        p.end()
