# -*- coding: utf-8 -*-
"""Khung giải Đặc biệt 6 chữ số trên tab Mô hình dự đoán (miền Nam)."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableView,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from xsxs.predict_gdb6 import (
    GDB6_NOTE,
    POSITION_NAMES,
    Gdb6View,
    excluded_5_note,
)
from xsxs.ui.styles import ACCENT, ACCENT_SOFT


def _pct(p: float, digits: int = 2) -> str:
    return f"{p * 100:.{digits}f}%".replace(".", ",")


def _grp(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


class DigitProbModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self._probs = None
        self._pred = None
        self._counts = None

    def set_view(self, view: Gdb6View | None):
        self.beginResetModel()
        if view is None:
            self._probs = None
            self._pred = None
            self._counts = None
        else:
            self._probs = view.probs
            self._pred = view.pred_digits
            self._counts = view.counts
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 10

    def columnCount(self, parent=QModelIndex()):
        return 1 + 6

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal:
            if section == 0:
                return "Số"
            if 1 <= section <= 6:
                return POSITION_NAMES[section - 1]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r, c = index.row(), index.column()
        is_pred = (
            self._pred is not None and c >= 1 and self._pred[c - 1] == r
        )
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        if role == Qt.FontRole and (c == 0 or is_pred):
            f = QFont()
            f.setBold(True)
            return f
        if role == Qt.BackgroundRole and is_pred:
            return QColor(ACCENT_SOFT)
        if role == Qt.ForegroundRole and is_pred:
            return QColor(ACCENT)
        if role == Qt.DisplayRole:
            if c == 0:
                return str(r)
            if self._probs is None:
                return "—"
            return _pct(float(self._probs[c - 1, r]), 2)
        if role == Qt.ToolTipRole and self._counts is not None and c >= 1:
            n = int(self._counts[c - 1].sum())
            k = int(self._counts[c - 1, r])
            return f"{k}/{n} lượt trước khi làm mượt"
        return None


class _DigitChip(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 6, 10, 6)
        v.setSpacing(0)
        self.pos = QLabel("")
        self.pos.setObjectName("subtitle")
        self.pos.setAlignment(Qt.AlignCenter)
        self.digit = QLabel("—")
        self.digit.setAlignment(Qt.AlignCenter)
        self.digit.setStyleSheet(
            f"font-size: 26px; font-weight: 700; color: {ACCENT}; letter-spacing: 1px;"
        )
        self.prob = QLabel("")
        self.prob.setObjectName("subtitle")
        self.prob.setAlignment(Qt.AlignCenter)
        v.addWidget(self.pos)
        v.addWidget(self.digit)
        v.addWidget(self.prob)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

    def set_values(self, pos_name: str, digit: int, p: float):
        self.pos.setText(pos_name)
        self.digit.setText(str(digit))
        self.prob.setText(_pct(p, 1))


class Gdb6Panel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 12)
        v.setSpacing(8)

        title = QLabel("Giải Đặc biệt — 6 chữ số")
        title.setStyleSheet("font-weight: 600; font-size: 14px;")
        title.setWordWrap(True)
        v.addWidget(title)

        self.intro = QLabel(
            "Tần suất từng hàng chữ số (trăm nghìn → đơn vị), làm mượt Bayes về 10%. "
            "Dùng cùng ô Thứ / Đài ở trên, gồm «Tất cả đài ngày thứ …»."
        )
        self.intro.setObjectName("subtitle")
        self.intro.setWordWrap(True)
        v.addWidget(self.intro)

        self.excl = QLabel("")
        self.excl.setObjectName("subtitle")
        self.excl.setWordWrap(True)
        self.excl.setStyleSheet(
            "background:#F8F1E3; color:#5C4A1F; padding:8px 10px; border-radius:6px;"
        )
        v.addWidget(self.excl)

        self.filter_l = QLabel("")
        self.filter_l.setWordWrap(True)
        v.addWidget(self.filter_l)

        pred_row = QHBoxLayout()
        pred_cap = QLabel("Dự đoán kỳ tới")
        pred_cap.setStyleSheet("font-weight: 600;")
        self.pred_num = QLabel("——————")
        self.pred_num.setStyleSheet(
            f"font-size: 22px; font-weight: 700; color: {ACCENT}; letter-spacing: 3px;"
        )
        pred_row.addWidget(pred_cap)
        pred_row.addSpacing(12)
        pred_row.addWidget(self.pred_num)
        pred_row.addStretch(1)
        v.addLayout(pred_row)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.chips = [_DigitChip() for _ in range(6)]
        for ch in self.chips:
            chips.addWidget(ch, 1)
        v.addLayout(chips)

        self.alts = QLabel("")
        self.alts.setWordWrap(True)
        self.alts.setTextFormat(Qt.RichText)
        self.alts.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        v.addWidget(self.alts)

        tl = QLabel("Xác suất từng chữ số (0–9) theo hàng, đã làm mượt Bayes")
        tl.setStyleSheet("font-weight: 600;")
        tl.setWordWrap(True)
        v.addWidget(tl)

        self.model = DigitProbModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 44)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Đủ 10 hàng chữ số, không bị ép
        table_h = 34 + 26 * 10
        self.table.setMinimumHeight(table_h)
        self.table.setMaximumHeight(table_h + 6)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        v.addWidget(self.table)

        bl = QLabel("Backtest walk-forward — từng hàng vs 10%, cả 6 số vs 1/1.000.000")
        bl.setStyleSheet("font-weight: 600;")
        bl.setWordWrap(True)
        v.addWidget(bl)
        self.bt = QTextEdit()
        self.bt.setReadOnly(True)
        self.bt.setPlainText("Chưa tính.")
        self.bt.setMinimumHeight(260)
        self.bt.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        v.addWidget(self.bt)

    def set_empty(self, msg: str = "Chưa tính."):
        self.filter_l.setText("")
        self.pred_num.setText("——————")
        for i, ch in enumerate(self.chips):
            ch.set_values(POSITION_NAMES[i], 0, 0.0)
            ch.digit.setText("—")
            ch.prob.setText("")
        self.alts.setText("")
        self.excl.setText("")
        self.model.set_view(None)
        self.bt.setPlainText(msg)

    def set_view(self, view: Gdb6View):
        self.excl.setText(excluded_5_note(view.sample))
        n = _grp(view.n)
        self.filter_l.setText(
            f"Bộ lọc: {view.filter_label}  ·  {n} lượt 6 chữ số trong mẫu đang xem."
        )
        self.pred_num.setText(view.predicted)
        for i, ch in enumerate(self.chips):
            ch.set_values(POSITION_NAMES[i], view.pred_digits[i], view.pred_probs[i])
        parts = []
        for i, (num, p) in enumerate(view.alternatives):
            mark = " (số chính)" if i == 0 else ""
            parts.append(f"<b>{num}</b>{mark} ({_pct(p, 4)})")
        self.alts.setText(
            "Phương án hàng đầu (tích xác suất, giả định độc lập): " + " · ".join(parts)
            + f". Tích số chính: {_pct(view.joint_p, 4)}."
        )
        self.model.set_view(view)
        self.bt.setPlainText(_format_backtest(view))


def _format_backtest(view: Gdb6View) -> str:
    bt = view.backtest
    lines = [
        "Walk-forward vs ngẫu nhiên (p nhị thức một phía, H1: tỉ lệ trúng > ngẫu nhiên). "
        "Mỗi hàng so với 10%; cả 6 chữ số so với 1/1.000.000. "
        "p < 0,05 chỉ là tín hiệu trên mẫu quá khứ, không phải công cụ bắt số. "
        "Sáu hàng + một kiểm định cả dãy trên cùng dữ liệu — một p nhỏ có thể gặp do kiểm định lặp. "
        + GDB6_NOTE,
        "",
        f"Bộ lọc hiện tại: {view.filter_label}.",
    ]
    if not bt.enough:
        lines.append(
            f"Chưa đủ dữ liệu để kiểm (cần ít nhất {bt.min_hist} lượt khớp bộ lọc trước kỳ thử)."
        )
    else:
        lines.append(
            f"Sau {bt.min_hist} lượt lịch sử đầu, { _grp(bt.n_trials) } lượt thử."
        )
        for pos in bt.positions:
            pv = ("%0.4g" % pos.p_value).replace(".", ",")
            lines.append(
                f"• {pos.name}: {_pct(pos.hit_rate, 2)} (ngẫu nhiên {_pct(pos.random_rate, 2)}), "
                f"p={pv} — {_grp(pos.hits)}/{_grp(pos.n_trials)}"
            )
        fpv = ("%0.4g" % bt.full_p_value).replace(".", ",")
        lines.append(
            f"• Cả 6 chữ số: {_grp(bt.full_hits)}/{_grp(bt.n_trials)} "
            f"({_pct(bt.full_rate, 6)}; ngẫu nhiên 1/1.000.000), p={fpv}"
        )
    ov = view.overall_backtest
    if view.station is not None or view.weekday is not None:
        if ov.enough:
            lines.append("")
            lines.append(
                "Tham chiếu mọi thứ, mọi đài (cùng quy tắc, chỉ GDB 6 chữ số): "
                + ", ".join(
                    f"{p.name} {_pct(p.hit_rate, 2)} p={('%0.4g' % p.p_value).replace('.', ',')}"
                    for p in ov.positions
                )
                + f"; cả 6 số {_grp(ov.full_hits)}/{_grp(ov.n_trials)} "
                f"p={('%0.4g' % ov.full_p_value).replace('.', ',')}."
            )
    return "\n".join(lines)
