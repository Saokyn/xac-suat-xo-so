# -*- coding: utf-8 -*-
"""Tab «Mô hình chứng khoán»: thẻ dự đoán đồng thuận + bảng điểm dễ đọc."""
from __future__ import annotations

import time

from PySide6.QtCore import QThread, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from xsxs import stock_models as sm
from xsxs.db import connect
from xsxs.ui.scrollpage import wrap_page_scroll
from xsxs.ui.vl_widgets import BarChart, NextDrawCard, note, section, vn_date

TAB_TITLE = "Mô hình chứng khoán"

BADGE = {
    sm.VERDICT_REAL: ("#DDEFE6", "#1F5C4D", "✔ "),
    sm.VERDICT_LUCK: ("#F8EBD0", "#7A5200", "≈ "),
    sm.VERDICT_SAME: ("#ECEBE7", "#55544F", "= "),
    sm.VERDICT_WORSE: ("#F5DEDE", "#8A2F2F", "↓ "),
}

SUB_LABELS = {"mn_lo2": "Lô 2 số GĐB", "mn_gdb6": "GĐB 6 chữ số"}

HOW_TO_READ = (
    "<b>Cách đọc bảng:</b> mỗi dòng là một cách chọn số. «TB trùng» là kết quả thật khi cho mô hình "
    "dự đoán lần lượt từng kỳ trong quá khứ, chỉ được nhìn các kỳ trước đó (backtest walk-forward). "
    "«Ngẫu nhiên» là mức trung bình nếu bốc thăm. Vì thử nhiều mô hình cùng lúc, cột p đã được "
    "<b>hiệu chỉnh Holm</b> — chỉ khi p sau hiệu chỉnh dưới 0,05 mới gọi là «Tốt hơn thật»."
)
WHY = (
    "<b>Vì sao chạy song song nhiều mô hình vẫn không đoán trúng hơn?</b><br>"
    "• Mỗi kỳ quay là độc lập: lồng cầu không «nhớ» số nào vừa ra, khác với giá cổ phiếu có người mua bán.<br>"
    "• Mô hình chứng khoán tìm xu hướng; trong xổ số xu hướng chỉ là dao động ngẫu nhiên nên đổi chiều liên tục.<br>"
    "• Thử càng nhiều cách thì càng dễ có một cách «nhỉnh hơn» do may — ngay cả dòng bốc thăm ngẫu nhiên "
    "cũng có thể như vậy. Đó là lý do phải hiệu chỉnh."
)


def _num(x: float, nd: int) -> str:
    return f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_value(key: str, x: float) -> str:
    if key == "mn_lo2":
        return _num(100 * x, 1) + "%"
    if key == "mn_gdb6":
        return _num(x, 3)
    return _num(x, 2)


def fmt_diff(key: str, d: float) -> str:
    s = "+" if d > 0 else ("−" if d < 0 else "±")
    if key == "mn_lo2":
        return s + _num(abs(100 * d), 1) + " điểm %"
    return s + (_num(abs(d), 3))


def unit_text(key: str) -> str:
    return {
        "mega": "số trùng trong 6 số mỗi kỳ",
        "power655": "số trùng trong 6 số mỗi kỳ",
        "lotto535": "số trùng trong 5 số mỗi kỳ",
        "max3d": "lần chữ số dự đoán đúng hàng trong 20 số giải mỗi kỳ (3 hàng)",
        "max3dpro": "lần chữ số dự đoán đúng hàng trong 20 số giải mỗi kỳ (3 hàng)",
        "mn_lo2": "tỉ lệ đài có lô GĐB (2 số cuối) nằm trong 10 số dự đoán",
        "mn_gdb6": "chữ số đúng hàng trên 6 chữ số GĐB, tính mỗi đài",
    }[key]


def honest_line(res: sm.StockResult, row: sm.Row) -> str:
    n = f"{res.n_trials:,}".replace(",", ".")
    ptxt = sm.fmt_p(row.p_holm) + " sau hiệu chỉnh" if row.p_holm is not None else sm.fmt_p(row.p)
    return (f"Backtest {n} kỳ (từ {vn_date(res.first_trial)}): {fmt_value(res.key, row.mean)} so với "
            f"bốc ngẫu nhiên {fmt_value(res.key, row.chance)} ({unit_text(res.key)}) — "
            f"{row.verdict.lower()} ({ptxt}).")


