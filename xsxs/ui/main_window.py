"""Cửa sổ chính — nền sáng, đơn giản, tiếng Việt, theo mockup đã duyệt."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from xsxs import APPNAME, VERSION
from xsxs.db import all_draws, connect, first_last, insert_draw
from xsxs.paths import runtime_db_path, user_data_dir
from xsxs.stats_mega import build_mega_stats, format_vn
from xsxs.ui.chart import FrequencyChart
from xsxs.ui.mien_nam import MienNamPage
from xsxs.ui.software_update import SoftwareUpdateController
from xsxs.ui.styles import STYLE
from xsxs.ui.oracle import OraclePage
from xsxs.games import GAME_ORDER, GAMES
from xsxs.ui.history import PredictionHistoryView
from xsxs.ui.predict import PredictPage
from xsxs.ui.scrollpage import wrap_page_scroll
from xsxs.ui.update_notice import UpdateNotice, UpdateToast
from xsxs.updater import update_all, update_to_today
from xsxs.validate import ValidationError, date_iso_to_vn, parse_manual_lines


DISCLAIMER = (
    "Xổ số được thiết kế ngẫu nhiên. Thống kê chỉ mô tả các kỳ đã quay, "
    "không cho thấy khả năng dự đoán kết quả kỳ tới."
)


class DrawTableModel(QAbstractTableModel):
    HEADERS = ["Kỳ", "Ngày", "6 số", "Nguồn"]

    def __init__(self, rows=None):
        super().__init__()
        self._rows = rows or []

    def set_rows(self, rows):
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 4

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or role not in (Qt.DisplayRole, Qt.TextAlignmentRole):
            return None
        r = self._rows[index.row()]
        col = index.column()
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        if col == 0:
            return r["draw_id"]
        if col == 1:
            return date_iso_to_vn(r["draw_date"])
        if col == 2:
            return "  ".join(f"{r[k]:02d}" for k in ("n1", "n2", "n3", "n4", "n5", "n6"))
        if col == 3:
            return _short_source(r["source"])
        return None


def _short_source(src: str) -> str:
    mapping = {
        "ketquadientoan.com": "ketquadientoan",
        "github:vietvudanh/vietlott-data": "github",
        "vietlott.vn": "vietlott.vn",
        "manual": "nhập tay",
    }
    return mapping.get(src, src)


class UpdateWorker(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, db_path: str):
        super().__init__()
        self.db_path = db_path

    def run(self):
        try:
            conn = connect(self.db_path)
            try:
                result = update_all(conn)
            finally:
                conn.close()
            self.finished_ok.emit(result)
        except Exception as e:
            self.failed.emit(str(e))


class UpdateTodayWorker(QThread):
    finished_ok = Signal(dict)
    failed = Signal(str)
    progress = Signal(int, int, str)

    def __init__(self, db_path: str):
        super().__init__()
        self.db_path = db_path

    def run(self):
        try:
            conn = connect(self.db_path)
            try:
                def prog(done, total, msg):
                    self.progress.emit(int(done or 0), int(total or 0), str(msg or ""))

                result = update_to_today(conn, progress=prog)
            finally:
                conn.close()
            self.finished_ok.emit(result)
        except Exception as e:
            self.failed.emit(str(e))


class MainWindow(QMainWindow):
    def __init__(self, db_path=None):
        super().__init__()
        self.setWindowTitle(f"{APPNAME}  ·  phiên bản {VERSION}")
        self.resize(1280, 900)
        self.setStyleSheet(STYLE)
        self.sw_upd = SoftwareUpdateController(self)
        self._build_menu()
        self.db_path = str(db_path or runtime_db_path())
        self._worker = None
        self._range = None  # None = toàn bộ

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 8, 16, 10)
        layout.setSpacing(6)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(8)
        self.status = QLabel("Đang tải dữ liệu…")
        self.status.setObjectName("status-line")
        self.status.setWordWrap(False)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.status.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.status.setMinimumWidth(80)
        self._status_full = "Đang tải dữ liệu…"
        self.update_notice = UpdateNotice()
        self._controls = self._build_controls()
        status_row.addWidget(self.status, 1)
        status_row.addWidget(self.update_notice, 0)
        status_row.addWidget(self._controls, 0)
        layout.addLayout(status_row)

        self.stack = QStackedWidget()
        self.tabs = QTabWidget()
        self.tabs.setObjectName("main-tabs")
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._tab_placeholder(
            "Kiểm định ngẫu nhiên",
            "Chi-bình phương, runs test, tự tương quan.",
            "Sẽ có ở bước sau.",
        ), "Kiểm định ngẫu nhiên")
        self.tabs.addTab(self._tab_stats(), "Thống kê mẫu hình")
        self.predict_page = PredictPage(self.db_path, kind="mega", parent=self)
        self.tabs.addTab(self.predict_page, "Mô hình dự đoán")
        self.tabs.addTab(self._tab_placeholder(
            "Backtest",
            "Walk-forward so với chọn ngẫu nhiên, kèm kiểm định ý nghĩa.",
            "Sẽ có ở bước sau.",
        ), "Backtest")
        self.tabs.addTab(self._tab_data(), "Dữ liệu")
        self.oracle_page = OraclePage(self.db_path, kind="mega", parent=self)
        self.tabs.addTab(self.oracle_page, "Gieo quẻ / Rút bài")
        self.mega_history = PredictionHistoryView(self.db_path, default_game="mega", parent=self)
        self.tabs.addTab(self.mega_history, "Lịch sử dự đoán")
        from xsxs.ui.stock_page import TAB_TITLE, StockModelPage

        self.mega_stock = StockModelPage(self.db_path, "mega", parent=self)
        self.mega_stock.computed.connect(lambda _k: self.mega_history.reload())
        self.tabs.addTab(self.mega_stock, TAB_TITLE)
        self.tabs.setCurrentIndex(1)
        self.tabs.currentChanged.connect(self._on_mega_tab)

        self.mn_page = MienNamPage(self.db_path, self)
        self.mn_page.setObjectName("main-tabs")
        self.mn_page.setDocumentMode(True)
        self.stack.addWidget(self.tabs)
        self.stack.addWidget(self.mn_page)
        self.vl_pages: dict = {}
        layout.addWidget(self.stack, 1)
        self._toast = UpdateToast(root)

        warn = QFrame()
        warn.setObjectName("warn")
        wl = QHBoxLayout(warn)
        wl.setContentsMargins(0, 0, 0, 0)
        wlab = QLabel(DISCLAIMER)
        wlab.setWordWrap(True)
        wl.addWidget(wlab)
        layout.addWidget(warn)

        self.reload()

    def _build_controls(self) -> QWidget:
        """Bộ chọn trò và hai nút cập nhật — cùng hàng với dòng trạng thái, để hàng tab đủ rộng."""
        w = QWidget()
        w.setObjectName("header-controls")
        controls = QHBoxLayout(w)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        self.game = QComboBox()
        self.game.addItems(["Mega 6/45", "Miền Nam"] + [GAMES[g].name for g in GAME_ORDER])
        self.game.setMinimumWidth(150)
        self.game.setFixedHeight(32)
        self.game.currentIndexChanged.connect(self._on_game)
        self.btn_update = QPushButton("Cập nhật dữ liệu")
        self.btn_update.setFixedHeight(32)
        self.btn_update.clicked.connect(self.start_update)
        self.btn_update_today = QPushButton("Cập nhật dữ liệu đến hôm nay")
        self.btn_update_today.setObjectName("update")
        self.btn_update_today.setFixedHeight(32)
        self.btn_update_today.clicked.connect(self.start_update_today)
        controls.addWidget(self.game)
        controls.addWidget(self.btn_update)
        controls.addWidget(self.btn_update_today)
        return w

    def _set_status(self, text: str) -> None:
        self._status_full = text or ""
        self._elide_status()

    def _elide_status(self) -> None:
        if not hasattr(self, "status"):
            return
        raw = getattr(self, "_status_full", "") or ""
        w = max(0, self.status.width() - 4)
        if w <= 8:
            self.status.setText(raw)
            self.status.setToolTip("")
            return
        elided = self.status.fontMetrics().elidedText(raw, Qt.ElideRight, w)
        self.status.setText(elided)
        self.status.setToolTip(raw if elided != raw else "")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide_status()

    def _build_menu(self):
        bar = self.menuBar()
        m = bar.addMenu("Ứng dụng")
        a_check = QAction("Kiểm tra cập nhật", self)
        a_check.triggered.connect(lambda: self.sw_upd.check(silent=False))
        a_file = QAction("Cập nhật từ file…", self)
        a_file.triggered.connect(self.sw_upd.update_from_file)
        a_set = QAction("Cài đặt cập nhật…", self)
        a_set.triggered.connect(self.sw_upd.show_settings)
        a_about = QAction("Giới thiệu / Phiên bản", self)
        a_about.triggered.connect(self.sw_upd.show_about)
        m.addAction(a_check)
        m.addAction(a_file)
        m.addAction(a_set)
        m.addSeparator()
        m.addAction(a_about)

    def set_software_status(self, text: str):
        sb = self.statusBar()
        sb.showMessage(text, 20000)

    def _stat_card(self, kicker: str) -> tuple[QFrame, QLabel, QLabel]:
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

    def _mini_table(self, headers: list[str]) -> QTableWidget:
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tbl.setSelectionMode(QAbstractItemView.NoSelection)
        tbl.setShowGrid(True)
        tbl.setAlternatingRowColors(True)
        tbl.horizontalHeader().setStretchLastSection(True)
        tbl.verticalHeader().setDefaultSectionSize(24)
        tbl.setMinimumHeight(32 + 24 * 8)
        return tbl

    def _tab_stats(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 8)
        v.setSpacing(10)

        self.stats_honesty = QLabel(DISCLAIMER)
        self.stats_honesty.setObjectName("subtitle")
        self.stats_honesty.setWordWrap(True)
        v.addWidget(self.stats_honesty)

        self.chi_sentence = QLabel("")
        self.chi_sentence.setObjectName("chi-sentence")
        self.chi_sentence.setWordWrap(True)
        v.addWidget(self.chi_sentence)

        top = QHBoxLayout()
        self.stats_head = QLabel("Tần suất 45 số")
        self.stats_head.setStyleSheet("font-weight: 600; font-size: 14px;")
        top.addWidget(self.stats_head, 1)
        self.range_group = QButtonGroup(self)
        for label, val in (("Toàn bộ", None), ("100 kỳ", 100), ("500 kỳ", 500)):
            rb = QRadioButton(label)
            if val is None:
                rb.setChecked(True)
            self.range_group.addButton(rb)
            rb.toggled.connect(lambda checked, value=val: checked and self._set_range(value))
            top.addWidget(rb)
        top.addSpacing(8)
        top.addWidget(QLabel("Sắp xếp:"))
        self.sort_box = QComboBox()
        self.sort_box.addItem("Theo số 01–45", "number")
        self.sort_box.addItem("Theo tần suất (cao → thấp)", "freq")
        self.sort_box.setFixedHeight(28)
        self.sort_box.currentIndexChanged.connect(self._set_sort)
        top.addWidget(self.sort_box)
        v.addLayout(top)

        self.stats_sub = QLabel("")
        self.stats_sub.setObjectName("subtitle")
        self.stats_sub.setWordWrap(True)
        v.addWidget(self.stats_sub)

        self.card_grid = QGridLayout()
        self.card_grid.setSpacing(8)
        self._card_most, self.card_most_v, self.card_most_d = self._stat_card("Nhiều nhất")
        self._card_least, self.card_least_v, self.card_least_d = self._stat_card("Ít nhất")
        self._card_latest, self.card_latest_v, self.card_latest_d = self._stat_card("Kỳ mới nhất")
        self._card_gap, self.card_gap_v, self.card_gap_d = self._stat_card("Vắng lâu nhất")
        self._card_hot, self.card_hot_v, self.card_hot_d = self._stat_card("Nóng nhất 100 kỳ gần")
        self._card_cold, self.card_cold_v, self.card_cold_d = self._stat_card("Lạnh nhất 100 kỳ gần")
        for i, c in enumerate(
            (self._card_most, self._card_least, self._card_latest, self._card_gap, self._card_hot, self._card_cold)
        ):
            self.card_grid.addWidget(c, i // 3, i % 3)
        v.addLayout(self.card_grid)

        chart_card = QFrame()
        chart_card.setObjectName("card")
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(12, 8, 12, 8)
        self.chart = FrequencyChart()
        self.chart.set_color_mode("expected")
        self.chart.setMinimumHeight(360)
        cl.addWidget(self.chart)
        v.addWidget(chart_card, 0)
        self.chart_legend = QLabel(
            "Trục đứng bắt đầu từ 0. Đường nét đứt: kỳ vọng nếu mọi số xuất hiện như nhau. "
            "Màu cam: cao hơn kỳ vọng đều. Xanh xám: thấp hơn kỳ vọng. "
            "Xanh đậm: sát mức đều."
        )
        self.chart_legend.setObjectName("subtitle")
        self.chart_legend.setWordWrap(True)
        v.addWidget(self.chart_legend)

        gap_h = QLabel("Kỳ chưa về")
        gap_h.setStyleSheet("font-weight: 600; font-size: 14px;")
        v.addWidget(gap_h)
        self.gap_intro = QLabel("")
        self.gap_intro.setObjectName("subtitle")
        self.gap_intro.setWordWrap(True)
        v.addWidget(self.gap_intro)
        self.gap_table = self._mini_table(["Số", "Kỳ chưa về", "Lần cuối"])
        self.gap_table.setColumnWidth(0, 70)
        self.gap_table.setColumnWidth(1, 110)
        v.addWidget(self.gap_table)

        combo_row = QHBoxLayout()
        left = QVBoxLayout()
        ph = QLabel("Cặp xuất hiện nhiều nhất")
        ph.setStyleSheet("font-weight: 600; font-size: 14px;")
        left.addWidget(ph)
        self.pair_table = self._mini_table(["Cặp", "Số kỳ"])
        left.addWidget(self.pair_table)
        right = QVBoxLayout()
        th = QLabel("Bộ ba xuất hiện nhiều nhất")
        th.setStyleSheet("font-weight: 600; font-size: 14px;")
        right.addWidget(th)
        self.triple_table = self._mini_table(["Bộ ba", "Số kỳ"])
        right.addWidget(self.triple_table)
        combo_row.addLayout(left, 1)
        combo_row.addLayout(right, 1)
        v.addLayout(combo_row)
        return wrap_page_scroll(w)

    def _tab_data(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        self.data_head = QLabel("Dữ liệu đã lưu (Mega 6/45)")
        self.data_head.setStyleSheet("font-weight: 600; font-size: 14px;")
        v.addWidget(self.data_head)
        self.model = DrawTableModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(True)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setColumnWidth(0, 90)
        self.table.setColumnWidth(1, 120)
        self.table.setColumnWidth(3, 160)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setMinimumHeight(32 + 28 * 12)
        v.addWidget(self.table, 0)

        paste_l = QLabel("Nhập / dán tay khi nguồn lỗi (một hoặc nhiều dòng). Kỳ đã có sẽ không bị ghi đè.")
        paste_l.setObjectName("subtitle")
        v.addWidget(paste_l)
        self.paste = QPlainTextEdit()
        self.paste.setPlaceholderText("Ví dụ:\n01594, 27/11/2026, 1, 2, 3, 4, 5, 6\n01595 29/11/2026 08 11 19 22 30 41")
        self.paste.setFixedHeight(72)
        v.addWidget(self.paste)
        row = QHBoxLayout()
        hint = QLabel("Mỗi dòng: số kỳ, ngày (dd/mm/yyyy), 6 số khác nhau từ 1 đến 45.")
        hint.setObjectName("subtitle")
        row.addWidget(hint, 1)
        self.btn_add = QPushButton("Thêm kỳ")
        self.btn_add.clicked.connect(self.add_manual)
        row.addWidget(self.btn_add)
        v.addLayout(row)
        return wrap_page_scroll(w)

    def _tab_placeholder(self, title, lead, note):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 16, 0, 0)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(24, 28, 24, 28)
        h = QLabel(title)
        h.setStyleSheet("font-size: 16px; font-weight: 600;")
        a = QLabel(lead)
        a.setWordWrap(True)
        b = QLabel(note)
        b.setObjectName("subtitle")
        b.setWordWrap(True)
        cl.addWidget(h)
        cl.addWidget(a)
        cl.addWidget(b)
        cl.addStretch()
        v.addWidget(card)
        v.addStretch()
        return w

    def vl_page(self, game: str):
        """Trang trò Vietlott khác — tạo khi mở lần đầu để khởi động nhanh."""
        page = self.vl_pages.get(game)
        if page is None:
            from xsxs.ui.vl_game import VietlottGamePage

            page = VietlottGamePage(self.db_path, game, self)
            self.vl_pages[game] = page
            self.stack.addWidget(page)
        return page

    def current_vl_game(self) -> str | None:
        idx = self.game.currentIndex() if getattr(self, "game", None) is not None else 0
        if idx >= 2 and idx - 2 < len(GAME_ORDER):
            return GAME_ORDER[idx - 2]
        return None

    def _on_game(self, idx: int):
        g = self.current_vl_game()
        if g:
            self.stack.setCurrentWidget(self.vl_page(g))
        else:
            self.stack.setCurrentIndex(1 if idx == 1 else 0)
        self._refresh_header()

    def _set_range(self, value):
        self._range = value
        self._refresh_chart()

    def _conn(self):
        return connect(self.db_path)

    def reload(self):
        conn = self._conn()
        try:
            rows = all_draws(conn, newest_first=True)
            first, last = first_last(conn)
            n = len(rows)
            self.model.set_rows(rows)
            if last:
                nums = "-".join(f"{last[k]:02d}" for k in ("n1", "n2", "n3", "n4", "n5", "n6"))
                self._mega_status = (
                    f"{n:,}".replace(",", ".")
                    + f" kỳ đã lưu   ·   mới nhất {date_iso_to_vn(last['draw_date'])}   ·   "
                    f"kỳ {last['draw_id']}   ·   số: {nums}"
                )
                self._set_status(self._mega_status)
                span = ""
                if first:
                    span = f"{date_iso_to_vn(first['draw_date'])} → {date_iso_to_vn(last['draw_date'])}"
                self.stats_sub.setText(
                    f"Mega 6/45, {n:,} kỳ ({span}). ".replace(",", ".")
                    + "Nguồn lịch sử: ketquadientoan.com (00001–00197) và GitHub vietvudanh (00198 trở đi)."
                )
                self.data_head.setText(
                    f"Dữ liệu đã lưu (Mega 6/45) — {n:,} kỳ, mới nhất {date_iso_to_vn(last['draw_date'])}".replace(",", ".")
                )
            else:
                self._mega_status = "Chưa có dữ liệu. Bấm Cập nhật hoặc nhập tay."
                self._set_status(self._mega_status)
                self.stats_sub.setText(f"CSDL: {self.db_path}")
            self._refresh_chart(conn)
        finally:
            conn.close()
        if hasattr(self, "mn_page"):
            self.mn_page.reload()
        for page in getattr(self, "vl_pages", {}).values():
            page.reload()
        if hasattr(self, "mega_history"):
            self.mega_history.reload()
        if hasattr(self, "mega_stock"):
            self.mega_stock.reload()
        self._refresh_header()

    def _refresh_header(self):
        g = self.current_vl_game()
        if g and g in getattr(self, "vl_pages", {}):
            self._set_status(self.vl_pages[g].header_status())
            return
        if getattr(self, "game", None) is not None and self.game.currentIndex() == 1 and hasattr(self, "mn_page"):
            self._set_status(self.mn_page.header_status())
            return
        # Mega: dùng lại số liệu vừa reload (không truy vấn lại nếu có _mega_status)
        if getattr(self, "_mega_status", None):
            self._set_status(self._mega_status)

    def _set_sort(self, _idx=None):
        if hasattr(self, "chart"):
            mode = self.sort_box.currentData() if hasattr(self, "sort_box") else "number"
            self.chart.set_sort_mode(mode or "number")

    def _fill_combo_table(self, table: QTableWidget, rows) -> None:
        table.setRowCount(len(rows))
        for i, (comb, cnt) in enumerate(rows):
            label = "–".join(f"{n:02d}" for n in comb)
            a = QTableWidgetItem(label)
            a.setTextAlignment(Qt.AlignCenter)
            b = QTableWidgetItem(f"{cnt:,}".replace(",", "."))
            b.setTextAlignment(Qt.AlignCenter)
            table.setItem(i, 0, a)
            table.setItem(i, 1, b)

    def _card_freq(self, value_lbl: QLabel, detail_lbl: QLabel, info, expected, kicker_extra=""):
        if not info or not info.get("number"):
            value_lbl.setText("—")
            detail_lbl.setText("")
            return
        n = info["number"]
        tied = info.get("tied") or [n]
        if len(tied) > 1:
            nums = ", ".join(f"{x:02d}" for x in tied[:6])
            if len(tied) > 6:
                nums += "…"
            value_lbl.setText(nums)
        else:
            value_lbl.setText(f"{n:02d}")
        delta = info["delta"]
        sign = "+" if delta >= 0 else "−"
        detail_lbl.setText(
            f"{info['count']} lần · {sign}{format_vn(abs(delta), 1)} so với kỳ vọng {format_vn(expected, 1)}"
        )

    def _refresh_chart(self, conn=None):
        own = conn is None
        if own:
            conn = self._conn()
        try:
            st = build_mega_stats(conn, last_n=self._range)
            self.chart.set_data(st["counts"], st["n"])
            self.chart.set_color_mode("expected")
            self._set_sort()
            label = "toàn bộ lịch sử" if not self._range else f"{st['n']} kỳ gần nhất"
            self.stats_head.setText(f"Tần suất 45 số — {label}")
            first, last = st["first"], st["last"]
            if last:
                span = ""
                if first:
                    span = f"{date_iso_to_vn(first['draw_date'])} → {date_iso_to_vn(last['draw_date'])}"
                exp = format_vn(st["expected"], 1)
                mn, mx = (min(st["counts"]) if st["counts"] else 0), (max(st["counts"]) if st["counts"] else 0)
                self.stats_sub.setText(
                    f"{st['n']:,} kỳ".replace(",", ".")
                    + (f" · {span}" if span else "")
                    + f" · kỳ vọng đều {exp} · thấp nhất {mn} · cao nhất {mx}."
                )
                self.chi_sentence.setText(st["chi"]["sentence"])
                self._card_freq(self.card_most_v, self.card_most_d, st["most"], st["expected"])
                self._card_freq(self.card_least_v, self.card_least_d, st["least"], st["expected"])
                nums = "  ".join(f"{x:02d}" for x in st["latest_numbers"])
                self.card_latest_v.setText(nums or "—")
                self.card_latest_d.setText(
                    f"Kỳ {last['draw_id']} · {date_iso_to_vn(last['draw_date'])}"
                )
                if st["gaps"]:
                    top = st["gaps"][0]
                    more = [g for g in st["gaps"] if g["gap"] == top["gap"]]
                    if len(more) > 1:
                        self.card_gap_v.setText(", ".join(f"{g['number']:02d}" for g in more[:4]) + ("…" if len(more) > 4 else ""))
                    else:
                        self.card_gap_v.setText(f"{top['number']:02d}")
                    last_s = (
                        f"lần cuối {date_iso_to_vn(top['last_date'])} (kỳ {top['last_id']})"
                        if top.get("last_date")
                        else "chưa từng về trong dữ liệu đang xét"
                    )
                    self.card_gap_d.setText(f"{top['gap']} kỳ chưa về · {last_s}")
                if st.get("hot100"):
                    self._card_freq(self.card_hot_v, self.card_hot_d, st["hot100"], st["expected100"])
                    self._card_freq(self.card_cold_v, self.card_cold_d, st["cold100"], st["expected100"])
                self.gap_intro.setText(
                    "Số kỳ liên tiếp (kể từ kỳ mới nhất) mà con số chưa xuất hiện. 0 = vừa về ở kỳ gần nhất."
                )
                show_gaps = st["gaps"][:12]
                self.gap_table.setRowCount(len(show_gaps))
                for i, g in enumerate(show_gaps):
                    a = QTableWidgetItem(f"{g['number']:02d}")
                    a.setTextAlignment(Qt.AlignCenter)
                    b = QTableWidgetItem(str(g["gap"]))
                    b.setTextAlignment(Qt.AlignCenter)
                    last_txt = (
                        f"{date_iso_to_vn(g['last_date'])} · kỳ {g['last_id']}"
                        if g.get("last_date")
                        else "—"
                    )
                    c = QTableWidgetItem(last_txt)
                    c.setTextAlignment(Qt.AlignCenter)
                    self.gap_table.setItem(i, 0, a)
                    self.gap_table.setItem(i, 1, b)
                    self.gap_table.setItem(i, 2, c)
                self._fill_combo_table(self.pair_table, st["pairs"])
                self._fill_combo_table(self.triple_table, st["triples"])
            else:
                self.chi_sentence.setText("")
                self.stats_sub.setText(f"CSDL: {self.db_path}")
        finally:
            if own:
                conn.close()

    def _notice_level(self, result: dict) -> str:
        if result.get("all_failed"):
            return "error"
        for r in result.get("reports") or []:
            if not r.get("ok"):
                return "warn"
        return "ok"

    def _show_update_result(self, result: dict, title: str = "Cập nhật dữ liệu") -> None:
        short = result.get("short") or result.get("message") or "Đã xong."
        details = result.get("details") or result.get("message") or short
        level = self._notice_level(result)
        if hasattr(self, "update_notice"):
            self.update_notice.set_report(short, details, level)
        silent = getattr(self, "_silent_update", False)
        if result.get("all_failed"):
            if not silent:
                QMessageBox.warning(self, title, details)
            return
        if not silent and hasattr(self, "_toast"):
            self._toast.popup(short)

    def start_update(self, silent: bool = False):
        if self._worker and self._worker.isRunning():
            return
        self.btn_update.setEnabled(False)
        self.btn_update.setText("Đang cập nhật…")
        if hasattr(self, "btn_update_today"):
            self.btn_update_today.setEnabled(False)
        if not silent:
            self._set_status("Đang cập nhật dữ liệu (chạy nền)…")
        self._silent_update = bool(silent)
        self._worker = UpdateWorker(self.db_path)
        self._worker.finished_ok.connect(self._on_update_ok)
        self._worker.failed.connect(self._on_update_fail)
        self._worker.start()

    def _on_update_ok(self, result: dict):
        self.btn_update.setEnabled(True)
        self.btn_update.setText("Cập nhật dữ liệu")
        if hasattr(self, "btn_update_today"):
            self.btn_update_today.setEnabled(True)
        self.reload()
        self._show_update_result(result, title="Cập nhật dữ liệu")
        self._worker = None

    def _on_update_fail(self, err: str):
        self.btn_update.setEnabled(True)
        self.btn_update.setText("Cập nhật dữ liệu")
        if hasattr(self, "btn_update_today"):
            self.btn_update_today.setEnabled(True)
        self.reload()
        msg = f"Cập nhật gặp lỗi, vẫn dùng dữ liệu cũ. {err}"
        self._show_update_result(
            {"short": "Cập nhật không thành công", "details": msg, "all_failed": True},
            title="Cập nhật dữ liệu",
        )
        self._worker = None


    def _set_update_buttons(self, enabled: bool, today_text=None, upd_text=None):
        self.btn_update.setEnabled(enabled)
        self.btn_update_today.setEnabled(enabled)
        if upd_text is not None:
            self.btn_update.setText(upd_text)
        if today_text is not None:
            self.btn_update_today.setText(today_text)

    def _on_mega_tab(self, idx: int):
        if idx == 2 and hasattr(self, "predict_page"):
            self.predict_page.ensure_computed()
        if idx == 5 and hasattr(self, "oracle_page"):
            self.oracle_page.ensure_backtest()
        if idx == 6 and hasattr(self, "mega_history"):
            self.mega_history.reload()
        if idx == 7 and hasattr(self, "mega_stock"):
            self.mega_stock.ensure_computed()

    def start_update_today(self):
        if self._worker and self._worker.isRunning():
            return
        self._set_update_buttons(False, today_text="Đang kiểm tra…", upd_text="Cập nhật dữ liệu")
        self._set_status("Đang kiểm tra dữ liệu còn thiếu đến hôm nay…")
        self._silent_update = False
        self._today_mode = True
        self._worker = UpdateTodayWorker(self.db_path)
        self._worker.progress.connect(self._on_today_progress)
        self._worker.finished_ok.connect(self._on_today_ok)
        self._worker.failed.connect(self._on_today_fail)
        self._worker.start()

    def _on_today_progress(self, done, total, msg):
        if total:
            self._set_status(f"{msg}  ({done}/{total})")
        else:
            self._set_status(msg or "Đang cập nhật…")

    def _on_today_ok(self, result: dict):
        self._set_update_buttons(True, today_text="Cập nhật dữ liệu đến hôm nay")
        self.reload()
        if hasattr(self, "predict_page"):
            self.predict_page._bundle = None
        short = result.get("short") or result.get("message") or "Đã xong."
        details = result.get("details") or result.get("message") or short
        errs = result.get("errors") or []
        if errs:
            details = details + "\n" + " | ".join(errs[:5])
        all_failed = bool(result.get("all_failed")) or (
            not result.get("complete", True) and not result.get("inserted") and bool(errs)
        )
        self._show_update_result(
            {"short": short, "details": details, "all_failed": all_failed, "reports": result.get("reports")},
            title="Cập nhật dữ liệu đến hôm nay",
        )
        self._worker = None

    def _on_today_fail(self, err: str):
        self._set_update_buttons(True, today_text="Cập nhật dữ liệu đến hôm nay")
        self.reload()
        msg = f"Không hoàn tất cập nhật đến hôm nay. {err}"
        self._show_update_result(
            {"short": "Cập nhật không thành công", "details": msg, "all_failed": True},
            title="Cập nhật dữ liệu đến hôm nay",
        )
        self._worker = None

    def add_manual(self):
        text = self.paste.toPlainText()
        try:
            rows = parse_manual_lines(text)
        except ValidationError as e:
            QMessageBox.warning(self, "Dữ liệu không hợp lệ", str(e))
            return
        if not rows:
            QMessageBox.information(self, "Nhập tay", "Chưa có dòng nào để thêm.")
            return
        conn = self._conn()
        added, exists = 0, []
        try:
            for r in rows:
                result = insert_draw(
                    conn,
                    draw_id=r["draw_id"],
                    draw_date=r["draw_date"],
                    numbers=r["numbers"],
                    source="manual",
                    replace=False,
                )
                if result == "inserted":
                    added += 1
                else:
                    exists.append(r["draw_id"])
            conn.commit()
        finally:
            conn.close()
        self.reload()
        parts = []
        if added:
            parts.append(f"Đã lưu {added} kỳ (nguồn: nhập tay).")
        if exists:
            parts.append("Đã có sẵn, không ghi đè: " + ", ".join(exists))
        QMessageBox.information(self, "Nhập tay", " ".join(parts) or "Không có thay đổi.")
        if added:
            self.paste.clear()
