"""Giao diện xổ số miền Nam: thống kê lô tô 00–99 và bảng kết quả theo ngày."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from xsxs.db import (
    connect,
    replace_xsmn_draw,
    upsert_xsmn_day,
    xsmn_day_status,
    xsmn_loto_freq,
    xsmn_results_for_date,
    xsmn_stations,
    xsmn_summary,
)
from xsxs.stats_mega import chi_square_uniform
from xsxs.ui.chart import FrequencyChart
from xsxs.ui.oracle import OraclePage
from xsxs.ui.predict import PredictPage
from xsxs.ui.scrollpage import wrap_page_scroll
from xsxs.validate import ValidationError, date_iso_to_vn, parse_date
from xsxs.xsmn_parse import PRIZE_ORDER, validate_station_prizes
from xsxs.xsmn_stations import canon_station


PRIZE_LABEL = {
    "G8": "G.8", "G7": "G.7", "G6": "G.6", "G5": "G.5",
    "G4": "G.4", "G3": "G.3", "G2": "G.2", "G1": "G.1", "GDB": "G.ĐB",
}


def parse_manual_xsmn(text: str) -> dict:
    """Phân tích nhập tay một đài / một ngày.

    Ví dụ:
      25/11/2026, Đồng Nai
      G8: 17
      G7: 906
      G6: 6625 0302 6974
      G5: 3853
      G4: 87512 64657 94717 92146 55113 64567 08588
      G3: 77090 80468
      G2: 57985
      G1: 70032
      GDB: 279577
    """
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        raise ValidationError("Chưa có nội dung để thêm.")
    header = lines[0]
    date_m = __import__("re").search(r"(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2})", header)
    if not date_m:
        raise ValidationError("Dòng đầu phải có ngày (dd/mm/yyyy).")
    iso = parse_date(date_m.group(1))
    rest = (header[: date_m.start()] + " " + header[date_m.end() :]).strip(" ,|-")
    if not rest:
        if len(lines) < 2:
            raise ValidationError("Thiếu tên đài.")
        # đài có thể ở dòng 2 nếu dòng 2 không bắt đầu bằng G
        if not __import__("re").match(r"G\.?\s*(?:8|7|6|5|4|3|2|1|ĐB|DB)", lines[1], __import__("re").I):
            rest = lines[1]
            body = lines[2:]
        else:
            raise ValidationError("Thiếu tên đài ở dòng đầu.")
    else:
        body = lines[1:]
    name, code = canon_station(rest)
    prizes: dict[str, list[str]] = {}
    key_map = {
        "g8": "G8", "g.8": "G8", "giải 8": "G8", "giai 8": "G8",
        "g7": "G7", "g.7": "G7",
        "g6": "G6", "g.6": "G6",
        "g5": "G5", "g.5": "G5",
        "g4": "G4", "g.4": "G4",
        "g3": "G3", "g.3": "G3",
        "g2": "G2", "g.2": "G2",
        "g1": "G1", "g.1": "G1",
        "gdb": "GDB", "g.đb": "GDB", "g.db": "GDB", "đb": "GDB", "db": "GDB", "giai db": "GDB", "giải đặc biệt": "GDB",
    }
    import re
    for ln in body:
        m = re.match(r"^\s*([^:=]+)\s*[:＝=]\s*(.*)$", ln)
        if not m:
            continue
        k = re.sub(r"\s+", " ", m.group(1).strip().lower())
        key = key_map.get(k) or key_map.get(k.replace(" ", ""))
        if not key:
            continue
        prizes[key] = re.findall(r"\d+", m.group(2))
    if not prizes:
        raise ValidationError("Không thấy các dòng giải (G8:, G7:, … GDB:).")
    warns = validate_station_prizes(prizes)
    return {"draw_date": iso, "name": name, "code": code, "prizes": prizes, "warnings": warns}


class MienNamPage(QTabWidget):
    def __init__(self, db_path: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self._range_days = None  # None = toàn bộ
        self._gdb_only = False
        self._station = None
        self.addTab(self._tab_placeholder("Kiểm định ngẫu nhiên"), "Kiểm định ngẫu nhiên")
        self.addTab(self._tab_stats(), "Thống kê mẫu hình")
        self.predict_page = PredictPage(self.db_path, kind="mn", parent=self)
        self.addTab(self.predict_page, "Mô hình dự đoán")
        self.currentChanged.connect(self._on_tab)
        self.addTab(self._tab_placeholder("Backtest"), "Backtest")
        self.addTab(self._tab_data(), "Dữ liệu")
        self.oracle_page = OraclePage(self.db_path, kind="mn", parent=self)
        self.addTab(self.oracle_page, "Gieo quẻ / Rút bài")
        from xsxs.ui.history import PredictionHistoryView

        self.history = PredictionHistoryView(self.db_path, default_game="mn_lo2", parent=self)
        self.addTab(self.history, "Lịch sử dự đoán")
        from xsxs.ui.stock_page import TAB_TITLE, StockModelPage

        self.stock_page = StockModelPage(self.db_path, "mn", parent=self)
        self.stock_page.computed.connect(lambda _k: self.history.reload())
        self.addTab(self.stock_page, TAB_TITLE)
        self.setCurrentIndex(1)

    def _on_tab(self, idx: int):
        if idx == 2 and hasattr(self, "predict_page"):
            self.predict_page.ensure_computed()
        if idx == 5 and hasattr(self, "oracle_page"):
            self.oracle_page.ensure_backtest()
        if idx == 6 and hasattr(self, "history"):
            self.history.reload()
        if idx == 7 and hasattr(self, "stock_page"):
            self.stock_page.ensure_computed()

    def _conn(self):
        return connect(self.db_path)

    def _tab_placeholder(self, title: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 16, 0, 0)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(24, 28, 24, 28)
        h = QLabel(title)
        h.setStyleSheet("font-size: 16px; font-weight: 600;")
        b = QLabel("Sẽ có ở bước sau.")
        b.setObjectName("subtitle")
        cl.addWidget(h)
        cl.addWidget(b)
        cl.addStretch()
        v.addWidget(card)
        v.addStretch()
        return w

    def _tab_stats(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        self.stats_head = QLabel("Tần suất lô tô 2 số cuối (00–99)")
        self.stats_head.setStyleSheet("font-weight: 600; font-size: 14px;")
        v.addWidget(self.stats_head)
        self.stats_sub = QLabel("")
        self.stats_sub.setObjectName("subtitle")
        self.stats_sub.setWordWrap(True)
        v.addWidget(self.stats_sub)
        self.chi_sentence = QLabel("")
        self.chi_sentence.setObjectName("chi-sentence")
        self.chi_sentence.setWordWrap(True)
        v.addWidget(self.chi_sentence)

        filters = QHBoxLayout()
        filters.addWidget(QLabel("Đài:"))
        self.station_box = QComboBox()
        self.station_box.setMinimumWidth(160)
        self.station_box.currentIndexChanged.connect(self._refresh_chart)
        filters.addWidget(self.station_box)
        typ = QButtonGroup(self)
        self.rb_all = QRadioButton("Tất cả giải")
        self.rb_gdb = QRadioButton("Chỉ 2 số cuối G.ĐB")
        self.rb_all.setChecked(True)
        typ.addButton(self.rb_all)
        typ.addButton(self.rb_gdb)
        self.rb_all.toggled.connect(lambda c: c and self._set_gdb(False))
        self.rb_gdb.toggled.connect(lambda c: c and self._set_gdb(True))
        filters.addWidget(self.rb_all)
        filters.addWidget(self.rb_gdb)
        filters.addStretch()
        rng = QButtonGroup(self)
        for label, val in (("Toàn bộ", None), ("100 ngày gần nhất", 100), ("365 ngày gần nhất", 365)):
            rb = QRadioButton(label)
            if val is None:
                rb.setChecked(True)
            rng.addButton(rb)
            rb.toggled.connect(lambda checked, value=val: checked and self._set_range(value))
            filters.addWidget(rb)
        v.addLayout(filters)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 8, 12, 8)
        self.chart = FrequencyChart()
        cl.addWidget(self.chart)
        v.addWidget(card, 0)
        legend = QLabel(
            "Trục đứng bắt đầu từ 0. Đường nét đứt: kỳ vọng nếu mọi lô tô xuất hiện như nhau. "
            "Màu cam: cao hơn kỳ vọng đều. Xanh xám: thấp hơn kỳ vọng. "
            "Xanh đậm: sát mức đều."
        )
        legend.setObjectName("subtitle")
        legend.setWordWrap(True)
        v.addWidget(legend)
        return wrap_page_scroll(w)

    def _tab_data(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        nav = QHBoxLayout()
        nav.addWidget(QLabel("Ngày:"))
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd/MM/yyyy")
        self.date_edit.dateChanged.connect(self._on_date)
        prev = QPushButton("◀")
        nxt = QPushButton("▶")
        prev.setFixedWidth(36)
        nxt.setFixedWidth(36)
        prev.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(-1)))
        nxt.clicked.connect(lambda: self.date_edit.setDate(self.date_edit.date().addDays(1)))
        nav.addWidget(prev)
        nav.addWidget(self.date_edit)
        nav.addWidget(nxt)
        self.order_g8 = QRadioButton("G.8 trên cùng")
        self.order_gdb = QRadioButton("G.ĐB trên cùng")
        self.order_g8.setChecked(True)
        self.order_g8.toggled.connect(lambda c: c and self._render_day())
        self.order_gdb.toggled.connect(lambda c: c and self._render_day())
        nav.addWidget(self.order_g8)
        nav.addWidget(self.order_gdb)
        nav.addStretch()
        v.addLayout(nav)
        self.day_label = QLabel("")
        self.day_label.setStyleSheet("font-weight: 600;")
        v.addWidget(self.day_label)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(32 + 24 * 12)
        v.addWidget(self.table, 0)

        paste_l = QLabel("Nhập / dán tay một đài trong một ngày (dòng đầu: ngày, tên đài; các dòng G8: … GDB: …).")
        paste_l.setObjectName("subtitle")
        paste_l.setWordWrap(True)
        v.addWidget(paste_l)
        self.paste = QPlainTextEdit()
        self.paste.setPlaceholderText(
            "25/11/2026, Đồng Nai\nG8: 17\nG7: 906\nG6: 6625 0302 6974\nG5: 3853\n"
            "G4: 87512 64657 94717 92146 55113 64567 08588\nG3: 77090 80468\nG2: 57985\nG1: 70032\nGDB: 279577"
        )
        self.paste.setFixedHeight(90)
        v.addWidget(self.paste)
        row = QHBoxLayout()
        hint = QLabel("Kỳ vọng 18 giải/đài; G.ĐB 5 hoặc 6 chữ số. Ngày đã có đài này sẽ bị ghi đè nếu lưu lại.")
        hint.setObjectName("subtitle")
        hint.setWordWrap(True)
        row.addWidget(hint, 1)
        btn = QPushButton("Thêm / lưu đài")
        btn.clicked.connect(self.add_manual)
        row.addWidget(btn)
        v.addLayout(row)
        return wrap_page_scroll(w)

    def _set_range(self, days):
        self._range_days = days
        self._refresh_chart()

    def _set_gdb(self, gdb_only: bool):
        self._gdb_only = gdb_only
        self._refresh_chart()

    def reload(self):
        if hasattr(self, "stock_page"):
            self.stock_page.reload()
        conn = self._conn()
        try:
            self.station_box.blockSignals(True)
            cur = self.station_box.currentData()
            self.station_box.clear()
            self.station_box.addItem("Tất cả", None)
            for s in xsmn_stations(conn):
                self.station_box.addItem(f"{s['station_name']} ({s['n']} lượt)", s["station_code"])
            # restore
            if cur:
                idx = self.station_box.findData(cur)
                if idx >= 0:
                    self.station_box.setCurrentIndex(idx)
            self.station_box.blockSignals(False)
            summ = xsmn_summary(conn)
            if summ["last"]:
                last = date.fromisoformat(summ["last"])
                self.date_edit.blockSignals(True)
                if self.date_edit.date() == QDate(2000, 1, 1) or not self.date_edit.date().isValid():
                    self.date_edit.setDate(QDate(last.year, last.month, last.day))
                # set range of calendar
                if summ["first"]:
                    a = date.fromisoformat(summ["first"])
                    self.date_edit.setMinimumDate(QDate(a.year, a.month, a.day))
                self.date_edit.setMaximumDate(QDate(last.year, last.month, last.day).addDays(7))
                self.date_edit.blockSignals(False)
            self._refresh_chart(conn)
            self._render_day(conn)
        finally:
            conn.close()

    def header_status(self) -> str:
        conn = self._conn()
        try:
            s = xsmn_summary(conn)
        finally:
            conn.close()
        if not s["ok_days"]:
            return "Chưa có dữ liệu miền Nam. Bấm Cập nhật hoặc nhập tay."
        return (
            f"{s['ok_days']:,} ngày có kết quả".replace(",", ".")
            + f"   ·   {s['station_draws']:,} lượt đài".replace(",", ".")
            + f"   ·   {s['stations']} đài"
            + f"   ·   {date_iso_to_vn(s['first'])} → {date_iso_to_vn(s['last'])}"
        )

    def _refresh_chart(self, conn=None):
        own = conn is None
        if own:
            conn = self._conn()
        try:
            summ = xsmn_summary(conn)
            date_to = summ["last"]
            date_from = summ["first"]
            if self._range_days and date_to:
                date_from = (date.fromisoformat(date_to) - timedelta(days=self._range_days - 1)).isoformat()
            code = self.station_box.currentData() if hasattr(self, "station_box") else None
            counts, used = xsmn_loto_freq(
                conn, date_from=date_from, date_to=date_to, station_code=code, gdb_only=self._gdb_only
            )
            kind = "chỉ G.ĐB" if self._gdb_only else "mọi giải"
            sta = self.station_box.currentText() if hasattr(self, "station_box") else "Tất cả"
            span = ""
            if date_from and date_to:
                span = f"{date_iso_to_vn(date_from)} → {date_iso_to_vn(date_to)}"
            self.stats_head.setText(
                f"Tần suất lô tô 00–99 — {kind}" + ("" if not self._range_days else f" — {self._range_days} ngày gần nhất")
            )
            self.stats_sub.setText(
                f"{sta}  ·  {span}  ·  {used:,} lượt số được đếm.".replace(",", ".")
                + (f"  Tổng cộng {summ['ok_days']:,} ngày, {summ['station_draws']:,} lượt đài.".replace(",", ".") if summ["ok_days"] else "")
            )
            self.chart.set_loto(counts, used, caption=f"{used} lượt số ({kind})")
            self.chart.set_color_mode("expected")
            if used and hasattr(self, "chi_sentence"):
                chi = chi_square_uniform(counts, used, k_per_draw=1, n_balls=100)
                mx = max(counts) if counts else 0
                mn = min(counts) if counts else 0
                hi = [f"{i:02d}" for i, c in enumerate(counts) if c == mx][:4]
                lo = [f"{i:02d}" for i, c in enumerate(counts) if c == mn][:4]
                extra = ""
                if counts:
                    extra = (
                        f" Nhiều nhất: {', '.join(hi)} ({mx} lần)."
                        f" Ít nhất: {', '.join(lo)} ({mn} lần)."
                    )
                self.chi_sentence.setText(chi["sentence"] + extra)
            elif hasattr(self, "chi_sentence"):
                self.chi_sentence.setText("")
        finally:
            if own:
                conn.close()

    def _on_date(self, *_):
        self._render_day()

    def _render_day(self, conn=None):
        if not hasattr(self, "date_edit"):
            return
        qd = self.date_edit.date()
        iso = date(qd.year(), qd.month(), qd.day()).isoformat()
        own = conn is None
        if own:
            conn = self._conn()
        try:
            st = xsmn_day_status(conn, iso)
            rows = xsmn_results_for_date(conn, iso)
            if st and st["status"] == "no_draw":
                reason = st["reason"] or ""
                pretty = {
                    "covid_2020": "tạm dừng do COVID-19 (01/04/2020–28/04/2020, mở lại 29/04/2020)",
                    "covid_2021": "tạm dừng do COVID-19 (09/07/2021–21/10/2021, mở lại 22/10/2021)",
                    "chua_quay": "chưa có kết quả / chưa tới giờ quay",
                    "khong_co_ket_qua": "cả hai nguồn không có kết quả",
                }.get(reason, reason)
                self.day_label.setText(f"{date_iso_to_vn(iso)} — không quay. Lý do: {pretty}.")
                self.table.clear()
                self.table.setRowCount(0)
                self.table.setColumnCount(0)
                return
            if not rows:
                self.day_label.setText(f"{date_iso_to_vn(iso)} — chưa có dữ liệu trong CSDL.")
                self.table.clear()
                self.table.setRowCount(0)
                self.table.setColumnCount(0)
                return
            self.day_label.setText(
                f"{date_iso_to_vn(iso)} — {len(rows)} đài  ·  nguồn: " + ", ".join(sorted({r['source'] for r in rows}))
            )
            order = list(PRIZE_ORDER) if self.order_g8.isChecked() else list(reversed(PRIZE_ORDER))
            self.table.setColumnCount(1 + len(rows))
            self.table.setRowCount(len(order))
            self.table.setHorizontalHeaderLabels(["Giải"] + [r["name"] for r in rows])
            for r, prize in enumerate(order):
                lab = QTableWidgetItem(PRIZE_LABEL[prize])
                lab.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r, 0, lab)
                for c, stn in enumerate(rows, start=1):
                    vals = stn["prizes"].get(prize) or []
                    item = QTableWidgetItem("\n".join(vals))
                    item.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(r, c, item)
            self.table.resizeRowsToContents()
        finally:
            if own:
                conn.close()

    def add_manual(self):
        try:
            rec = parse_manual_xsmn(self.paste.toPlainText())
        except ValidationError as e:
            QMessageBox.warning(self, "Dữ liệu không hợp lệ", str(e))
            return
        msg = f"Lưu đài {rec['name']} ngày {date_iso_to_vn(rec['draw_date'])}?"
        if rec["warnings"]:
            msg += "\n\nCảnh báo cấu trúc: " + "; ".join(rec["warnings"])
        if QMessageBox.question(self, "Nhập tay miền Nam", msg) != QMessageBox.Yes:
            return
        conn = self._conn()
        try:
            replace_xsmn_draw(conn, rec["draw_date"], rec["code"], rec["name"], rec["prizes"], source="manual")
            upsert_xsmn_day(conn, rec["draw_date"], "ok", reason=None, source="manual")
            conn.commit()
        finally:
            conn.close()
        # nhảy tới ngày vừa nhập
        d = date.fromisoformat(rec["draw_date"])
        self.date_edit.setDate(QDate(d.year, d.month, d.day))
        self.reload()
        self.paste.clear()
        QMessageBox.information(self, "Nhập tay", f"Đã lưu {rec['name']} ({rec['code']}) ngày {date_iso_to_vn(rec['draw_date'])}, nguồn: nhập tay.")
