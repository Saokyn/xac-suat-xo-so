# -*- coding: utf-8 -*-
"""Tab giải trí «Gieo quẻ / Rút bài» — Kinh Dịch và Tarot, không phải thống kê."""
from __future__ import annotations

import random
from datetime import date
from importlib.resources import files

from PySide6.QtCore import QDate, QPoint, QThread, Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from xsxs.db import connect
from xsxs.oracle.backtest import backtest_deterministic_mega, backtest_deterministic_mn
from xsxs.oracle.cast import perform_cast, perform_tarot, tarot_unique_picks, unique_picks
from xsxs.ui.oracle_widgets import (
    CoinTossBar,
    CollapsibleSection,
    HexagramPairView,
    NumberChipBar,
    TarotSpreadView,
    app_font,
)
from xsxs.ui.styles import ACCENT, MUTED, TEXT, WARN_BG, WARN_FG
from xsxs.xsmn_stations import CODE_TO_NAME

DISCLAIMER = (
    "Đây là phần giải trí. Gieo quẻ Kinh Dịch và rút bài Tarot không phải mô hình thống kê, "
    "không dự báo xác suất xổ số, và không thuộc truyền thống đổi quẻ/bài thành số đề. "
    "Mọi số hiện bên dưới đều theo quy tắc của app, kèm công thức cụ thể."
)

MAPPING_TEXT = """Cách đổi ra số (quy tắc của app, không thuộc Kinh Dịch/Tarot gốc)
================================================================
Các phép dưới đây do ứng dụng đặt ra cho minh bạch, không phải phép số truyền thống.

Nguồn ngẫu nhiên
  • Mặc định: hạt giống từ nguồn ngẫu nhiên hệ thống (secrets).
  • Tùy chọn «Theo ngày và đài»: SHA-256("xsxs-oracle-v1|<ngày ISO>|<mã đài>") — cùng ngày + đài cho cùng kết quả. Tarot thêm hậu tố "|tarot" vào mã đài khi băm. Không dùng lịch âm.

Kinh Dịch — Mega 6/45 (số 01–45)
  • Số Văn Vương N → ((N − 1) mod 45) + 1.
  • Số Tiên Thiên (1–8) và Hậu Thiên (1–4, 6–9) của quẻ trên và quẻ dưới: giữ nguyên (đã nằm trong 01–45). Số 5 là trung cung Lạc Thư, không gắn một quẻ đơn.
  • Vị trí hào động 1–6: giữ nguyên.
  • Nếu có quẻ biến: số Văn Vương của quẻ biến, cùng quy tắc ((N − 1) mod 45) + 1.

Kinh Dịch — lô miền Nam (00–99)
  • Số Văn Vương N giữ nguyên (01–64).
  • Số Tiên Thiên / Hậu Thiên và vị trí hào động 1–6 giữ nguyên.
  • Quẻ biến: số Văn Vương giữ nguyên.

Tarot — số lấy từ thứ tự bài, không từ ý nghĩa lá. Lá ngược chỉ đổi từ khóa, không đổi số.
  • Ẩn chính (RWS 0–21, Sức mạnh = 8, Công lý = 11): Mega: Kẻ Khờ 0 được đặt thành 22 rồi ((n − 1) mod 45) + 1; các lá 1–21 giữ nguyên nếu ≤ 45. Lô: n mod 100 (00–21).
  • Ẩn phụ: hạng Át=1 … Mười=10, Đồng tử=11, Kỵ sĩ=12, Hoàng hậu=13, Hoàng đế=14; offset chất Gậy=0, Cốc=14, Kiếm=28, Tiền=42 → số thô 1–56. Mega: ((thô − 1) mod 45) + 1. Lô: thô mod 100.

Nếu chưa đủ 6 (Mega) hoặc 10 (lô) số khác nhau: đệm bằng các byte SHA-256 của chuỗi vạch/hào (Kinh Dịch) hoặc danh sách lá (Tarot). Đây cũng là quy tắc của app, được ghi rõ trên từng số đệm.

Mai Hoa Dịch Số theo năm/tháng/ngày/giờ âm lịch không được triển khai: lịch âm Việt và lịch dùng ở một số nguồn Trung Quốc có thể lệch ngày, chưa kiểm chứng đủ bộ đổi lịch trong app."""


def _load_nguon() -> str:
    try:
        return files("xsxs.oracle").joinpath("NGUON.txt").read_text(encoding="utf-8")
    except Exception:
        return "(Không đọc được file nguồn xsxs/oracle/NGUON.txt.)"


def _pct(p: float, digits: int = 2) -> str:
    return f"{p * 100:.{digits}f}%".replace(".", ",")


