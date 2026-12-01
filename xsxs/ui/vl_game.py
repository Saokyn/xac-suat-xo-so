# -*- coding: utf-8 -*-
"""Trang một trò Vietlott (6/55, 5/35, Max 3D/3D+, Max 3D Pro, Keno, Bingo18)."""
from __future__ import annotations

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from xsxs.db import connect
from xsxs.fetchers.vl_sources import MANUAL_EXAMPLES, DrawError, manual_hint, parse_manual
from xsxs.games import FAST_CAP_CHOICES, GAMES, bingo_total_probs
from xsxs.stats_mega import format_p, format_vn
from xsxs.vl_analysis import p_label
from xsxs.ui.history import PredictionHistoryView
from xsxs.ui.scrollpage import wrap_page_scroll
from xsxs.ui.vl_widgets import (
    BarChart,
    NextDrawCard,
    fill_table,
    grp,
    mini_table,
    fit_height,
    note,
    p_text,
    section,
    stat_card,
    vn_date,
)
from xsxs.vl_analysis import (
    DEFAULT_MODEL,
    MODEL_LABELS,
    GameAnalysis,
    analyze,
    analyze_series,
    bt_row,
    honest_line,
    pattern_stats,
    save_next_predictions,
    tail,
    tests_summary,
)
from xsxs.vl_store import (
    draw_summary,
    get_fast_cap_days,
    insert_many,
    load_draws,
    prune_fast,
    reconcile_predictions,
    set_fast_cap_days,
)

HONEST = (
    "Xổ số được thiết kế để ngẫu nhiên. Số dưới đây là ước lượng thống kê từ các kỳ đã quay, "
    "không phải bảo đảm kết quả kỳ tới."
)


class _Worker(QThread):
    ok = Signal(object)
    fail = Signal(str)

    def __init__(self, db_path: str, game: str):
        super().__init__()
        self.db_path, self.game = db_path, game

    def run(self):
        try:
            conn = connect(self.db_path)
            try:
                a = analyze(conn, self.game)
                saved = save_next_predictions(conn, a)
                reconcile_predictions(conn)
                conn.commit()
            finally:
                conn.close()
            self.ok.emit((a, saved))
        except Exception as e:  # pragma: no cover
            self.fail.emit(str(e))


def format_draw(spec, d: dict) -> str:
    nums = d["nums"]
    if spec.kind == "3d":
        names = ("ĐB", "Nhất", "Nhì", "Ba")
        return "  ·  ".join(f"{n}: " + " ".join(str(x).zfill(3) for x in g) for n, g in zip(names, nums))
    txt = " ".join(spec.label(int(x)) for x in nums)
    if d.get("bonus") is not None:
        txt += f"  |  {spec.bonus_label}: {spec.label(int(d['bonus']))}"
    if spec.kind == "bingo":
        txt += f"   (tổng {sum(nums)})"
    return txt


