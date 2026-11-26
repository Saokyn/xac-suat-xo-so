# -*- coding: utf-8 -*-
"""Tab mô hình dự đoán xác suất — bảng, biểu đồ, top picks, backtest, ghi chú trung thực."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from xsxs.db import connect
from xsxs.predict import (
    HONEST_NOTE,
    MODEL_LABELS,
    WEEKDAY_VI,
    PredictBundle,
    predict_mega,
    predict_mn,
)
from xsxs.ui.chart import FrequencyChart
from xsxs.xsmn_stations import CODE_TO_NAME


def _pct(p: float, digits: int = 3) -> str:
    return f"{p * 100:.{digits}f}%".replace(".", ",")


_CHART_ITEMS = (
    ("bayes", "Biểu đồ: Tần suất (Bayes)"),
    ("recency", "Biểu đồ: Gần đây"),
    ("markov", "Biểu đồ: Markov"),
    ("gap", "Biểu đồ: Chu kỳ / khoảng nghỉ"),
    ("weekday", "Biểu đồ: Theo thứ"),
    ("station", "Biểu đồ: Theo đài"),
    ("uniform", "Biểu đồ: Đều (cơ sở)"),
)


class ProbTableModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self._rows: list[tuple] = []
        self._headers = ["Số"]
        self._keys: tuple[str, ...] = ()

    def set_bundle(self, bundle: PredictBundle, sort_key: str = "bayes"):
        self.beginResetModel()
        keys = tuple(bundle.keys)
        self._keys = keys
        short = {
            "uniform": "Đều",
            "bayes": "Bayes",
            "recency": "Gần đây",
            "markov": "Markov",
            "gap": "Chu kỳ",
            "weekday": "Theo thứ",
            "station": "Theo đài",
        }
        self._headers = ["Số"] + [short.get(k, MODEL_LABELS[k]) for k in keys]
        models = bundle.models
        n = bundle.n_symbols
        order = list(range(n))
        if sort_key in models:
            probs = models[sort_key].probs
            order = sorted(order, key=lambda i: (-float(probs[i]), i))
        rows = []
        for i in order:
            row = [bundle.labels[i]]
            for k in keys:
                row.append(float(models[k].probs[i]))
            rows.append(tuple(row))
        self._rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return max(1, len(self._headers))

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            if 0 <= section < len(self._headers):
                return self._headers[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self._rows[index.row()]
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        if role == Qt.DisplayRole:
            if index.column() == 0:
                return r[0]
            return _pct(r[index.column()], 3)
        return None


class _ComputeWorker(QThread):
    ok = Signal(object)
    fail = Signal(str)

    def __init__(self, db_path: str, kind: str, gdb_only: bool):
        super().__init__()
        self.db_path = db_path
        self.kind = kind
        self.gdb_only = gdb_only

    def run(self):
        try:
            conn = connect(self.db_path)
            try:
                if self.kind == "mega":
                    bundle = predict_mega(conn)
                else:
                    bundle = predict_mn(conn, gdb_only=self.gdb_only)
            finally:
                conn.close()
            self.ok.emit(bundle)
        except Exception as e:
            self.fail.emit(str(e))


class PredictPage(QWidget):
    """kind = 'mega' hoặc 'mn'."""

    def __init__(self, db_path: str, kind: str = "mega", parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.kind = kind
        self._bundle: PredictBundle | None = None
        self._worker = None
        self._gdb_only = True
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(8)

        note = QLabel(HONEST_NOTE)
        note.setObjectName("subtitle")
        note.setWordWrap(True)
        note.setStyleSheet("background:#F8F1E3; color:#5C4A1F; padding:8px 10px; border-radius:6px;")
        v.addWidget(note)

        top = QHBoxLayout()
        self.head = QLabel("Mô hình dự đoán")
        self.head.setStyleSheet("font-weight: 600; font-size: 14px;")
        top.addWidget(self.head, 1)
        if kind == "mn":
            self.scope = QComboBox()
            self.scope.addItem("Lô 2 số giải Đặc biệt", True)
            self.scope.addItem("Lô 2 số mọi giải", False)
            self.scope.currentIndexChanged.connect(self._on_scope)
            top.addWidget(self.scope)
        self.wd_box = QComboBox()
        self.wd_box.setMinimumWidth(120)
        self.wd_box.currentIndexChanged.connect(self._on_selector)
        top.addWidget(QLabel("Thứ:"))
        top.addWidget(self.wd_box)
        if kind == "mn":
            self.st_box = QComboBox()
            self.st_box.setMinimumWidth(140)
            self.st_box.currentIndexChanged.connect(self._on_selector)
            top.addWidget(QLabel("Đài:"))
            top.addWidget(self.st_box)
        self.model_box = QComboBox()
        for key, label in _CHART_ITEMS:
            if kind != "mn" and key == "station":
                continue
            self.model_box.addItem(label, key)
        self.model_box.currentIndexChanged.connect(self._on_model)
        top.addWidget(self.model_box)
        self.btn_run = QPushButton("Tính lại")
        self.btn_run.clicked.connect(self.recompute)
        top.addWidget(self.btn_run)
        v.addLayout(top)

        self.sub = QLabel("Bấm «Tính lại» hoặc mở tab này để tính trên dữ liệu hiện có.")
        self.sub.setObjectName("subtitle")
        self.sub.setWordWrap(True)
        v.addWidget(self.sub)

        self.picks = QLabel("")
        self.picks.setWordWrap(True)
        v.addWidget(self.picks)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 8, 12, 8)
        self.chart = FrequencyChart()
        self.chart.setMinimumHeight(200)
        cl.addWidget(self.chart)
        v.addWidget(card, 2)

        mid = QHBoxLayout()
        left = QVBoxLayout()
        tl = QLabel("Xác suất từng số so với mức đều")
        tl.setStyleSheet("font-weight: 600;")
        left.addWidget(tl)
        self.model = ProbTableModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setColumnWidth(0, 44)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        left.addWidget(self.table, 1)
        mid.addLayout(left, 3)

        right = QVBoxLayout()
        rl = QLabel("Backtest walk-forward so với chọn ngẫu nhiên")
        rl.setStyleSheet("font-weight: 600;")
        right.addWidget(rl)
        self.bt = QTextEdit()
        self.bt.setReadOnly(True)
        self.bt.setPlainText("Chưa tính.")
        right.addWidget(self.bt, 1)
        mid.addLayout(right, 2)
        v.addLayout(mid, 3)

    def _on_scope(self):
        self._gdb_only = bool(self.scope.currentData())
        self.recompute()

    def _on_model(self):
        if self._bundle:
            self._fill_chart(self._display_bundle())

    def _on_selector(self):
        if self._bundle:
            shown = self._display_bundle()
            self._fill_chart(shown)
            self._fill_picks(shown)
            self.model.set_bundle(shown, sort_key=self.model_box.currentData() or "bayes")

    def ensure_computed(self):
        if self._bundle is None and (self._worker is None or not self._worker.isRunning()):
            self.recompute()

    def recompute(self):
        if self._worker and self._worker.isRunning():
            return
        self.btn_run.setEnabled(False)
        self.sub.setText("Đang tính mô hình (numpy, khi cần, có lưu tạm)…")
        self._worker = _ComputeWorker(self.db_path, self.kind, self._gdb_only)
        self._worker.ok.connect(self._on_ok)
        self._worker.fail.connect(self._on_fail)
        self._worker.start()

    def _on_fail(self, err: str):
        self.btn_run.setEnabled(True)
        self.sub.setText("Không tính được: " + err)
        self._worker = None

    def _fill_selector_boxes(self, bundle: PredictBundle):
        self.wd_box.blockSignals(True)
        self.wd_box.clear()
        wds = sorted(bundle.weekday_models.keys())
        for w in wds:
            self.wd_box.addItem(WEEKDAY_VI[w], w)
        if bundle.default_weekday in bundle.weekday_models:
            idx = list(wds).index(bundle.default_weekday)
            self.wd_box.setCurrentIndex(idx)
        self.wd_box.blockSignals(False)
        if self.kind == "mn":
            self.st_box.blockSignals(True)
            self.st_box.clear()
            codes = sorted(bundle.station_models.keys(), key=lambda c: CODE_TO_NAME.get(c, c))
            for c in codes:
                self.st_box.addItem(CODE_TO_NAME.get(c, c), c)
            if bundle.default_station in bundle.station_models:
                self.st_box.setCurrentIndex(codes.index(bundle.default_station))
            self.st_box.blockSignals(False)

    def _display_bundle(self) -> PredictBundle:
        b = self._bundle
        models = dict(b.models)
        wd = self.wd_box.currentData()
        if wd is not None and wd in b.weekday_models:
            models["weekday"] = b.weekday_models[wd]
        if self.kind == "mn" and hasattr(self, "st_box"):
            st = self.st_box.currentData()
            if st and st in b.station_models:
                models["station"] = b.station_models[st]
        return replace(b, models=models)

    def _on_ok(self, bundle: PredictBundle):
        self.btn_run.setEnabled(True)
        self._bundle = bundle
        self._worker = None
        self.head.setText(bundle.title)
        self.sub.setText(
            f"{bundle.n_history:,} kỳ/lượt trong mẫu · mới nhất {bundle.last_label}. ".replace(",", ".")
            + "Xác suất là phân bố trên các số (tổng = 100%). "
            "Ô «Thứ» / «Đài» chỉ đổi xác suất đang xem; backtest vẫn dùng đúng thứ/đài của từng lượt lịch sử."
        )
        self._fill_selector_boxes(bundle)
        shown = self._display_bundle()
        self._fill_chart(shown)
        self._fill_picks(shown)
        self._fill_backtest(bundle)
        self.model.set_bundle(shown, sort_key=self.model_box.currentData() or "bayes")

    def _fill_chart(self, bundle: PredictBundle):
        key = self.model_box.currentData() or "bayes"
        if key not in bundle.models:
            key = "bayes"
        model = bundle.models[key]
        mode = "mega" if bundle.kind == "mega" else "loto"
        self.chart.set_probs(list(model.probs), bundle.uniform, mode=mode, caption=model.label)

    def _fill_picks(self, bundle: PredictBundle):
        parts = []
        for key in bundle.keys:
            m = bundle.models[key]
            nums = " ".join(f"{n:02d}" for n in m.top)
            parts.append(f"<b>{m.label}:</b> {nums}")
        self.picks.setText("Top picks — " + " &nbsp;·&nbsp; ".join(parts))

    def _fill_backtest(self, bundle: PredictBundle):
        def grp(n: int) -> str:
            return f"{int(n):,}".replace(",", ".")

        lines = [
            "Walk-forward vs ngẫu nhiên (p nhị thức một phía, H1: tỉ lệ trúng > ngẫu nhiên). "
            "p < 0,05 chỉ là tín hiệu trên mẫu quá khứ, không phải công cụ bắt số. "
            "Đã chạy nhiều mô hình trên cùng dữ liệu; một p nhỏ có thể gặp do kiểm định lặp. "
            "Hiệu ứng (nếu có) cần xem cả độ lệch phần trăm, không chỉ p."
        ]
        for r in bundle.backtest:
            if r.opportunities <= 0:
                lines.append(f"• {r.label}: chưa đủ dữ liệu để kiểm.")
                continue
            pv = ("%0.4g" % r.p_value).replace(".", ",")
            lines.append(
                f"• {r.label}: {_pct(r.hit_rate, 2)} (ngẫu nhiên {_pct(r.random_rate, 2)}), "
                f"p={pv} — {grp(r.hits)}/{grp(r.opportunities)} trong {grp(r.n_trials)} lượt"
            )
        if bundle.model_notes:
            lines.append("")
            lines.append(bundle.model_notes)
        self.bt.setPlainText("\n".join(lines))