def badge(verdict: str) -> QLabel:
    bg, fg, icon = BADGE.get(verdict, BADGE[sm.VERDICT_SAME])
    lab = QLabel(icon + verdict)
    lab.setAlignment(Qt.AlignCenter)
    lab.setWordWrap(True)
    lab.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:10px; padding:3px 8px; "
                      f"font-weight:700; font-size:12px;")
    return lab


class StockWorker(QThread):
    ok = Signal(object)
    fail = Signal(str)

    def __init__(self, db_path: str, key: str, save: bool = True):
        super().__init__()
        self.db_path, self.key, self.save = db_path, key, save

    def run(self):
        try:
            t0 = time.perf_counter()
            conn = connect(self.db_path)
            try:
                res = sm.compute(conn, self.key)
                info, saved = (None, False)
                if res is not None:
                    info = sm.next_info(conn, res)
                    if self.save:
                        info, saved = sm.save_ensemble(conn, res)
            finally:
                conn.close()
            self.ok.emit((self.key, res, info, saved, time.perf_counter() - t0))
        except Exception as e:  # pragma: no cover
            self.fail.emit(f"{self.key}: {e}")


class StockModelPage(QWidget):
    """Một tab; page_key ∈ {'mega','mn','power655','lotto535','max3d','max3dpro'}."""

    computed = Signal(str)

    def __init__(self, db_path: str, page_key: str, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.page_key = page_key
        self.keys = sm.problems_for_page(page_key)
        self.current = self.keys[0]
        self.results: dict = {}
        self.infos: dict = {}
        self.elapsed: dict = {}
        self.workers: dict = {}
        self.selected_model = "ensemble"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 8, 24)
        v.setSpacing(10)
        self.sub_group = None
        if len(self.keys) > 1:
            row = QHBoxLayout()
            row.addWidget(QLabel("Xem:"))
            self.sub_group = QButtonGroup(self)
            self.sub_group.setExclusive(True)
            for i, k in enumerate(self.keys):
                b = QPushButton(SUB_LABELS.get(k, k))
                b.setCheckable(True)
                b.setChecked(i == 0)
                b.setMinimumHeight(30)
                b.setStyleSheet("QPushButton { padding: 4px 14px; } QPushButton:checked { background: #1F5C4D; "
                                "color: white; font-weight: 700; border-radius: 6px; }")
                self.sub_group.addButton(b, i)
                row.addWidget(b)
            row.addStretch()
            self.sub_group.idClicked.connect(self._on_sub)
            v.addLayout(row)
        self.banner = QLabel("Đang chuẩn bị…")
        self.banner.setWordWrap(True)
        self.banner.setTextFormat(Qt.RichText)
        v.addWidget(self.banner)
        self.card = NextDrawCard()
        self.card.model_changed.connect(self._on_model)
        self.card.model_box.setMinimumWidth(300)
        v.addWidget(self.card)
        v.addWidget(section("Bảng điểm: mô hình nào đoán tốt hơn bốc thăm?"))
        how = note(HOW_TO_READ, "policy-note")
        how.setTextFormat(Qt.RichText)
        v.addWidget(how)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Mô hình — ý tưởng", "TB trùng", "Ngẫu nhiên", "Chênh", "p sau hiệu chỉnh", "Kết luận"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setWordWrap(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c, wdt in ((1, 82), (2, 86), (3, 92), (4, 112), (5, 178)):
            hh.setSectionResizeMode(c, QHeaderView.Fixed)
            self.table.setColumnWidth(c, wdt)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.table)
        self.unit_note = note("", "subtitle")
        v.addWidget(self.unit_note)
        self.chart = BarChart()
        self.chart.setMinimumHeight(220)
        v.addWidget(self.chart)
        why = note(WHY, "next-honest")
        why.setTextFormat(Qt.RichText)
        v.addWidget(why)
        self.method = note("", "subtitle")
        self.method.setTextFormat(Qt.RichText)
        v.addWidget(self.method)
        v.addStretch()
        outer.addWidget(wrap_page_scroll(inner))
        self._set_banner("info", "Mở tab để tính — chạy nền, không làm đứng ứng dụng.")
        self.card.set_empty(self._game_title(), "Đang tính…")

    # ------------------------------------------------------------ tính toán
    def ensure_computed(self) -> None:
        for k in self.keys:
            if k not in self.results and k not in self.workers:
                self._start(k)

    def reload(self) -> None:
        self.results.clear()
        self.infos.clear()
        if self.isVisible():
            self.ensure_computed()

    def busy(self) -> bool:
        return bool(self.workers)

    def wait_all(self, ms: int = 120000) -> None:
        from PySide6.QtCore import QCoreApplication
        t0 = time.perf_counter()
        while self.workers and (time.perf_counter() - t0) * 1000 < ms:
            for w in list(self.workers.values()):
                w.wait(50)
            QCoreApplication.processEvents()

    def _start(self, key: str) -> None:
        w = StockWorker(self.db_path, key)
        w.ok.connect(self._done)
        w.fail.connect(self._fail)
        self.workers[key] = w
        if key == self.current:
            self._set_banner("info", "Đang chạy 6 mô hình + đồng thuận trên toàn bộ dữ liệu (chạy nền)…")
        w.start()

    def _done(self, payload):
        key, res, info, saved, el = payload
        w = self.workers.pop(key, None)
        if w is not None:
            w.deleteLater()
        self.results[key] = res
        self.infos[key] = (info, saved)
        self.elapsed[key] = el
        if key == self.current:
            self._render()
        self.computed.emit(key)

    def _fail(self, msg: str):
        key = msg.split(":", 1)[0]
        w = self.workers.pop(key, None)
        if w is not None:
            w.deleteLater()
        if key == self.current:
            self._set_banner("warn", "Không tính được: " + msg)

    # ------------------------------------------------------------ hiển thị
    def _on_sub(self, idx: int):
        self.current = self.keys[idx]
        if self.current in self.results:
            self._render()
        else:
            self.card.set_empty(self._game_title(), "Đang tính…")
            self.ensure_computed()

    def _on_model(self, key: str):
        self.selected_model = key
        self._render_card()

    def _game_title(self) -> str:
        return f"{sm.PROBLEM_TITLES[self.current]} · mô hình chứng khoán"

    def _set_banner(self, kind: str, text: str):
        bg, fg = {"ok": ("#DDEFE6", "#1F5C4D"), "warn": ("#F8EBD0", "#5C4A1F"),
                  "info": ("#ECEBE7", "#3A3935"), "grey": ("#ECEBE7", "#2E2D2A")}[kind]
        self.banner.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:8px; padding:10px 14px; "
                                  f"font-size:14px;")
        self.banner.setText(text)

    def _render(self):
        res = self.results.get(self.current)
        if res is None:
            self._set_banner("warn", "Chưa đủ dữ liệu để chạy mô hình cho trò này.")
            self.card.set_empty(self._game_title(), "Chưa đủ dữ liệu.")
            self.table.setRowCount(0)
            return
        tested = [r for r in res.rows if r.key in sm.TESTED]
        if any(r.verdict == sm.VERDICT_REAL for r in tested):
            kind = "ok"
        elif any(r.verdict == sm.VERDICT_LUCK for r in tested):
            kind = "warn"
        else:
            kind = "grey"
        self._set_banner(kind, f"<b>Kết luận nhanh:</b> {res.headline}")
        self._render_card()
        self._render_table(res)
        vals = [r.mean for r in res.rows]
        labels = [sm.MODEL_SHORT[r.key] for r in res.rows]
        scale = 100.0 if res.key == "mn_lo2" else 1.0
        self.chart.set_data([x * scale for x in vals], labels, res.rows[0].chance * scale,
                            caption=f"Trung bình mỗi kỳ — đường gạch là mức bốc ngẫu nhiên "
                                    f"({fmt_value(res.key, res.rows[0].chance)})",
                            unit="%" if res.key == "mn_lo2" else "")
        self.unit_note.setText(f"Đơn vị: {unit_text(res.key)}. Các cột gần như bằng nhau và sát đường "
                               f"gạch — nghĩa là không mô hình nào tách khỏi may rủi.")
        el = self.elapsed.get(self.current, res.seconds)
        n = f"{res.n_draws:,}".replace(",", ".")
        self.method.setText(
            f"Dữ liệu: {n} kỳ đến {vn_date(res.last_date)}; backtest {res.n_trials:,} kỳ".replace(",", ".")
            + f". Kiểm định một phía so với bốc ngẫu nhiên (z, phương sai chính xác), hiệu chỉnh Holm cho "
            f"{len(sm.TESTED)} cách thử trong trò này (dòng ngẫu nhiên chỉ để đối chứng, không tính). "
            f"«Chọn mô hình tốt nhất» chỉ dùng kết quả các kỳ trước (lồng walk-forward). "
            f"Thời gian tính: {_num(res.seconds, 1)} giây (cả tải dữ liệu: {_num(el, 1)} giây).")

    def _render_card(self):
        res = self.results.get(self.current)
        if res is None:
            return
        info, saved = self.infos.get(self.current, (None, False))
        items = [(r.key, sm.MODEL_NAMES[r.key]) for r in res.rows if r.key in sm.TESTED]
        if self.selected_model not in sm.TESTED:
            self.selected_model = "ensemble"
        self.card.set_models(items, self.selected_model)
        row = res.row(self.selected_model)
        groups = []
        key = res.key
        if key in ("max3d", "max3dpro", "mn_gdb6"):
            num = "".join(sub[0] for sub in row.picks)
            groups.append(("Số ghép từ chữ số mạnh nhất mỗi hàng", [num], "ball-bonus"))
            per = " · ".join(f"{n.replace('Hàng ', '')} {sub[0]}" for n, sub in zip(res.sub_names, row.picks))
            extra_line = f"Chữ số mỗi hàng: {per}. "
        elif key == "mn_lo2":
            nums = sorted(row.picks[0])
            groups.append(("10 số lô (2 số cuối GĐB)", nums[:5], "ball"))
            groups.append(("", nums[5:], "ball"))
            extra_line = ""
        else:
            groups.append((f"{res.k_total} số", sorted(row.picks[0]), "ball"))
            extra_line = ""
        groups = [g for g in groups if g[1]]
        if info is not None:
            when = vn_date(info.target_date) + (f" · {info.target_time}" if info.target_time else "")
            if info.game in ("mn_lo2", "mn_gdb6"):
                target = f"Ngày {when} · {info.caption}"
            else:
                target = f"{info.caption} · {when}"
        else:
            target = "Kỳ tới"
        line = f"<b>{sm.MODEL_NAMES[row.key]}:</b> {sm.MODEL_EXPLAIN[row.key]} {extra_line}"
        if row.note:
            line += f"<br>{row.note}."
        if row.key == "ensemble":
            line += ("<br>✔ Đã lưu vào «Lịch sử dự đoán» để đối chiếu khi có kết quả." if saved else
                     "<br>Bộ số đồng thuận cho kỳ này đã có trong «Lịch sử dự đoán» (giữ bản lưu đầu tiên).")
        self.card.model_line.setTextFormat(Qt.RichText)
        self.card.set_content(self._game_title(), target, groups, line, honest_line(res, row))

    def _render_table(self, res: sm.StockResult):
        rows = res.rows
        t = self.table
        for i in range(t.rowCount()):
            for j in range(t.columnCount()):
                old = t.cellWidget(i, j)
                if old is not None:
                    old.hide()
        t.clearContents()
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            name = QLabel(f"<b>{r.name}</b><br><span style='color:#6B6A64'>{r.explain}</span>")
            name.setTextFormat(Qt.RichText)
            name.setWordWrap(True)
            name.setContentsMargins(8, 4, 8, 4)
            if r.key == "ensemble":
                name.setStyleSheet("background:#F1F7F4;")
            t.setCellWidget(i, 0, name)
            diff = r.mean - r.chance
            ph = "đối chứng" if r.p_holm is None else sm.fmt_p(r.p_holm).replace("p = ", "").replace("p ", "")
            vals = [fmt_value(res.key, r.mean), fmt_value(res.key, r.chance), fmt_diff(res.key, diff), ph]
            for j, txt in enumerate(vals, start=1):
                lab = QLabel(txt)
                lab.setAlignment(Qt.AlignCenter)
                if j == 4 and r.p_holm is not None:
                    lab.setToolTip(f"p gốc (chưa hiệu chỉnh): {sm.fmt_p(r.p)}")
                t.setCellWidget(i, j, lab)
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(6, 4, 6, 4)
            hl.addWidget(badge(r.verdict), 1, Qt.AlignVCenter)
            t.setCellWidget(i, 5, holder)
        self._fit_rows()

    def _fit_rows(self):
        t = self.table
        w0 = max(200, t.columnWidth(0) - 16)
        total = t.horizontalHeader().sizeHint().height() + 2 * t.frameWidth() + 4
        for i in range(t.rowCount()):
            wdg = t.cellWidget(i, 0)
            h = max(46, wdg.heightForWidth(w0) + 8 if wdg else 46)
            t.setRowHeight(i, h)
            total += h
        t.setMinimumHeight(total)
        t.setMaximumHeight(total)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.table.rowCount():
            QTimer.singleShot(0, self._fit_rows)
