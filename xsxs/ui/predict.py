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
    QSizePolicy,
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
from xsxs.predict_gdb6 import load_gdb6_sample, make_view
from xsxs.ui.chart import FrequencyChart
from xsxs.ui.gdb6 import Gdb6Panel
from xsxs.ui.scrollpage import wrap_page_scroll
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
                gdb6 = None
                if self.kind == "mega":
                    bundle = predict_mega(conn)
                else:
                    bundle = predict_mn(conn, gdb_only=self.gdb_only)
                    gdb6 = load_gdb6_sample(conn)
            finally:
                conn.close()
            self.ok.emit((bundle, gdb6))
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
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 8, 28)
        v.setSpacing(8)

        note = QLabel(HONEST_NOTE)
        note.setObjectName("subtitle")
        note.setWordWrap(True)
        note.setStyleSheet("background:#F8F1E3; color:#5C4A1F; padding:8px 10px; border-radius:6px;")
        v.addWidget(note)

        top = QHBoxLayout()
        self.head = QLabel("Mô hình dự đoán")
        self.head.setStyleSheet("font-weight: 600; font-size: 14px;")
        self.head.setWordWrap(True)
        top.addWidget(self.head, 1)
        if kind == "mn":
            self.scope = QComboBox()
            self.scope.addItem("Lô 2 số giải Đặc biệt", True)
            self.scope.addItem("Lô 2 số mọi giải", False)
            self.scope.currentIndexChanged.connect(self._on_scope)
            top.addWidget(self.scope)
        self.btn_run = QPushButton("Tính lại")
        self.btn_run.clicked.connect(self.recompute)
        top.addWidget(self.btn_run)
        v.addLayout(top)

        filters = QHBoxLayout()
        self.wd_box = QComboBox()
        self.wd_box.setMinimumWidth(110)
        self.wd_box.currentIndexChanged.connect(self._on_selector)
        filters.addWidget(QLabel("Thứ:"))
        filters.addWidget(self.wd_box)
        if kind == "mn":
            self.st_box = QComboBox()
            self.st_box.setMinimumWidth(230)
            self.st_box.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            self.st_box.currentIndexChanged.connect(self._on_selector)
            filters.addWidget(QLabel("Đài:"))
            filters.addWidget(self.st_box)
        self.model_box = QComboBox()
        self.model_box.setMinimumWidth(180)
        for key, label in _CHART_ITEMS:
            if kind != "mn" and key == "station":
                continue
            self.model_box.addItem(label, key)
        self.model_box.currentIndexChanged.connect(self._on_model)
        filters.addWidget(self.model_box, 1)
        v.addLayout(filters)

        self.sub = QLabel("Bấm «Tính lại» hoặc mở tab này để tính trên dữ liệu hiện có.")
        self.sub.setObjectName("subtitle")
        self.sub.setWordWrap(True)
        v.addWidget(self.sub)

        self.picks = QLabel("")
        self.picks.setWordWrap(True)
        self.picks.setTextFormat(Qt.RichText)
        self.picks.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.picks.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        v.addWidget(self.picks)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 8, 12, 8)
        self.chart = FrequencyChart()
        self.chart.setMinimumHeight(300)
        self.chart.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        cl.addWidget(self.chart)
        v.addWidget(card, 0)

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
        # ~12 rows visible, not squeezed — user cuộn trang để xem hết
        row_h = 24
        self.table.verticalHeader().setDefaultSectionSize(row_h)
        table_min = 32 + row_h * 14
        self.table.setMinimumHeight(table_min)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        left.addWidget(self.table, 1)
        mid.addLayout(left, 3)

        right = QVBoxLayout()
        rl = QLabel("Backtest walk-forward so với chọn ngẫu nhiên")
        rl.setStyleSheet("font-weight: 600;")
        rl.setWordWrap(True)
        right.addWidget(rl)
        self.bt = QTextEdit()
        self.bt.setReadOnly(True)
        self.bt.setPlainText("Chưa tính.")
        self.bt.setMinimumHeight(260)  # khoảng 12 dòng trở lên
        self.bt.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        right.addWidget(self.bt, 1)
        mid.addLayout(right, 2)
        v.addLayout(mid, 0)

        self._gdb6_sample = None
        self.gdb6 = None
        if kind == "mn":
            self.gdb6 = Gdb6Panel()
            v.addWidget(self.gdb6, 0)

        self._scroll = wrap_page_scroll(inner)
        outer.addWidget(self._scroll, 1)

    def _on_scope(self):
        self._gdb_only = bool(self.scope.currentData())
        self.recompute()

    def _on_model(self):
        if self._bundle:
            self._fill_chart(self._display_bundle())

    def _on_selector(self):
        if getattr(self, "_syncing_station", False):
            return
        if self.kind == "mn" and hasattr(self, "st_box"):
            self._rebuild_station_box()
        if self._bundle:
            shown = self._display_bundle()
            self._fill_chart(shown)
            self._fill_picks(shown)
            self.model.set_bundle(shown, sort_key=self.model_box.currentData() or "bayes")
        self._fill_gdb6()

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
            self._rebuild_station_box(prefer=None, default_pool=True)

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
            elif st is None and wd is not None and wd in b.weekday_models:
                wm = b.weekday_models[wd]
                models["station"] = replace(
                    wm,
                    key="station",
                    label=f"Theo đài (tất cả đài ngày {WEEKDAY_VI[wd]})",
                )
        return replace(b, models=models)

    def _on_ok(self, result):
        if isinstance(result, tuple):
            bundle, gdb6 = result
        else:
            bundle, gdb6 = result, None
        self.btn_run.setEnabled(True)
        self._bundle = bundle
        self._gdb6_sample = gdb6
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
        self._fill_gdb6()


    def _stations_for_weekday(self, wd: int | None) -> list[str]:
        if self._gdb6_sample is not None and wd is not None:
            codes = self._gdb6_sample.stations_on_weekday(wd)
        elif self._bundle is not None:
            codes = list(self._bundle.station_models.keys())
        else:
            codes = []
        return sorted(codes, key=lambda c: CODE_TO_NAME.get(c, c))

    def _rebuild_station_box(self, prefer=None, default_pool: bool = False):
        if self.kind != "mn" or not hasattr(self, "st_box"):
            return
        wd = self.wd_box.currentData()
        prev = self.st_box.currentData() if prefer is None else prefer
        codes = self._stations_for_weekday(wd)
        self._syncing_station = True
        self.st_box.blockSignals(True)
        self.st_box.clear()
        if wd is not None:
            pool_label = f"Tất cả đài ngày {WEEKDAY_VI[wd]}"
        else:
            pool_label = "Tất cả đài"
        self.st_box.addItem(pool_label, None)
        for c in codes:
            self.st_box.addItem(CODE_TO_NAME.get(c, c), c)
        if default_pool or prev not in codes:
            self.st_box.setCurrentIndex(0)
        else:
            self.st_box.setCurrentIndex(1 + codes.index(prev))
        self.st_box.blockSignals(False)
        self._syncing_station = False

    def _fill_gdb6(self):
        if self.gdb6 is None:
            return
        sample = self._gdb6_sample
        if sample is None or sample.n <= 0:
            self.gdb6.set_empty("Chưa có giải Đặc biệt 6 chữ số trong dữ liệu.")
            return
        wd = self.wd_box.currentData()
        st = self.st_box.currentData() if hasattr(self, "st_box") else None
        name = CODE_TO_NAME.get(st, st) if st else None
        self.gdb6.set_view(make_view(sample, weekday=wd, station=st, station_name=name))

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
        self.picks.setText("Top picks — " + " · ".join(parts))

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