class VietlottGamePage(QTabWidget):
    def __init__(self, db_path: str, game: str, parent=None):
        super().__init__(parent)
        self.setObjectName("main-tabs")
        self.setDocumentMode(True)
        self.db_path = db_path
        self.spec = GAMES[game]
        self.game = game
        self.analysis: GameAnalysis | None = None
        self._worker = None
        self._range = None
        self._model = DEFAULT_MODEL
        self._saved_last = 0
        self.addTab(self._tab_tests(), "Kiểm định ngẫu nhiên")
        self.addTab(self._tab_stats(), "Thống kê mẫu hình")
        self.addTab(self._tab_predict(), "Mô hình dự đoán")
        self.addTab(self._tab_backtest(), "Backtest")
        self.history = PredictionHistoryView(db_path, default_game=game)
        self.addTab(self.history, "Lịch sử dự đoán")
        self.addTab(self._tab_data(), "Dữ liệu")
        self.setCurrentIndex(2)
        self.currentChanged.connect(self._on_tab)

    # ------------------------------------------------------------ dựng tab
    def _page(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 8, 24)
        v.setSpacing(8)
        return w, v

    def _tab_tests(self):
        w, v = self._page()
        v.addWidget(note(HONEST, "next-honest"))
        self.tests_head = section(f"{self.spec.name} — kiểm định tính ngẫu nhiên")
        v.addWidget(self.tests_head)
        self.tests_summary = note("", "chi-sentence")
        v.addWidget(self.tests_summary)
        self.tests_table = mini_table(["Kiểm định", "Thống kê", "p", "Kết luận", "Ý nghĩa"], 7)
        h = self.tests_table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(4, QHeaderView.Stretch)
        self.tests_table.setWordWrap(True)
        v.addWidget(self.tests_table)
        v.addWidget(note(
            "p là xác suất thấy mức lệch như vậy (hoặc hơn) nếu quay hoàn toàn ngẫu nhiên. "
            "Chạy nhiều kiểm định thì khoảng 1/20 sẽ có p < 0,05 do may — vì vậy có thêm hiệu chỉnh Bonferroni. "
            "Một kiểm định lệch không có nghĩa đoán được kỳ tới; xem tab Backtest."
        ))
        v.addStretch()
        return wrap_page_scroll(w)

    def _tab_stats(self):
        w, v = self._page()
        self.stats_head = section(self.spec.name)
        v.addWidget(self.stats_head)
        self.stats_sentence = note("", "chi-sentence")
        v.addWidget(self.stats_sentence)
        rr = QHBoxLayout()
        rr.addWidget(QLabel("Phạm vi:"))
        self._range_group = QButtonGroup(self)
        for label, val in (("Toàn bộ", None), ("100 kỳ gần", 100), ("500 kỳ gần", 500)):
            rb = QRadioButton(label)
            rb.setChecked(val is None)
            rb.toggled.connect(lambda on, x=val: on and self._set_range(x))
            self._range_group.addButton(rb)
            rr.addWidget(rb)
        rr.addStretch()
        v.addLayout(rr)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.cards = {}
        for i, (key, kick) in enumerate((("most", "NHIỀU NHẤT"), ("least", "ÍT NHẤT"),
                                         ("gap", "VẮNG LÂU NHẤT"), ("hot", "NÓNG NHẤT 100 KỲ GẦN"))):
            card, val, det = stat_card(kick)
            self.cards[key] = (val, det)
            grid.addWidget(card, 0, i)
        v.addLayout(grid)
        self.chart = BarChart()
        self.chart.setMinimumHeight(260)
        v.addWidget(self.chart)
        self.chart_legend = note("")
        v.addWidget(self.chart_legend)
        self.chart2 = BarChart()
        self.chart2.setMinimumHeight(220)
        self.chart2.setVisible(False)
        v.addWidget(self.chart2)
        self.chart2_note = note("")
        self.chart2_note.setVisible(False)
        v.addWidget(self.chart2_note)
        v.addWidget(section("Vắng lâu nhất (số kỳ chưa về)"))
        self.gap_table = mini_table(["Số", "Số kỳ chưa về", "Trung bình giữa hai lần về"], 8)
        v.addWidget(self.gap_table)
        v.addStretch()
        return wrap_page_scroll(w)

    def _tab_predict(self):
        w, v = self._page()
        self.card = NextDrawCard()
        self.card.model_changed.connect(self._on_model)
        v.addWidget(self.card)
        self.pred_status = note("Mở tab để tính trên dữ liệu hiện có.")
        v.addWidget(self.pred_status)
        v.addWidget(section("Dự đoán của từng mô hình (so sánh)"))
        cols = ["Mô hình", "Số dự đoán"]
        if self.spec.key == "lotto535":
            cols.append("Số ĐB")
        cols += ["TB trùng (backtest)", "Ngẫu nhiên", "p"]
        self.models_table = mini_table(cols, 5)
        h = self.models_table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        v.addWidget(self.models_table)
        v.addWidget(section("Luật chơi và xác suất thật"))
        for r in self.spec.rules:
            v.addWidget(note(r, "next-model"))
        self.odds_table = mini_table(["Hạng / cách chơi", "Xác suất mỗi vé"], len(self.spec.odds))
        self.odds_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.odds_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        fill_table(self.odds_table, [list(x) for x in self.spec.odds])
        fit_height(self.odds_table)
        v.addWidget(self.odds_table)
        v.addWidget(note(
            "Các mô hình: Tần suất (Bayes) — số ra nhiều được điểm cao; Gần đây — tần suất có trọng số giảm dần; "
            "Chu kỳ — số vắng lâu so với khoảng nghỉ trung bình; Markov — số hay theo sau các số của kỳ trước. "
            "Mỗi mô hình đều đã được kiểm walk-forward ở tab Backtest."
        ))
        v.addStretch()
        return wrap_page_scroll(w)

    def _tab_backtest(self):
        w, v = self._page()
        v.addWidget(section(f"{self.spec.name} — backtest walk-forward so với chọn ngẫu nhiên"))
        v.addWidget(note(
            "Mỗi kỳ, mô hình chỉ dùng các kỳ TRƯỚC đó để chọn số, rồi so với kết quả thật. "
            "p nhị thức một phía (H1: trùng nhiều hơn ngẫu nhiên). Dòng «Chọn ngẫu nhiên» là đối chứng: "
            "chính nó cũng có thể ra p nhỏ do may — dùng để hình dung mức dao động bình thường."
        ))
        self.bt_table = mini_table(["Mô hình", "Kỳ kiểm", "Trúng / lượt", "TB trùng/kỳ", "Ngẫu nhiên",
                                    "So với ngẫu nhiên", "p", "Kết luận"], 6)
        h = self.bt_table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(7, QHeaderView.Stretch)
        v.addWidget(self.bt_table)
        self.bt_bonus_head = section("Số đặc biệt (1–12): dự đoán 1 số mỗi kỳ")
        self.bt_bonus = mini_table(["Mô hình", "Kỳ kiểm", "Trúng", "Tỉ lệ", "Ngẫu nhiên", "p"], 5)
        self.bt_bonus.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        show = self.spec.key == "lotto535"
        self.bt_bonus_head.setVisible(show)
        self.bt_bonus.setVisible(show)
        v.addWidget(self.bt_bonus_head)
        v.addWidget(self.bt_bonus)
        self.bt_note = note("")
        v.addWidget(self.bt_note)
        v.addStretch()
        return wrap_page_scroll(w)

    def _tab_data(self):
        w, v = self._page()
        self.data_head = section(f"Dữ liệu đã lưu ({self.spec.name})")
        v.addWidget(self.data_head)
        self.data_info = note("")
        v.addWidget(self.data_info)
        if self.spec.fast:
            row = QHBoxLayout()
            row.addWidget(QLabel("Giữ dữ liệu:"))
            self.cap_box = QComboBox()
            for d in FAST_CAP_CHOICES:
                self.cap_box.addItem(f"{d} ngày gần nhất", d)
            self.cap_box.currentIndexChanged.connect(self._on_cap)
            row.addWidget(self.cap_box)
            row.addStretch()
            v.addLayout(row)
            v.addWidget(note(
                "Keno (~120 kỳ/ngày) và Bingo18 (159 kỳ/ngày) quay liên tục. Mặc định giữ 60 ngày "
                "(~7.000 kỳ Keno, ~9.500 kỳ Bingo18): đủ để kiểm định lệch vài phần trăm, tải ~1–1,5 MB mỗi lần, "
                "tính lại dưới 1 giây. Giới hạn áp dụng cho Keno và Bingo18; kỳ cũ hơn bị xoá khi cập nhật. "
                "Tăng giới hạn rồi bấm Cập nhật để tải thêm. Nguồn có lỗ hổng ở dữ liệu cũ (Keno 2022–2025 thiếu khoảng một nửa số kỳ)."
            ))
        self.data_table = mini_table(["Kỳ", "Ngày", "Kết quả", "Nguồn"], 12)
        h = self.data_table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        v.addWidget(self.data_table)
        v.addWidget(note("Nhập / dán tay khi nguồn lỗi (một hoặc nhiều dòng, hoặc dòng JSONL). Kỳ đã có sẽ không bị ghi đè."))
        self.paste = QPlainTextEdit()
        self.paste.setPlaceholderText("Ví dụ:\n" + MANUAL_EXAMPLES[self.game])
        self.paste.setFixedHeight(72)
        v.addWidget(self.paste)
        row = QHBoxLayout()
        row.addWidget(note(manual_hint(self.spec)), 1)
        b = QPushButton("Thêm kỳ")
        b.clicked.connect(self.add_manual)
        row.addWidget(b)
        v.addLayout(row)
        v.addStretch()
        return wrap_page_scroll(w)

    # ------------------------------------------------------------ dữ liệu / tính toán
    def header_status(self) -> str:
        conn = connect(self.db_path)
        try:
            s = draw_summary(conn, self.game)
            rows = conn.execute(
                "SELECT draw_id, draw_date, nums, bonus FROM vl_draw WHERE game=? ORDER BY CAST(draw_id AS INTEGER) DESC LIMIT 1",
                (self.game,),
            ).fetchone()
        finally:
            conn.close()
        if not s["n"]:
            return f"{self.spec.name}: chưa có dữ liệu. Bấm «Cập nhật dữ liệu» hoặc nhập tay ở tab Dữ liệu."
        import json

        d = {"nums": json.loads(rows["nums"]), "bonus": rows["bonus"]}
        return (f"{self.spec.name}  ·  {grp(s['n'])} kỳ đã lưu  ·  mới nhất {vn_date(s['last_date'])}  ·  "
                f"kỳ {rows['draw_id']}  ·  {format_draw(self.spec, d)}")

    def reload(self):
        """Gọi sau cập nhật/nhập tay: tải lại bảng dữ liệu, tính lại khi đang mở trang."""
        self._fill_data()
        self.analysis = None
        if self.isVisible():
            self.recompute()
        self.history.reload()

    def ensure_computed(self):
        if self.analysis is None and (self._worker is None or not self._worker.isRunning()):
            self.recompute()

    def recompute(self):
        if self._worker and self._worker.isRunning():
            return
        self.pred_status.setText("Đang tính (chạy nền)…")
        self._worker = _Worker(self.db_path, self.game)
        self._worker.ok.connect(self._on_ok)
        self._worker.fail.connect(lambda e: self.pred_status.setText("Không tính được: " + e))
        self._worker.start()

    def wait_worker(self, ms: int = 20000):
        if self._worker is not None:
            self._worker.wait(ms)

    def showEvent(self, e):
        super().showEvent(e)
        self.ensure_computed()
        if not self.data_table.rowCount():
            self._fill_data()

    def _on_tab(self, idx: int):
        if idx == 4:
            self.history.reload()

    def _on_ok(self, res):
        a, saved = res
        self.analysis = a
        self._saved_last = saved
        self._fill_all()
        self.history.reload()

    def _fill_all(self):
        a = self.analysis
        if a is None:
            return
        self._fill_tests(a)
        self._fill_stats()
        self._fill_predict(a)
        self._fill_backtest(a)

    # ------------------------------------------------------------ kiểm định
    def _fill_tests(self, a: GameAnalysis):
        n = a.series.n
        span = f"{vn_date(a.series.dates[0])} → {vn_date(a.series.dates[-1])}" if n else ""
        self.tests_head.setText(f"{self.spec.name} — kiểm định tính ngẫu nhiên trên {grp(n)} kỳ ({span})")
        self.tests_summary.setText(tests_summary(a.tests))
        rows = []
        for t in a.tests:
            rows.append([t.name, t.statistic, p_text(t.p_value), t.verdict, t.explain])
        fill_table(self.tests_table, rows)
        fit_height(self.tests_table)

    # ------------------------------------------------------------ thống kê
    def _set_range(self, val):
        self._range = val
        self._fill_stats()

    def _fill_stats(self):
        a = self.analysis
        if a is None:
            return
        spec = self.spec
        s = tail(a.series, self._range)
        st = pattern_stats(s)
        n = st["n"]
        rng = "toàn bộ" if not self._range else f"{self._range} kỳ gần"
        self.stats_head.setText(f"{spec.name} — {grp(n)} kỳ ({rng}) · {spec.schedule_text()}")
        chi = a.tests[0] if a.tests else None
        if chi and chi.p_value is not None:
            if chi.p_value >= 0.05:
                self.stats_sentence.setText(
                    f"Tần suất các số lệch khỏi mức đều trong phạm vi ngẫu nhiên thông thường "
                    f"(chi-bình phương trên toàn bộ dữ liệu, {format_p(chi.p_value)}).")
            else:
                self.stats_sentence.setText(
                    f"Tần suất lệch khỏi mức đều nhiều hơn thường gặp ({format_p(chi.p_value)}, toàn bộ dữ liệu). "
                    "Điều này không có nghĩa kỳ tới có thể đoán được — xem Backtest.")
        e = st["expected"]

        def card(key, items, detail_fn):
            val, det = self.cards[key]
            if not items:
                val.setText("—")
                det.setText("")
                return
            val.setText(", ".join(x for x, _ in items[:3]))
            det.setText(detail_fn(items[0]))

        card("most", st["most"], lambda it: f"{it[0]}: {it[1]} lần · kỳ vọng {format_vn(e, 1)}")
        card("least", st["least"], lambda it: f"{it[0]}: {it[1]} lần · kỳ vọng {format_vn(e, 1)}")
        card("gap", st["gaps"], lambda it: f"{it[0]}: {it[1]} kỳ chưa về · TB {format_vn(st['mean_gap'], 1)}")
        card("hot", st["hot"], lambda it: f"{it[0]}: {it[1]} lần / {st['recent_n']} kỳ · kỳ vọng {format_vn(st['recent_expected'], 1)}")
        legend = ("Trục đứng bắt đầu từ 0. Cột cam: nhiều hơn kỳ vọng, cột xanh lam: ít hơn; "
                  "đường gạch: mức kỳ vọng nếu quay đều. Lệch nhỏ quanh đường gạch là bình thường.")
        if spec.kind == "3d":
            dig = st["digits"]
            vals = list(dig[0]) + list(dig[1]) + list(dig[2])
            labels = [f"{p}{d}" for p in ("T", "C", "Đ") for d in range(10)]
            self.chart.set_data(vals, labels, dig[0].sum() / 10,
                                caption="Chữ số theo hàng: T = trăm, C = chục, Đ = đơn vị (mọi giải)")
            self.chart_legend.setText(legend + " Với 1.000 bộ ba số, biểu đồ từng số quá dày nên hiển thị theo chữ số từng hàng.")
        else:
            counts = st["counts"]
            labels = [spec.label(i + spec.offset) for i in range(spec.n_symbols)]
            self.chart.set_data(list(counts), labels, e, caption=f"Số lần ra của từng số ({rng})")
            self.chart_legend.setText(legend)
        if spec.kind == "bingo":
            tp = bingo_total_probs()
            tot = st["totals"]
            self.chart2.set_data([c for _, c, _ in tot], [str(s_) for s_, _, _ in tot], [tp[s_] * n for s_, _, _ in tot],
                                 caption="Tổng 3 số (3–18) so với xác suất đúng")
            l = st["lhn"]
            self.chart2_note.setText(
                f"Nhỏ (≤ 9): {grp(l['Nhỏ'])} kỳ ({format_vn(100 * l['Nhỏ'] / max(n, 1), 1)}%, kỳ vọng 37,5%) · "
                f"Hòa (10–11): {grp(l['Hòa'])} ({format_vn(100 * l['Hòa'] / max(n, 1), 1)}%, kỳ vọng 25%) · "
                f"Lớn (≥ 12): {grp(l['Lớn'])} ({format_vn(100 * l['Lớn'] / max(n, 1), 1)}%, kỳ vọng 37,5%).")
            self.chart2.setVisible(True)
            self.chart2_note.setVisible(True)
        elif spec.key == "lotto535" and "bonus_counts" in st:
            bc = st["bonus_counts"]
            self.chart2.set_data(list(bc), [f"{i:02d}" for i in range(1, 13)], n / 12, caption="Số đặc biệt (01–12)")
            self.chart2_note.setText("Số đặc biệt quay riêng từ 12 số; kỳ vọng mỗi số 1/12 số kỳ.")
            self.chart2.setVisible(True)
            self.chart2_note.setVisible(True)
        fill_table(self.gap_table, [[x, c, format_vn(st["mean_gap"], 1)] for x, c in st["gaps"]], 0)

    # ------------------------------------------------------------ dự đoán
    def _on_model(self, key: str):
        self._model = key
        if self.analysis:
            self._fill_card(self.analysis)

    def _target_text(self, a: GameAnalysis) -> str:
        t = a.target
        if t is None:
            return "Chưa có dữ liệu."
        if t.date:
            return f"Kỳ {t.draw_id}  ·  {vn_date(t.date)}  ·  {t.time}   (sau kỳ {t.after_id} ngày {vn_date(t.after_date)})"
        return f"Kỳ #{t.draw_id} — {t.note}"

    def _groups(self, pred) -> list:
        spec = self.spec
        labs = [spec.label(s) for s in pred.symbols]
        if spec.key == "power655":
            return [("6 số", labs, "ball")]
        if spec.key == "lotto535":
            return [("5 số chính", labs, "ball"), ("Số đặc biệt", [spec.label(pred.bonus)] if pred.bonus else [], "ball-bonus")]
        if spec.kind == "3d":
            cap1 = "Số 1–5" if spec.key == "max3dpro" else "Số 1–5\n(3D: số 1; 3D+: số 1–2)"
            return [(cap1, labs[:5], "ball"), ("Số 6–10", labs[5:], "ball")]
        if spec.kind == "keno":
            return [("10 số (bậc 10)", labs[:5], "ball"), ("", labs[5:], "ball")]
        if spec.kind == "bingo":
            return [("Chọn 1 số (1–6)", labs, "ball")]
        return [("", labs, "ball")]

    def _fill_card(self, a: GameAnalysis):
        spec = self.spec
        if not a.predictions:
            self.card.set_empty(spec.name, "Chưa có dữ liệu — bấm «Cập nhật dữ liệu» hoặc nhập tay ở tab Dữ liệu.")
            return
        key = self._model if self._model in a.predictions else DEFAULT_MODEL
        self.card.set_models([(k, MODEL_LABELS[k]) for k in a.predictions], key)
        pred = a.predictions[key]
        unit = "bộ ba số" if spec.kind == "3d" else "số"
        honest = honest_line(bt_row(a, key), spec.k_pred, unit)
        if spec.key == "lotto535" and a.bonus_backtest:
            b = next((r for r in a.bonus_backtest if r.key == key), None)
            if b:
                honest += (f" Số đặc biệt: trúng {format_vn(100 * b.hit_rate, 1)}% kỳ "
                           f"(ngẫu nhiên 8,3%, {p_label(b.p_value)}).")
        saved = ("Đã lưu vào «Lịch sử dự đoán» (giữ bản đầu tiên cho kỳ này)."
                 if a.target else "")
        self.card.set_content(
            spec.name,
            self._target_text(a),
            self._groups(pred),
            f"Mô hình: {pred.label} · tính trên {grp(a.series.n)} kỳ đã có. {saved}",
            honest,
        )

    def _fill_predict(self, a: GameAnalysis):
        self._fill_card(a)
        spec = self.spec
        rows = []
        for key, pred in a.predictions.items():
            bt = bt_row(a, key)
            row = [pred.label, " ".join(spec.label(s) for s in pred.symbols)]
            if spec.key == "lotto535":
                row.append(spec.label(pred.bonus) if pred.bonus else "—")
            row += [format_vn(bt.mean_hits, 3) if bt else "—", format_vn(spec.chance_matches, 3),
                    p_text(bt.p_value) if bt else "—"]
            rows.append(row)
        fill_table(self.models_table, rows)
        fit_height(self.models_table)
        self.pred_status.setText(
            f"Tính trên {grp(a.series.n)} kỳ. Mỗi mô hình chọn {spec.k_pred} "
            f"{'bộ ba số' if spec.kind == '3d' else 'số'}; chọn ngẫu nhiên trung bình trùng "
            f"{format_vn(spec.chance_matches, 3)} mỗi kỳ.")

    def _fill_backtest(self, a: GameAnalysis):
        rows = []
        for r in a.backtest:
            ratio = r.mean_hits / r.chance_mean if r.chance_mean else 0
            pv = r.p_value
            concl = "không tốt hơn ngẫu nhiên" if pv >= 0.05 else "nhỉnh hơn trên mẫu cũ — có thể do may"
            if r.key == "random":
                concl = "đối chứng (" + concl + ")"
            rows.append([r.label, grp(r.n_trials), f"{grp(r.hits)} / {grp(r.opportunities)}",
                         format_vn(r.mean_hits, 3), format_vn(r.chance_mean, 3),
                         f"{'+' if ratio >= 1 else '−'}{format_vn(abs(ratio - 1) * 100, 1)}%",
                         p_text(pv), concl])
        fill_table(self.bt_table, rows)
        fit_height(self.bt_table)
        brow = []
        for r in a.bonus_backtest:
            brow.append([r.label, grp(r.n_trials), grp(r.hits), f"{format_vn(100 * r.hit_rate, 1)}%", "8,3%",
                         p_text(r.p_value)])
        fill_table(self.bt_bonus, brow)
        if brow:
            fit_height(self.bt_bonus)
        k = len([r for r in a.backtest if r.key != "random"])
        self.bt_note.setText(
            f"Đã thử {k} mô hình trên cùng dữ liệu: với ngưỡng 0,05, xác suất có ít nhất một mô hình «đạt» chỉ do may "
            f"là khoảng {format_vn(100 * (1 - 0.95 ** k), 0)}%. Ngưỡng Bonferroni: {format_vn(0.05 / k, 4)}. "
            "Kết quả quá khứ không bảo đảm kỳ tới.")

    # ------------------------------------------------------------ tab dữ liệu
    def _fill_data(self):
        conn = connect(self.db_path)
        try:
            rows = load_draws(conn, self.game)
            s = draw_summary(conn, self.game)
            cap = get_fast_cap_days(conn) if self.spec.fast else None
        finally:
            conn.close()
        if self.spec.fast:
            self.cap_box.blockSignals(True)
            i = self.cap_box.findData(cap)
            self.cap_box.setCurrentIndex(max(0, i))
            self.cap_box.blockSignals(False)
        if s["n"]:
            span = s["last_id"] - s["first_id"] + 1 if s["first_id"] is not None else s["n"]
            miss = span - s["n"]
            self.data_head.setText(f"Dữ liệu đã lưu ({self.spec.name}) — {grp(s['n'])} kỳ, "
                                   f"{vn_date(s['first_date'])} → {vn_date(s['last_date'])}")
            info = f"Nguồn: {self.spec.sources_note}"
            info += f" Đang có kỳ {s['first_id']}–{s['last_id']}"
            info += f", thiếu {grp(miss)} kỳ trong khoảng này." if miss > 0 else ", liên tục không thiếu kỳ."
            self.data_info.setText(info)
        else:
            self.data_head.setText(f"Dữ liệu đã lưu ({self.spec.name}) — chưa có")
            self.data_info.setText(f"Nguồn: {self.spec.sources_note} Bấm «Cập nhật dữ liệu» để tải, hoặc dán tay bên dưới.")
        show = list(reversed(rows))[:300]
        fill_table(self.data_table, [[r["draw_id"], vn_date(r["draw_date"]), format_draw(self.spec, r),
                                      r["source"].replace("github:", "GitHub ")] for r in show], 0)

    def _on_cap(self):
        days = self.cap_box.currentData()
        conn = connect(self.db_path)
        try:
            set_fast_cap_days(conn, days)
            pruned = 0
            for g, sp in GAMES.items():
                if sp.fast:
                    pruned += prune_fast(conn, g, days)
            conn.commit()
        finally:
            conn.close()
        msg = f"Giữ {days} ngày gần nhất cho Keno và Bingo18."
        if pruned:
            msg += f" Đã xoá {grp(pruned)} kỳ cũ hơn."
        msg += " Muốn có thêm ngày cũ: bấm «Cập nhật dữ liệu»."
        QMessageBox.information(self, "Giới hạn dữ liệu", msg)
        self.reload()

    def add_manual(self):
        text = self.paste.toPlainText()
        try:
            rows = parse_manual(self.spec, text)
        except DrawError as e:
            QMessageBox.warning(self, "Dữ liệu không hợp lệ", str(e))
            return
        if not rows:
            QMessageBox.information(self, "Nhập tay", "Chưa có dòng nào để thêm.")
            return
        conn = connect(self.db_path)
        try:
            added = insert_many(conn, self.game, rows, "manual")
            from xsxs.vl_update import fix_slots

            fix_slots(conn, self.game)
            n_res = reconcile_predictions(conn)
            conn.commit()
        finally:
            conn.close()
        skipped = len(rows) - added
        msg = f"Đã lưu {added} kỳ (nguồn: nhập tay)."
        if skipped:
            msg += f" {skipped} kỳ đã có sẵn, không ghi đè."
        if n_res:
            msg += f" Đã đối chiếu {n_res} dự đoán."
        QMessageBox.information(self, "Nhập tay", msg)
        if added:
            self.paste.clear()
        self.reload()
