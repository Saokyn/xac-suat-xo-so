# -*- coding: utf-8 -*-
"""Tab giải trí «Gieo quẻ / Rút bài» — Kinh Dịch và Tarot, không phải thống kê."""
from __future__ import annotations

import random
from datetime import date
from importlib.resources import files

from PySide6.QtCore import QDate, QPoint, QThread, Qt, Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QButtonGroup,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from xsxs.db import connect
from xsxs.oracle.backtest import backtest_deterministic_mega, backtest_deterministic_mn
from xsxs.oracle.cast import perform_cast, perform_tarot, tarot_unique_picks, unique_picks
from xsxs.oracle.trigrams import TRIGRAMS, tien_thien_map, hau_thien_map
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


def _oracle_font() -> QFont:
    f = QFont()
    f.setFamilies(["Noto Sans", "Noto Serif CJK SC", "Noto Serif CJK TC", "DejaVu Sans"])
    f.setPointSize(10)
    return f


def _line_art(value: int) -> str:
    if value in (7, 9):
        bar = "━━━━━━"
        mark = " ○" if value == 9 else "  "
        name = "lão dương (động)" if value == 9 else "thiếu dương"
    else:
        bar = "━━  ━━"
        mark = " ×" if value == 6 else "  "
        name = "lão âm (động)" if value == 6 else "thiếu âm"
    return f"{bar}{mark}  {value}  {name}"


