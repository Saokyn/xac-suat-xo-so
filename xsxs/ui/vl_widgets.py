# -*- coding: utf-8 -*-
"""Widget dùng chung: thẻ «Dự đoán kỳ tới», biểu đồ cột tổng quát, bảng nhỏ."""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from xsxs.ui.styles import BAR, BAR_HILITE, BAR_LOW, CARD, LINE, MUTED, TEXT

WEEKDAY_VI = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")


def vn_date(iso: str | None) -> str:
    if not iso:
        return ""
    from datetime import date

    d = date.fromisoformat(iso[:10])
    return f"{WEEKDAY_VI[d.weekday()]}, {d.day:02d}/{d.month:02d}/{d.year}"


def grp(n) -> str:
    return f"{int(n):,}".replace(",", ".")


class NextDrawCard(QFrame):
    """Thẻ to, rõ: trò · kỳ tới · ngày · bộ số · mô hình · một dòng backtest trung thực."""

    model_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("next-card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(8)
        top = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        k = QLabel("DỰ ĐOÁN KỲ TỚI")
        k.setObjectName("next-kicker")
        self.game = QLabel("—")
        self.game.setObjectName("next-game")
        self.target = QLabel("")
        self.target.setObjectName("next-target")
        self.target.setWordWrap(True)
        left.addWidget(k)
        left.addWidget(self.game)
        left.addWidget(self.target)
        top.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(2)
        ml = QLabel("Mô hình")
        ml.setObjectName("ball-caption")
        self.model_box = QComboBox()
        self.model_box.setMinimumWidth(200)
        self.model_box.currentIndexChanged.connect(self._on_model)
        right.addWidget(ml)
        right.addWidget(self.model_box)
        right.addStretch()
        top.addLayout(right, 0)
        v.addLayout(top)
        self.groups_host = QWidget()
        self.groups_lay = QVBoxLayout(self.groups_host)
        self.groups_lay.setContentsMargins(0, 2, 0, 2)
        self.groups_lay.setSpacing(6)
        v.addWidget(self.groups_host)
        self.model_line = QLabel("")
        self.model_line.setObjectName("next-model")
        self.model_line.setWordWrap(True)
        v.addWidget(self.model_line)
        self.honest = QLabel("")
        self.honest.setObjectName("next-honest")
        self.honest.setWordWrap(True)
        v.addWidget(self.honest)
        self._syncing = False

    def set_models(self, items: list[tuple[str, str]], current: str) -> None:
        self._syncing = True
        self.model_box.clear()
        for key, label in items:
            self.model_box.addItem(label, key)
        keys = [k for k, _ in items]
        if current in keys:
            self.model_box.setCurrentIndex(keys.index(current))
        self._syncing = False

    def current_model(self) -> str | None:
        return self.model_box.currentData()

    def _on_model(self):
        if not self._syncing and self.model_box.currentData():
            self.model_changed.emit(self.model_box.currentData())

    def _clear_groups(self):
        while self.groups_lay.count():
            item = self.groups_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()

    def set_content(self, game: str, target: str, groups: list[tuple[str, list[str], str]],
                    model_line: str, honest: str) -> None:
        """groups = [(chú thích, [số…], 'ball' | 'ball-bonus')]."""
        self.game.setText(game)
        self.target.setText(target)
        self._clear_groups()
        for caption, nums, style in groups:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            c = QLabel(caption)
            c.setObjectName("ball-caption")
            c.setFixedWidth(118)
            c.setWordWrap(True)
            h.addWidget(c)
            for s in nums:
                b = QLabel(s)
                b.setObjectName(style)
                b.setAlignment(Qt.AlignCenter)
                h.addWidget(b)
            h.addStretch()
            self.groups_lay.addWidget(row)
        self.model_line.setText(model_line)
        self.honest.setText(honest)

    def set_empty(self, game: str, msg: str) -> None:
        self.set_content(game, msg, [], "", "Chưa có dự đoán.")


class BarChart(QWidget):
    """Biểu đồ cột tổng quát: trục đứng từ 0, đường kỳ vọng, cột lệch tô màu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values: list[float] = []
        self.labels: list[str] = []
        self.expected: list[float] | float = 0.0
        self.caption = ""
        self.unit = "lần"
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

    def set_data(self, values, labels, expected, caption: str = "", unit: str = "lần"):
        self.values = [float(x) for x in values]
        self.labels = list(labels)
        self.expected = expected
        self.caption = caption
        self.unit = unit
        self.update()

    def _exp(self, i: int) -> float:
        if isinstance(self.expected, (list, tuple)):
            return float(self.expected[i]) if i < len(self.expected) else 0.0
        return float(self.expected)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(CARD))
        n = len(self.values)
        if n == 0:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Chưa có dữ liệu.")
            return
        left, right, top, bottom = 48, 12, 26, 34
        w, h = self.width(), self.height()
        chart = QRect(left, top, max(10, w - left - right), max(10, h - top - bottom))
        exps = [self._exp(i) for i in range(n)]
        vmax = max(max(self.values), max(exps)) * 1.08 or 1.0
        f = QFont(self.font())
        f.setPointSizeF(8)
        p.setFont(f)
        p.setPen(QPen(QColor(LINE)))
        for j in range(5):
            y = chart.bottom() - chart.height() * j / 4
            p.drawLine(chart.left(), int(y), chart.right(), int(y))
            p.setPen(QColor(MUTED))
            val = vmax * j / 4
            txt = f"{val:.0f}" if vmax >= 10 else f"{val:.2f}".replace(".", ",")
            p.drawText(QRect(0, int(y) - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, txt)
            p.setPen(QPen(QColor(LINE)))
        bw = chart.width() / n
        for i, v in enumerate(self.values):
            e = exps[i]
            col = BAR
            if e > 0:
                col = BAR_HILITE if v > e else BAR_LOW
            bh = chart.height() * v / vmax
            x = chart.left() + i * bw
            p.fillRect(int(x + bw * 0.12), int(chart.bottom() - bh), max(1, int(bw * 0.76)), int(bh), QColor(col))
        # đường kỳ vọng
        p.setPen(QPen(QColor(TEXT), 1, Qt.DashLine))
        if isinstance(self.expected, (list, tuple)):
            pts = []
            for i in range(n):
                x = chart.left() + (i + 0.5) * bw
                y = chart.bottom() - chart.height() * exps[i] / vmax
                pts.append((x, y))
            for a, b in zip(pts, pts[1:]):
                p.drawLine(int(a[0]), int(a[1]), int(b[0]), int(b[1]))
        else:
            y = chart.bottom() - chart.height() * exps[0] / vmax
            p.drawLine(chart.left(), int(y), chart.right(), int(y))
        p.setPen(QColor(MUTED))
        step = max(1, int(n / max(1, chart.width() / 26)))
        for i in range(0, n, step):
            x = chart.left() + i * bw
            p.drawText(QRect(int(x - 10), chart.bottom() + 4, int(bw + 20), 14), Qt.AlignCenter, self.labels[i])
        p.setPen(QColor(TEXT))
        p.drawText(QRect(left, 4, chart.width(), 18), Qt.AlignLeft | Qt.AlignVCenter, self.caption)


def mini_table(headers: list[str], min_rows: int = 6) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionMode(QAbstractItemView.NoSelection)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setStretchLastSection(True)
    t.verticalHeader().setDefaultSectionSize(26)
    t.setMinimumHeight(34 + 26 * min_rows)
    t.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    return t


def fill_table(t: QTableWidget, rows: list[list], align_center_from: int = 1) -> None:
    t.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            it = QTableWidgetItem(str(val))
            if j >= align_center_from:
                it.setTextAlignment(Qt.AlignCenter)
            t.setItem(i, j, it)


def stat_card(kicker: str) -> tuple[QFrame, QLabel, QLabel]:
    card = QFrame()
    card.setObjectName("stat-card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(2)
    k = QLabel(kicker)
    k.setObjectName("stat-card-kicker")
    val = QLabel("—")
    val.setObjectName("stat-card-value")
    val.setWordWrap(True)
    det = QLabel("")
    det.setObjectName("stat-card-detail")
    det.setWordWrap(True)
    lay.addWidget(k)
    lay.addWidget(val)
    lay.addWidget(det)
    return card, val, det


def section(title: str) -> QLabel:
    lab = QLabel(title)
    lab.setObjectName("section-title")
    lab.setWordWrap(True)
    return lab


def note(text: str, obj: str = "subtitle") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(obj)
    lab.setWordWrap(True)
    return lab


def fit_height(t: QTableWidget, extra: int = 6) -> None:
    """Bảng ngắn: cao vừa đủ số dòng, không thanh cuộn trong, không khoảng trống thừa."""
    t.resizeRowsToContents()
    h = t.horizontalHeader().sizeHint().height()
    h += sum(t.rowHeight(i) for i in range(t.rowCount()))
    h += 2 * t.frameWidth() + extra
    if t.horizontalScrollBar().isVisible():
        h += t.horizontalScrollBar().height()
    t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t.setMinimumHeight(h)
    t.setMaximumHeight(h)


def p_text(p: float | None) -> str:
    """p cho bảng: 3 chữ số khi gần ngưỡng 0,05 để không làm tròn 0,047 thành 0,05."""
    if p is None:
        return "—"
    if p < 1e-4:
        return "< 0,0001"
    if p < 0.01:
        return f"{p:.4f}".replace(".", ",")
    if p < 0.1:
        return f"{p:.3f}".replace(".", ",")
    return f"{p:.2f}".replace(".", ",")
