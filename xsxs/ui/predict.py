# -*- coding: utf-8 -*-
"""Tab mô hình dự đoán xác suất — bảng, biểu đồ, top picks, backtest, ghi chú trung thực."""
from __future__ import annotations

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
    bundle_for_slice,
    load_predict_source,
)
from xsxs.predict_gdb6 import load_gdb6_sample, make_view
from xsxs.ui.chart import FrequencyChart
from xsxs.ui.gdb6 import Gdb6Panel
from xsxs.ui.scrollpage import wrap_page_scroll
from xsxs.ui.vl_widgets import NextDrawCard, vn_date
from xsxs.weekday_map import WeekdaySchedule, load_schedule, mega_weekdays_from_dates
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
                source = load_predict_source(conn, self.kind, gdb_only=self.gdb_only)
                gdb6 = None
                sched = None
                if self.kind == "mn":
                    gdb6 = load_gdb6_sample(conn)
                    sched = load_schedule(conn)
                card = None
                try:
                    from xsxs.next_card import mega_card, mn_card

                    if self.kind == "mega":
                        card = mega_card(conn)
                    else:
                        card = mn_card(conn, gdb6_sample=gdb6, sched=sched)
                except Exception as e:  # thẻ lỗi không chặn phần còn lại
                    card = str(e)
            finally:
                conn.close()
            self.ok.emit((source, gdb6, sched, card))
        except Exception as e:
            self.fail.emit(str(e))