def _fmt_hexagram(h: dict, values: list[int] | None, moving: list[int]) -> str:
    up = TRIGRAMS[h["upper"]]
    lo = TRIGRAMS[h["lower"]]
    lines = []
    lines.append(f"{h['number']:02d}  {h['hv']}  ({h['han']})")
    lines.append(
        f"Quẻ trên: {up['hv']} ({up['symbol']})  hành {up['element']}  "
        f"Tiên Thiên {up['tien_thien']}, Hậu Thiên {up['hau_thien']}"
    )
    lines.append(
        f"Quẻ dưới: {lo['hv']} ({lo['symbol']})  hành {lo['element']}  "
        f"Tiên Thiên {lo['tien_thien']}, Hậu Thiên {lo['hau_thien']}"
    )
    lines.append(f"Vạch (dưới → trên): {h['line_str']}")
    if values:
        lines.append("Hào (dưới → trên, hào 1 ở dưới):")
        for i in range(5, -1, -1):
            flag = "  ← động" if (i + 1) in moving else ""
            lines.append(f"  hào {i + 1}  {_line_art(values[i])}{flag}")
    if h.get("judgment_zh"):
        lines.append("Quái từ (Hán): " + h["judgment_zh"])
    if h.get("judgment_vi"):
        lines.append("Diễn ý ngắn: " + h["judgment_vi"])
    if h.get("note"):
        lines.append("Ghi chú: " + h["note"])
    return "\n".join(lines)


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

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 8, 8)
        v.setSpacing(8)

        disc = QLabel(DISCLAIMER)
        disc.setWordWrap(True)
        disc.setStyleSheet(
            "background:#F8F1E3; color:#5C4A1F; padding:8px 10px; border-radius:6px;"
        )
        v.addWidget(disc)

        kind_row = QHBoxLayout()
        self.grp_kind = QButtonGroup(self)
        self.rb_iching = QRadioButton("Kinh Dịch (ba đồng xu)")
        self.rb_tarot = QRadioButton("Tarot (Rider–Waite–Smith, 3 lá)")
        self.rb_iching.setChecked(True)
        self.grp_kind.addButton(self.rb_iching)
        self.grp_kind.addButton(self.rb_tarot)
        kind_row.addWidget(self.rb_iching)
        kind_row.addWidget(self.rb_tarot)
        kind_row.addStretch()
        v.addLayout(kind_row)

        opts = QHBoxLayout()
        self.mode_box = QComboBox()
        self.mode_box.addItem("Ngẫu nhiên (mặc định)", "random")
        self.mode_box.addItem("Theo ngày và đài (cùng ngày+đài → cùng kết quả)", "daily")
        opts.addWidget(QLabel("Nguồn:"))
        opts.addWidget(self.mode_box, 2)
        opts.addWidget(QLabel("Ngày:"))
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        opts.addWidget(self.date_edit)
        opts.addWidget(QLabel("Đài (hạt giống / miền Nam):"))
        self.st_box = QComboBox()
        self.st_box.addItem("— không chọn đài", "")
        for code, name in sorted(CODE_TO_NAME.items(), key=lambda kv: kv[1]):
            self.st_box.addItem(f"{name} ({code})", code)
        opts.addWidget(self.st_box)
        v.addLayout(opts)

        game_row = QHBoxLayout()
        game_row.addWidget(QLabel("Đổi ra số cho:"))
        self.game_box = QComboBox()
        self.game_box.addItem("Mega 6/45 (01–45)", "mega")
        self.game_box.addItem("Lô miền Nam (00–99)", "mn")
        self.game_box.setCurrentIndex(0 if kind == "mega" else 1)
        game_row.addWidget(self.game_box)
        self.btn = QPushButton("Gieo quẻ")
        self.btn.clicked.connect(self._run)
        game_row.addWidget(self.btn)
        game_row.addStretch()
        v.addLayout(game_row)
        self.rb_iching.toggled.connect(self._sync_btn)
        self._sync_btn()

        self.result = QTextEdit()
        self.result.setReadOnly(True)
        self.result.setMinimumHeight(400)
        self.result.setFont(_oracle_font())
        self.result.setPlainText("Chưa gieo. Chọn Kinh Dịch hoặc Tarot rồi bấm nút.")
        v.addWidget(self.result, 1)

        self.map_title = QLabel("Cách đổi ra số (quy tắc của app, không thuộc Kinh Dịch/Tarot gốc)")
        self.map_title.setStyleSheet("font-weight: 600; font-size: 14px;")
        self.map_title.setObjectName("oracle-mapping-title")
        v.addWidget(self.map_title)
        self.mapping = QTextEdit()
        self.mapping.setReadOnly(True)
        self.mapping.setPlainText(MAPPING_TEXT)
        self.mapping.setMinimumHeight(280)
        self.mapping.setFont(_oracle_font())
        v.addWidget(self.mapping)

        src_l = QLabel("Nguồn và ghi chú")
        src_l.setStyleSheet("font-weight: 600; font-size: 14px;")
        v.addWidget(src_l)
        self.sources = QTextEdit()
        self.sources.setReadOnly(True)
        self.sources.setPlainText(_load_nguon())
        self.sources.setMinimumHeight(180)
        self.sources.setFont(_oracle_font())
        v.addWidget(self.sources)

        bt_l = QLabel("Backtest chế độ «theo ngày và đài» so với chọn ngẫu nhiên")
        bt_l.setStyleSheet("font-weight: 600; font-size: 14px;")
        v.addWidget(bt_l)
        self.bt = QTextEdit()
        self.bt.setReadOnly(True)
        self.bt.setPlainText("Mở tab này để chạy backtest trên dữ liệu lịch sử (chế độ xác định).")
        self.bt.setMinimumHeight(140)
        v.addWidget(self.bt)

        v.addStretch(0)
        scroll.setWidget(inner)
        root.addWidget(scroll)

    def _sync_btn(self):
        self.btn.setText("Gieo quẻ" if self.rb_iching.isChecked() else "Rút 3 lá")

    def _params(self):
        mode = self.mode_box.currentData() or "random"
        game = self.game_box.currentData() or "mega"
        qd = self.date_edit.date()
        iso = date(qd.year(), qd.month(), qd.day()).isoformat()
        station = self.st_box.currentData() or ""
        return mode, game, iso, station

    def _run(self):
        mode, game, iso, station = self._params()
        if self.rb_iching.isChecked():
            cast = perform_cast(mode, game, iso, station)
            self._show_cast(cast)
        else:
            draw = perform_tarot(mode, game, iso, station, n_cards=3)
            self._show_tarot(draw)

    def _k(self, game: str) -> int:
        return 6 if game == "mega" else 10

    def _show_cast(self, cast):
        k = self._k(cast.game)
        parts = []
        if cast.mode == "daily":
            parts.append(
                f"Chế độ xác định: ngày {cast.date_iso or '—'}, đài «{cast.station or 'không chọn'}». "
                "Cùng ngày + đài sẽ ra cùng quẻ."
            )
        else:
            parts.append("Chế độ ngẫu nhiên (nguồn hệ thống). Mỗi lần gieo khác nhau.")
        parts.append("Phương pháp: ba đồng xu truyền thống (ngửa = 3, sấp = 2; tổng 6/7/8/9).")
        p, ch = cast.primary, cast.changed
        if ch and cast.moving:
            parts.append(
                f"Tóm tắt: {p['number']:02d} {p['hv']}  →  quẻ biến {ch['number']:02d} {ch['hv']} "
                f"(hào động {', '.join(str(x) for x in cast.moving)})."
            )
        else:
            parts.append(f"Tóm tắt: {p['number']:02d} {p['hv']} — không có hào động, không có quẻ biến.")
        parts.append("")
        parts.append("Quẻ chính")
        parts.append(_fmt_hexagram(cast.primary, cast.values, cast.moving))
        if cast.changed and cast.moving:
            parts.append("")
            parts.append(
                f"Quẻ biến (lật hào động {', '.join(str(x) for x in cast.moving)}):"
            )
            parts.append(_fmt_hexagram(cast.changed, None, []))
        elif not cast.moving:
            parts.append("")
            parts.append("Không có hào động — không có quẻ biến lần này.")
        parts.append("")
        parts.append("Số đổi ra (mỗi dòng một công thức của app):")
        seen = []
        for d in cast.derived:
            parts.append(f"  • {d.value:02d}  —  {d.formula}")
        picks = unique_picks(cast.derived, k)
        label = "Mega 01–45" if cast.game == "mega" else "lô 00–99"
        parts.append("")
        parts.append(
            f"Các số dùng ({k} số khác nhau, {label}): "
            + " ".join(f"{n:02d}" for n in picks)
        )
        self.result.setPlainText("\n".join(parts))
        # kéo lên đầu kết quả
        self.result.moveCursor(QTextCursor.Start)

    def _show_tarot(self, draw):
        k = self._k(draw.game)
        parts = []
        if draw.mode == "daily":
            parts.append(
                f"Chế độ xác định: ngày {draw.date_iso or '—'}, đài «{draw.station or 'không chọn'}». "
                "Cùng ngày + đài sẽ ra cùng bộ bài."
            )
        else:
            parts.append("Chế độ ngẫu nhiên (nguồn hệ thống). Mỗi lần rút khác nhau.")
        parts.append(
            "Bộ Rider–Waite–Smith, 78 lá; đánh số Ẩn chính: Sức mạnh = 8, Công lý = 11 (RWS)."
        )
        parts.append("Từ khóa tiếng Việt diễn ý ngắn theo Pictorial Key to the Tarot (Waite, 1910, tài sản công).")
        parts.append("")
        for i, dc in enumerate(draw.cards, 1):
            c = dc.card
            orient = "ngược" if dc.reversed else "xuôi"
            if c["arcana"] == "major":
                title = f"{c['number']:02d}  {c['vi']}  ({c['en']})"
            else:
                title = f"{c['vi']}  ({c['en']})"
            parts.append(f"Lá {i} — {title} — {orient}")
            kw = c["reversed"] if dc.reversed else c["upright"]
            parts.append("  Từ khóa: " + kw)
            for d in dc.derived:
                parts.append(f"  Số: {d.value:02d}  —  {d.formula}")
            parts.append("")
        picks = tarot_unique_picks(draw, k)
        label = "Mega 01–45" if draw.game == "mega" else "lô 00–99"
        parts.append(
            f"Các số dùng ({k} số khác nhau, {label}; đệm SHA-256 nếu chưa đủ): "
            + " ".join(f"{n:02d}" for n in picks)
        )
        self.result.setPlainText("\n".join(parts))
        self.result.moveCursor(QTextCursor.Start)

    def show_demo_iching(self):
        """Hạt giống cố định có hào động — chỉ dùng khi chụp màn hình."""
        self.rb_iching.setChecked(True)
        self.mode_box.setCurrentIndex(0)
        self.game_box.setCurrentIndex(0)
        cast = perform_cast("random", "mega", "", "", rng=random.Random(2))
        self._show_cast(cast)
        # chú thích minh họa
        t = self.result.toPlainText()
        self.result.setPlainText(
            "Minh họa (hạt giống cố định để chụp màn hình, có hào động và quẻ biến).\n" + t
        )

    def show_demo_tarot(self):
        self.rb_tarot.setChecked(True)
        self._sync_btn()
        self.mode_box.setCurrentIndex(0)
        self.game_box.setCurrentIndex(0)
        draw = perform_tarot("random", "mega", "", "", n_cards=3, rng=random.Random(7))
        self._show_tarot(draw)
        t = self.result.toPlainText()
        self.result.setPlainText(
            "Minh họa (hạt giống cố định để chụp màn hình).\n" + t
        )

    def scroll_to_mapping(self):
        w = self.map_title
        area = None
        cur = w
        while cur is not None:
            if isinstance(cur, QScrollArea):
                area = cur
                break
            cur = cur.parentWidget()
        if area is None:
            return
        pos = self.map_title.mapTo(area.widget(), QPoint(0, 0))
        area.verticalScrollBar().setValue(max(0, pos.y() - 6))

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
