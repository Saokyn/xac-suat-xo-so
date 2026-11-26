"""Cửa sổ chính — nền sáng, đơn giản, tiếng Việt, theo mockup đã duyệt."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTabWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from xsxs import APPNAME, VERSION
from xsxs.db import all_draws, connect, first_last, frequencies, insert_draw
from xsxs.paths import runtime_db_path, user_data_dir
from xsxs.ui.chart import FrequencyChart
from xsxs.ui.mien_nam import MienNamPage
from xsxs.ui.software_update import SoftwareUpdateController
from xsxs.ui.styles import STYLE
from xsxs.ui.oracle import OraclePage
from xsxs.ui.predict import PredictPage
from xsxs.ui.scrollpage import wrap_page_scroll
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
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(12)

        layout.addLayout(self._build_header())

        self.stack = QStackedWidget()
        self.tabs = QTabWidget()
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
        self.tabs.setCurrentIndex(1)
        self.tabs.currentChanged.connect(self._on_mega_tab)

        self.mn_page = MienNamPage(self.db_path, self)
        self.stack.addWidget(self.tabs)
        self.stack.addWidget(self.mn_page)
        layout.addWidget(self.stack, 1)

        warn = QFrame()
        warn.setObjectName("warn")
        wl = QHBoxLayout(warn)
        wl.setContentsMargins(0, 0, 0, 0)
        wlab = QLabel(DISCLAIMER)
        wlab.setWordWrap(True)
        wl.addWidget(wlab)
        layout.addWidget(warn)

        self.reload()

    def _build_header(self):
        header = QHBoxLayout()
        titles = QVBoxLayout()
        t = QLabel(APPNAME)
        t.setObjectName("title")
        s = QLabel("Thống kê và kiểm chứng xác suất xổ số  ·  bản dùng cá nhân, offline")
        s.setObjectName("subtitle")
        titles.addWidget(t)
        titles.addWidget(s)
        self.ver_lab = QLabel(f"Phiên bản {VERSION}  ·  Giới thiệu")
        self.ver_lab.setObjectName("link")
        self.ver_lab.setCursor(Qt.PointingHandCursor)
        self.ver_lab.mousePressEvent = lambda e: self.sw_upd.show_about()
        titles.addWidget(self.ver_lab)
        header.addLayout(titles, 1)

        right = QVBoxLayout()
        controls = QHBoxLayout()
        self.game = QComboBox()
        self.game.addItems(["Mega 6/45", "Miền Nam"])
        self.game.setMinimumWidth(160)
        self.game.setFixedHeight(34)
        self.game.currentIndexChanged.connect(self._on_game)
        self.btn_update = QPushButton("Cập nhật dữ liệu")
        self.btn_update.setFixedHeight(34)
        self.btn_update.clicked.connect(self.start_update)
        self.btn_update_today = QPushButton("Cập nhật dữ liệu đến hôm nay")
        self.btn_update_today.setObjectName("update")
        self.btn_update_today.setFixedHeight(34)
        self.btn_update_today.clicked.connect(self.start_update_today)
        controls.addWidget(self.game)
        controls.addWidget(self.btn_update)
        controls.addWidget(self.btn_update_today)
        right.addLayout(controls)
        self.status = QLabel("Đang tải dữ liệu…")
        self.status.setObjectName("subtitle")
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        header.addLayout(right)
        return header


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

    def _tab_stats(self):

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        top = QHBoxLayout()
        self.stats_head = QLabel("Tần suất 45 số")
        self.stats_head.setStyleSheet("font-weight: 600; font-size: 14px;")
        top.addWidget(self.stats_head, 1)
        rng = QHBoxLayout()
        self.range_group = QButtonGroup(self)
        for label, val in (("Toàn bộ", None), ("100 kỳ gần nhất", 100), ("500 kỳ gần nhất", 500)):
            rb = QRadioButton(label)
            if val is None:
                rb.setChecked(True)
            self.range_group.addButton(rb)
            rb.toggled.connect(lambda checked, value=val: checked and self._set_range(value))
            rng.addWidget(rb)
        top.addLayout(rng)
        v.addLayout(top)
        self.stats_sub = QLabel("")
        self.stats_sub.setObjectName("subtitle")
        self.stats_sub.setWordWrap(True)
        v.addWidget(self.stats_sub)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 8, 12, 8)
        self.chart = FrequencyChart()
        cl.addWidget(self.chart)
        v.addWidget(card, 0)
        legend = QLabel(
            "Cột xanh: tần suất từng số 01–45. Cam: số xuất hiện nhiều nhất hoặc ít nhất trong phạm vi đang chọn. "
            "Đường nét đứt: kỳ vọng nếu mọi số đều nhau."
        )
        legend.setObjectName("subtitle")
        legend.setWordWrap(True)
        v.addWidget(legend)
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

    def _on_game(self, idx: int):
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
                self.status.setText(self._mega_status)
                span = ""
                if first:
                    span = f"{date_iso_to_vn(first['draw_date'])} → {date_iso_to_vn(last['draw_date'])}"
                self.stats_sub.setText(
                    f"Mega 6/45, {n:,} kỳ ({span}). ".replace(",", ".")
                    + "Nguồn lịch sử: ketquadientoan.com (00001–00197) và GitHub vietvudanh (00198 trở đi)."
                )
                self.data_head.setText(f"Dữ liệu đã lưu (Mega 6/45) — {n:,} kỳ, mới nhất trên".replace(",", "."))
            else:
                self._mega_status = "Chưa có dữ liệu. Bấm Cập nhật hoặc nhập tay."
                self.status.setText(self._mega_status)
                self.stats_sub.setText(f"CSDL: {self.db_path}")
            self._refresh_chart(conn)
        finally:
            conn.close()
        if hasattr(self, "mn_page"):
            self.mn_page.reload()
        self._refresh_header()

    def _refresh_header(self):
        if getattr(self, "game", None) is not None and self.game.currentIndex() == 1 and hasattr(self, "mn_page"):
            self.status.setText(self.mn_page.header_status())
            return
        # Mega: dùng lại số liệu vừa reload (không truy vấn lại nếu có _mega_status)
        if getattr(self, "_mega_status", None):
            self.status.setText(self._mega_status)

    def _refresh_chart(self, conn=None):
        own = conn is None
        if own:
            conn = self._conn()
        try:
            counts, n = frequencies(conn, last_n=self._range)
            self.chart.set_data(counts, n)
            label = "toàn bộ lịch sử" if not self._range else f"{n} kỳ gần nhất"
            first, last = first_last(conn)
            self.stats_head.setText(f"Tần suất 45 số — {label}")
        finally:
            if own:
                conn.close()

    def start_update(self, silent: bool = False):
        if self._worker and self._worker.isRunning():
            return
        self.btn_update.setEnabled(False)
        self.btn_update.setText("Đang cập nhật…")
        if hasattr(self, "btn_update_today"):
            self.btn_update_today.setEnabled(False)
        if not silent:
            self.status.setText("Đang cập nhật dữ liệu (chạy nền)…")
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
        # ghép thông báo vào status
        msg = result.get("message") or "Đã xong."
        cur = self.status.text()
        self.status.setText(cur + "   ·   " + msg)
        if not getattr(self, "_silent_update", False):
            QMessageBox.information(self, "Cập nhật dữ liệu", msg)
        self._worker = None

    def _on_update_fail(self, err: str):
        self.btn_update.setEnabled(True)
        self.btn_update.setText("Cập nhật dữ liệu")
        if hasattr(self, "btn_update_today"):
            self.btn_update_today.setEnabled(True)
        self.reload()
        msg = f"Cập nhật gặp lỗi, vẫn dùng dữ liệu cũ. {err}"
        self.status.setText(self.status.text() + "   ·   " + msg)
        if not getattr(self, "_silent_update", False):
            QMessageBox.warning(self, "Cập nhật dữ liệu", msg)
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

    def start_update_today(self):
        if self._worker and self._worker.isRunning():
            return
        self._set_update_buttons(False, today_text="Đang kiểm tra…", upd_text="Cập nhật dữ liệu")
        self.status.setText("Đang kiểm tra dữ liệu còn thiếu đến hôm nay…")
        self._silent_update = False
        self._today_mode = True
        self._worker = UpdateTodayWorker(self.db_path)
        self._worker.progress.connect(self._on_today_progress)
        self._worker.finished_ok.connect(self._on_today_ok)
        self._worker.failed.connect(self._on_today_fail)
        self._worker.start()

    def _on_today_progress(self, done, total, msg):
        if total:
            self.status.setText(f"{msg}  ({done}/{total})")
        else:
            self.status.setText(msg or "Đang cập nhật…")

    def _on_today_ok(self, result: dict):
        self._set_update_buttons(True, today_text="Cập nhật dữ liệu đến hôm nay")
        self.reload()
        if hasattr(self, "predict_page"):
            self.predict_page._bundle = None
        msg = result.get("message") or "Đã xong."
        self.status.setText(msg)
        QMessageBox.information(self, "Cập nhật dữ liệu đến hôm nay", msg)
        self._worker = None

    def _on_today_fail(self, err: str):
        self._set_update_buttons(True, today_text="Cập nhật dữ liệu đến hôm nay")
        self.reload()
        msg = f"Không hoàn tất cập nhật đến hôm nay. {err}"
        self.status.setText(msg)
        QMessageBox.warning(self, "Cập nhật dữ liệu đến hôm nay", msg)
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