class PredictPage(QWidget):
    """kind = 'mega' hoặc 'mn'."""

    def __init__(self, db_path: str, kind: str = "mega", parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.kind = kind
        self._bundle: PredictBundle | None = None
        self._source = None
        self._sched: WeekdaySchedule | None = None
        self._slice_cache: dict = {}
        self._worker = None
        self._gdb_only = True
        self._syncing = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 8, 28)
        v.setSpacing(8)

        self.card = NextDrawCard()
        self.card.model_changed.connect(self._on_card_model)
        self._card_data = None
        self._card_model = "bayes"
        v.addWidget(self.card)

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
            self._fill_chart(self._bundle)

    def _on_selector(self):
        if self._syncing:
            return
        sender = self.sender()
        self._syncing = True
        try:
            if sender is self.wd_box and self.kind == "mn":
                self._rebuild_station_box()
            elif self.kind == "mn" and hasattr(self, "st_box") and sender is self.st_box:
                self._rebuild_weekday_box()
        finally:
            self._syncing = False
        self._refresh_from_selection()

    def ensure_computed(self):
        if self._source is None and (self._worker is None or not self._worker.isRunning()):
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

    def _available_weekdays(self) -> list[int]:
        if self.kind == "mega":
            dates = self._source.dates if self._source is not None else []
            return list(mega_weekdays_from_dates(dates))
        st = self.st_box.currentData() if hasattr(self, "st_box") else None
        if st and self._sched is not None:
            return list(self._sched.weekdays_for(st))
        if self._sched is not None:
            return list(self._sched.all_weekdays())
        return list(range(7))

    def _default_weekday(self) -> int | None:
        avail = self._available_weekdays()
        if self._source and self._source.dates:
            from datetime import date as _date
            w = _date.fromisoformat(self._source.dates[-1]).weekday()
            if w in avail:
                return w
        return avail[0] if avail else None

    def _fill_selector_boxes(self):
        self._syncing = True
        self.wd_box.blockSignals(True)
        if self.kind == "mn" and hasattr(self, "st_box"):
            self.st_box.blockSignals(True)
            # tạm để pool để danh sách thứ đủ 7 ngày
            self.st_box.clear()
            self.st_box.addItem("Tất cả đài", None)
        wds = self._available_weekdays()
        self.wd_box.clear()
        for w in wds:
            self.wd_box.addItem(WEEKDAY_VI[w], w)
        default = self._default_weekday()
        if default in wds:
            self.wd_box.setCurrentIndex(wds.index(default))
        self.wd_box.blockSignals(False)
        if self.kind == "mn" and hasattr(self, "st_box"):
            self.st_box.blockSignals(False)
            self._rebuild_station_box(prefer=None, default_pool=True)
        self._syncing = False

    def _rebuild_weekday_box(self):
        """Khi chọn một đài: chỉ còn các thứ đài đó quay (HCMC: Thứ 2 và Thứ 7)."""
        if self.kind == "mega":
            return
        avail = self._available_weekdays()
        prev = self.wd_box.currentData()
        self.wd_box.blockSignals(True)
        self.wd_box.clear()
        for w in avail:
            self.wd_box.addItem(WEEKDAY_VI[w], w)
        if prev in avail:
            self.wd_box.setCurrentIndex(avail.index(prev))
        elif avail:
            self.wd_box.setCurrentIndex(0)
        self.wd_box.blockSignals(False)
        # thứ có thể đổi: chỉnh lại danh sách đài cho khớp
        if prev not in avail:
            self._rebuild_station_box()

    def _stations_for_weekday(self, wd: int | None) -> list[str]:
        if self._sched is not None and wd is not None:
            return list(self._sched.stations_on(wd))
        if self._gdb6_sample is not None and wd is not None:
            # dự phòng nếu lịch DB chưa tải: mẫu GDB 6 chữ số
            return sorted(self._gdb6_sample.stations_on_weekday(wd), key=lambda c: CODE_TO_NAME.get(c, c))
        return []

    def _rebuild_station_box(self, prefer=None, default_pool: bool = False):
        if self.kind != "mn" or not hasattr(self, "st_box"):
            return
        wd = self.wd_box.currentData()
        prev = self.st_box.currentData() if prefer is None else prefer
        codes = self._stations_for_weekday(wd)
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

    def _selection_label(self) -> str:
        wd = self.wd_box.currentData()
        st = self.st_box.currentData() if hasattr(self, "st_box") else None
        if self.kind == "mega":
            return WEEKDAY_VI[wd] if wd is not None else "mọi thứ (Tư/Sáu/CN)"
        if st:
            name = CODE_TO_NAME.get(st, st)
            return f"{name} · {WEEKDAY_VI[wd]}" if wd is not None else name
        if wd is not None:
            return f"Tất cả đài ngày {WEEKDAY_VI[wd]}"
        return "mọi thứ, mọi đài"

    def _allowed_stations(self):
        if self.kind != "mn" or self._sched is None:
            return None
        st = self.st_box.currentData() if hasattr(self, "st_box") else None
        if st:
            return None
        wd = self.wd_box.currentData()
        if wd is None:
            return None
        return self._sched.stations_on(wd)

    def _apply_selection(self) -> PredictBundle | None:
        if self._source is None:
            return None
        wd = self.wd_box.currentData()
        st = self.st_box.currentData() if hasattr(self, "st_box") else None
        allowed = self._allowed_stations()
        key = (wd, st, tuple(allowed) if allowed is not None else None)
        if key not in self._slice_cache:
            self._slice_cache[key] = bundle_for_slice(
                self._source,
                weekday=wd,
                station=st,
                allowed_stations=allowed,
                filter_label=self._selection_label(),
            )
        return self._slice_cache[key]

    def _refresh_from_selection(self):
        shown = self._apply_selection()
        if shown is None:
            self._fill_gdb6()
            return
        self._bundle = shown
        self.head.setText(shown.title)
        total = self._source.n_total if self._source else shown.n_history
        self.sub.setText(
            f"{shown.n_history:,} kỳ/lượt trong bộ lọc «{shown.filter_label or self._selection_label()}»".replace(",", ".")
            + (f" (tổng {total:,} lượt). ".replace(",", ".") if total != shown.n_history else ". ")
            + "Xác suất và backtest (chu kỳ, theo thứ, theo đài, GDB 6 chữ số) đều dùng cùng bộ lọc Thứ / Đài."
        )
        self._fill_chart(shown)
        self._fill_picks(shown)
        self._fill_backtest(shown)
        self.model.set_bundle(shown, sort_key=self.model_box.currentData() or "bayes")
        self._fill_gdb6()

    def _on_card_model(self, key: str):
        self._card_model = key
        self._fill_card()

    def _fill_card(self):
        c = self._card_data
        if c is None:
            self.card.set_empty("Mega 6/45" if self.kind == "mega" else "Miền Nam", "Chưa có dữ liệu.")
            return
        if isinstance(c, str):
            self.card.set_empty("Mega 6/45" if self.kind == "mega" else "Miền Nam", "Không tính được thẻ dự đoán: " + c)
            return
        key = self._card_model if self._card_model in c.picks else c.default
        self.card.set_models([(k, c.labels[k]) for k in c.picks], key)
        saved = "Đã lưu vào «Lịch sử dự đoán» (giữ bản đầu tiên cho kỳ này)."
        if c.game == "mega":
            target = (f"Kỳ {c.target_id}  ·  {vn_date(c.target_date)}  ·  {c.target_time}   "
                      f"(sau kỳ {c.extra['after_id']} ngày {vn_date(c.extra['after_date'])})")
            groups = [("6 số", c.picks[key], "ball")]
            model_line = f"Mô hình: {c.labels[key]} · toàn bộ {c.extra['n']:,} kỳ (không lọc thứ). ".replace(",", ".") + saved
            honest = c.honest[key]
        else:
            target = f"Ngày quay {vn_date(c.target_date)}  ·  {c.target_note}"
            groups = [("Lô 2 số GĐB\n(10 số)", c.picks[key][:5], "ball"), ("", c.picks[key][5:], "ball")]
            g6 = c.extra.get("gdb6")
            honest = c.honest[key]
            if g6:
                groups.append(("GĐB 6 chữ số", [g6["number"]], "ball-bonus"))
                honest += " GĐB 6 chữ số: " + g6["line"]
            model_line = (f"Lô 2 số: {c.labels[key]} · lọc theo các đài quay ngày đó. "
                          f"GĐB 6 chữ số: chữ số phổ biến nhất từng hàng. " + saved)
        self.card.set_content("Mega 6/45" if c.game == "mega" else "Miền Nam — xổ số kiến thiết",
                              target, groups, model_line, honest)

    def _on_ok(self, result):
        card = None
        if isinstance(result, tuple) and len(result) == 4:
            source, gdb6, sched, card = result
        elif isinstance(result, tuple) and len(result) == 3:
            source, gdb6, sched = result
        elif isinstance(result, tuple) and len(result) == 2:
            source, gdb6 = result
            sched = None
        else:
            source, gdb6, sched = result, None, None
        self.btn_run.setEnabled(True)
        self._card_data = card
        self._fill_card()
        self._source = source
        self._gdb6_sample = gdb6
        self._sched = sched
        self._slice_cache = {}
        self._worker = None
        self._fill_selector_boxes()
        self._refresh_from_selection()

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
        allowed = self._allowed_stations() if st is None else None
        self.gdb6.set_view(
            make_view(
                sample,
                weekday=wd,
                station=st,
                station_name=name,
                allowed_stations=allowed,
            )
        )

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

        filt = bundle.filter_label
        lines = [
            "Walk-forward vs ngẫu nhiên (p nhị thức một phía, H1: tỉ lệ trúng > ngẫu nhiên). "
            "p < 0,05 chỉ là tín hiệu trên mẫu quá khứ, không phải công cụ bắt số. "
            "Đã chạy nhiều mô hình trên cùng dữ liệu; một p nhỏ có thể gặp do kiểm định lặp. "
            "Hiệu ứng (nếu có) cần xem cả độ lệch phần trăm, không chỉ p."
        ]
        if filt:
            lines.append(f"Bộ lọc hiện tại (cùng ô Thứ / Đài, gồm chu kỳ · theo thứ · theo đài): {filt}.")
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