class _BacktestWorker(QThread):
    ok = Signal(object)
    fail = Signal(str)

    def __init__(self, db_path: str):
        super().__init__()
        self.db_path = db_path

    def run(self):
        try:
            conn = connect(self.db_path)
            try:
                mega = backtest_deterministic_mega(conn)
                mn = backtest_deterministic_mn(conn, gdb_only=True)
            finally:
                conn.close()
            self.ok.emit({"mega": mega, "mn": mn})
        except Exception as e:
            self.fail.emit(str(e))


class OraclePage(QWidget):
    def __init__(self, db_path: str, kind: str = "mega", parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.kind = kind
        self._bt_worker = None
        self._bt_done = False
        self._pending = None  # ('cast', obj) | ('tarot', obj) while animating
        self._scroll = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(8)

        disc = QLabel(DISCLAIMER)
        disc.setWordWrap(True)
        disc.setStyleSheet(
            f"background:{WARN_BG}; color:{WARN_FG}; padding:7px 10px; border-radius:6px;"
        )
        root.addWidget(disc)

        root.addLayout(self._build_controls())

        self.coins = CoinTossBar()
        self.coins.finished.connect(self._on_anim_done)
        self.coins.hide()
        root.addWidget(self.coins)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("page-scroll")
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self._scroll = scroll
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 8, 8)
        v.setSpacing(10)

        self.placeholder = QLabel("Chưa gieo. Chọn Kinh Dịch hoặc Tarot rồi bấm nút.")
        self.placeholder.setStyleSheet(f"color:{MUTED}; padding:28px 8px;")
        self.placeholder.setAlignment(Qt.AlignCenter)
        v.addWidget(self.placeholder)

        self.hex_view = HexagramPairView()
        self.hex_view.hide()
        v.addWidget(self.hex_view)

        self.tarot_view = TarotSpreadView()
        self.tarot_view.hide()
        v.addWidget(self.tarot_view)

        self.picks_head = QLabel("Số đổi ra (quy tắc của app — rê chuột hoặc bấm để xem công thức)")
        self.picks_head.setStyleSheet(f"color:{TEXT}; font-weight:600; font-size:13px;")
        self.picks_head.hide()
        v.addWidget(self.picks_head)
        self.chips = NumberChipBar()
        self.chips.hide()
        self.chips.picked.connect(self._on_chip)
        v.addWidget(self.chips)
        self.formula = QLabel("")
        self.formula.setWordWrap(True)
        self.formula.setStyleSheet(
            f"color:{MUTED}; font-size:12px; padding:4px 2px 2px 2px;"
        )
        self.formula.hide()
        v.addWidget(self.formula)
        self.picks_line = QLabel("")
        self.picks_line.setWordWrap(True)
        self.picks_line.setStyleSheet(f"color:{TEXT}; font-size:12px;")
        self.picks_line.hide()
        v.addWidget(self.picks_line)

        self.map_section = CollapsibleSection(
            "Cách đổi ra số (quy tắc của app, không thuộc Kinh Dịch/Tarot gốc)",
            expanded=False,
        )
        self.map_section.setObjectName("oracle-mapping")
        self.mapping = QTextEdit()
        self.mapping.setReadOnly(True)
        self.mapping.setPlainText(MAPPING_TEXT)
        self.mapping.setMinimumHeight(160)
        self.mapping.setMaximumHeight(260)
        self.map_section.body_layout.addWidget(self.mapping)
        v.addWidget(self.map_section)

        self.src_section = CollapsibleSection("Nguồn và ghi chú", expanded=False)
        self.sources = QTextEdit()
        self.sources.setReadOnly(True)
        self.sources.setPlainText(_load_nguon())
        self.sources.setMinimumHeight(140)
        self.sources.setMaximumHeight(240)
        self.src_section.body_layout.addWidget(self.sources)
        v.addWidget(self.src_section)

        self.bt_section = CollapsibleSection(
            "Backtest chế độ «theo ngày và đài» so với chọn ngẫu nhiên",
            expanded=False,
        )
        self.bt = QTextEdit()
        self.bt.setReadOnly(True)
        self.bt.setPlainText("Mở tab này để chạy backtest trên dữ liệu lịch sử (chế độ xác định).")
        self.bt.setMinimumHeight(120)
        self.bt.setMaximumHeight(200)
        self.bt_section.body_layout.addWidget(self.bt)
        v.addWidget(self.bt_section)

        v.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        self.rb_iching.toggled.connect(self._sync_btn)
        self._sync_btn()

    def _build_controls(self) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(6)
        kind_row = QHBoxLayout()
        self.grp_kind = QButtonGroup(self)
        self.rb_iching = QRadioButton("Kinh Dịch (ba đồng xu)")
        self.rb_tarot = QRadioButton("Tarot (Rider–Waite–Smith, 3 lá)")
        self.rb_iching.setChecked(True)
        self.grp_kind.addButton(self.rb_iching)
        self.grp_kind.addButton(self.rb_tarot)
        kind_row.addWidget(self.rb_iching)
        kind_row.addWidget(self.rb_tarot)
        kind_row.addStretch(1)
        box.addLayout(kind_row)

        opts = QHBoxLayout()
        opts.setSpacing(8)
        self.mode_box = QComboBox()
        self.mode_box.addItem("Ngẫu nhiên (mặc định)", "random")
        self.mode_box.addItem("Theo ngày và đài (cùng ngày+đài → cùng kết quả)", "daily")
        self.mode_box.setMinimumWidth(200)
        opts.addWidget(QLabel("Nguồn:"))
        opts.addWidget(self.mode_box, 2)
        opts.addWidget(QLabel("Ngày:"))
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        opts.addWidget(self.date_edit)
        opts.addWidget(QLabel("Đài:"))
        self.st_box = QComboBox()
        self.st_box.addItem("— không chọn đài", "")
        for code, name in sorted(CODE_TO_NAME.items(), key=lambda kv: kv[1]):
            self.st_box.addItem(f"{name} ({code})", code)
        self.st_box.setMinimumWidth(140)
        opts.addWidget(self.st_box, 1)
        box.addLayout(opts)

        game_row = QHBoxLayout()
        game_row.setSpacing(8)
        game_row.addWidget(QLabel("Đổi ra số cho:"))
        self.game_box = QComboBox()
        self.game_box.addItem("Mega 6/45 (01–45)", "mega")
        self.game_box.addItem("Lô miền Nam (00–99)", "mn")
        self.game_box.setCurrentIndex(0 if self.kind == "mega" else 1)
        game_row.addWidget(self.game_box)
        self.anim_box = QCheckBox("Hiệu ứng gieo (ngắn)")
        self.anim_box.setChecked(True)
        self.anim_box.setToolTip("Ba đồng xu lật khoảng nửa giây, rồi hiện quẻ. Bỏ chọn để hiện kết quả ngay.")
        game_row.addWidget(self.anim_box)
        self.btn = QPushButton("Gieo quẻ")
        self.btn.setObjectName("update")
        self.btn.setFixedHeight(32)
        self.btn.clicked.connect(self._run)
        game_row.addWidget(self.btn)
        game_row.addStretch(1)
        box.addLayout(game_row)
        return box

    def _sync_btn(self):
        self.btn.setText("Gieo quẻ" if self.rb_iching.isChecked() else "Rút 3 lá")

    def _params(self):
        mode = self.mode_box.currentData() or "random"
        game = self.game_box.currentData() or "mega"
        qd = self.date_edit.date()
        iso = date(qd.year(), qd.month(), qd.day()).isoformat()
        station = self.st_box.currentData() or ""
        return mode, game, iso, station

    def _k(self, game: str) -> int:
        return 6 if game == "mega" else 10

    def _run(self):
        mode, game, iso, station = self._params()
        animate = bool(self.anim_box.isChecked()) and mode == "random"
        if self.rb_iching.isChecked():
            cast = perform_cast(mode, game, iso, station)
            self._deliver("cast", cast, animate=animate)
        else:
            draw = perform_tarot(mode, game, iso, station, n_cards=3)
            self._deliver("tarot", draw, animate=animate)

    def _deliver(self, kind: str, payload, animate: bool):
        self.coins.stop()
        if animate:
            self._pending = (kind, payload)
            self.coins.start()
        else:
            self._pending = None
            if kind == "cast":
                self._show_cast(payload)
            else:
                self._show_tarot(payload)

    def _on_anim_done(self):
        pending = self._pending
        self._pending = None
        if not pending:
            return
        kind, payload = pending
        if kind == "cast":
            self._show_cast(payload)
        else:
            self._show_tarot(payload)

    def _reset_result(self):
        self.placeholder.hide()
        self.hex_view.hide()
        self.tarot_view.hide()
        self.picks_head.hide()
        self.chips.hide()
        self.formula.hide()
        self.formula.clear()
        self.picks_line.hide()

    def _show_cast(self, cast):
        self._reset_result()
        self.hex_view.show_cast(cast)
        k = self._k(cast.game)
        items = [(d.value, d.formula) for d in cast.derived]
        self._fill_numbers(items, unique_picks(cast.derived, k), cast.game, k)
        if items:
            self.chips._sel = 0
            self.chips.update()
            self._on_chip(items[0][0], items[0][1])
        self._scroll_to_top()

    def _show_tarot(self, draw):
        self._reset_result()
        self.tarot_view.set_draw(draw)
        self.tarot_view.show()
        k = self._k(draw.game)
        items = []
        for dc in draw.cards:
            for d in dc.derived:
                items.append((d.value, d.formula))
        # padding numbers appear only in the unique pick list; formulas for pads
        # are already documented in the mapping section (SHA-256).
        self._fill_numbers(items, tarot_unique_picks(draw, k), draw.game, k, padded=True)
        if items:
            self.chips._sel = 0
            self.chips.update()
            self._on_chip(items[0][0], items[0][1])
        self._scroll_to_top()

    def _fill_numbers(self, items, picks, game, k, padded=False):
        self.picks_head.show()
        self.chips.set_items(items)
        self.chips.show()
        label = "Mega 01–45" if game == "mega" else "lô 00–99"
        extra = "; đã đệm SHA-256 nếu chưa đủ số khác nhau" if padded or len({v for v, _ in items}) < k else ""
        self.picks_line.setText(
            f"Các số dùng ({k} số khác nhau, {label}{extra}): "
            + " ".join(f"{n:02d}" for n in picks)
        )
        self.picks_line.show()
        self.formula.setText("Rê chuột lên một số, hoặc bấm, để xem đúng công thức đã dùng.")
        self.formula.show()

    def _on_chip(self, value: int, formula: str):
        self.formula.setText(f"{value:02d}  —  {formula}")
        self.formula.show()

    def _scroll_to_top(self):
        if self._scroll:
            self._scroll.verticalScrollBar().setValue(0)

    # ----- demo hooks (screenshot / offscreen) -----
    def show_demo_iching(self):
        """Hạt giống cố định có hào động — chỉ dùng khi chụp màn hình."""
        self.rb_iching.setChecked(True)
        self.mode_box.setCurrentIndex(0)
        self.game_box.setCurrentIndex(0)
        self.anim_box.setChecked(False)
        self.set_mapping_expanded(False)
        cast = perform_cast("random", "mega", "", "", rng=random.Random(2))
        self._show_cast(cast)

    def show_demo_iching_static(self):
        """Hạt giống cố định không có hào động — chỉ dùng khi chụp màn hình."""
        self.rb_iching.setChecked(True)
        self.mode_box.setCurrentIndex(0)
        self.game_box.setCurrentIndex(0)
        self.anim_box.setChecked(False)
        self.set_mapping_expanded(False)
        cast = perform_cast("random", "mega", "", "", rng=random.Random(1))
        self._show_cast(cast)

    def show_demo_tarot(self):
        self.rb_tarot.setChecked(True)
        self._sync_btn()
        self.mode_box.setCurrentIndex(0)
        self.game_box.setCurrentIndex(0)
        self.anim_box.setChecked(False)
        self.set_mapping_expanded(False)
        draw = perform_tarot("random", "mega", "", "", n_cards=3, rng=random.Random(4))
        self._show_tarot(draw)

    def set_mapping_expanded(self, on: bool):
        self.map_section.set_expanded(on)

    def scroll_to_mapping(self, top_margin: int = 8):
        if not self._scroll:
            return
        area = self._scroll
        inner = area.widget()
        if inner is None:
            return
        inner.adjustSize()
        area.ensureWidgetVisible(self.map_section, 0, top_margin)
        pos = self.map_section.mapTo(inner, QPoint(0, 0))
        area.verticalScrollBar().setValue(max(0, pos.y() - top_margin))

    def ensure_backtest(self):
        if self._bt_done or (self._bt_worker and self._bt_worker.isRunning()):
            return
        self.bt.setPlainText("Đang chạy backtest chế độ xác định trên dữ liệu lịch sử…")
        self._bt_worker = _BacktestWorker(self.db_path)
        self._bt_worker.ok.connect(self._on_bt)
        self._bt_worker.fail.connect(lambda e: self.bt.setPlainText("Không chạy được backtest: " + e))
        self._bt_worker.start()

    def _on_bt(self, data: dict):
        self._bt_done = True
        lines = [
            "Chế độ «theo ngày và đài» (hạt giống SHA-256), so với tỉ lệ trúng nếu chọn ngẫu nhiên. "
            "p nhị thức một phía. Đây không phải kiểm định ý nghĩa tâm linh — chỉ đo quy tắc đổi số của app trên dữ liệu đã quay."
        ]

        def blk(title, rows):
            lines.append("")
            lines.append(title)
            for r in rows.values():
                pv = ("%0.4g" % r.p_value).replace(".", ",")
                lines.append(
                    f"  • {r.label}: {_pct(r.hit_rate)} (ngẫu nhiên {_pct(r.random_rate)}), "
                    f"p={pv} — {r.hits}/{r.opportunities} trong {r.n_trials} lượt"
                )

        blk("Mega 6/45 (mỗi kỳ 6 số):", data["mega"])
        blk("Miền Nam, lô 2 số giải Đặc biệt:", data["mn"])
        lines.append("")
        lines.append(
            "Kết quả trung thực: các tỉ lệ nằm quanh mức ngẫu nhiên (không có lợi thế thực tế)."
        )
        self.bt.setPlainText("\n".join(lines))
