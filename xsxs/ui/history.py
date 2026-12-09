# -*- coding: utf-8 -*-
"""Tab «Lịch sử dự đoán»: mọi dự đoán đã lưu, đối chiếu kết quả thực tế, tóm tắt so với ngẫu nhiên."""
from __future__ import annotations

import re

from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from xsxs.db import connect
from xsxs.games import HISTORY_GAMES
from xsxs.stats_mega import format_p, format_vn
from xsxs.ui.scrollpage import wrap_page_scroll
from xsxs.ui.vl_widgets import fill_table, fit_height, mini_table, note, section, vn_date
from xsxs.vl_store import history_summary, list_predictions, reconcile_predictions

POLICY = (
    "Mỗi (trò, kỳ, mô hình) chỉ lưu bản dự đoán ĐẦU TIÊN, không ghi đè khi tính lại. "
    "Lý do: bản đầu được tạo khi chưa biết gì về kỳ đó; nếu cho cập nhật, một lần tính lại "
    "sau giờ quay có thể «sửa» cho khớp và làm tỉ lệ trùng đẹp giả tạo."
)

HIT = "background:#CDEBD3; color:#14532D; font-weight:700; padding:1px 3px; border-radius:3px;"
MISS = "color:#1F1F1C;"


def _local(ts: str | None) -> str:
    if not ts:
        return ""
    try:
        d = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone()
        return d.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return ts


def _chips(values: list[str], hits: set[str]) -> str:
    parts = []
    for v in values:
        style = HIT if v in hits else MISS
        parts.append(f"<span style='{style}'>{v}</span>")
    return "&nbsp; ".join(parts)


class PredictionHistoryView(QWidget):
    def __init__(self, db_path: str, default_game: str | None = None, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 8, 24)
        v.setSpacing(8)
        v.addWidget(note(POLICY, "policy-note"))
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Trò:"))
        self.game_box = QComboBox()
        self.game_box.addItem("Tất cả", None)
        for k, name in HISTORY_GAMES.items():
            self.game_box.addItem(name, k)
        if default_game:
            i = self.game_box.findData(default_game)
            if i >= 0:
                self.game_box.setCurrentIndex(i)
        self.game_box.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.game_box)
        bar.addWidget(QLabel("Mô hình:"))
        self.model_box = QComboBox()
        self.model_box.addItem("Tất cả", None)
        self.model_box.currentIndexChanged.connect(self.reload)
        self.model_box.setMinimumWidth(180)
        bar.addWidget(self.model_box)
        bar.addWidget(QLabel("Hiện:"))
        self.status_box = QComboBox()
        self.status_box.addItem("Tất cả", None)
        self.status_box.addItem("Đã có kết quả", "done")
        self.status_box.addItem("Đang chờ kết quả", "pending")
        self.status_box.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.status_box)
        bar.addStretch()
        self.btn = QPushButton("Đối chiếu lại")
        self.btn.clicked.connect(self.reconcile_and_reload)
        bar.addWidget(self.btn)
        v.addLayout(bar)

        v.addWidget(section("Tóm tắt: trung bình số trùng so với chọn ngẫu nhiên"))
        self.summary = mini_table(["Trò", "Mô hình", "Kỳ đã đối chiếu", "TB trùng", "Ngẫu nhiên", "Kết luận"], 4)
        hh = self.summary.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.Stretch)
        self.summary.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        self.summary_note = note("")
        v.addWidget(self.summary_note)

        v.addWidget(section("Các dự đoán đã lưu (mới nhất trước)"))
        self.table = mini_table(["Trò", "Kỳ", "Ngày quay", "Mô hình", "Số dự đoán", "Kết quả thực tế", "Trùng", "Tạo lúc"], 12)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(4, QHeaderView.Stretch)
        h.setSectionResizeMode(5, QHeaderView.Stretch)
        # Tên mô hình có thể dài (GĐB 6 chữ số…): cố định bề rộng, chữ dài bị rút gọn, đủ tên ở tooltip.
        h.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 150)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.verticalHeader().setDefaultSectionSize(30)
        v.addWidget(self.table)
        self.count_note = note("")
        v.addWidget(self.count_note)
        outer.addWidget(wrap_page_scroll(inner))
        self._models_loaded_for = object()

    def set_game(self, game: str | None):
        i = self.game_box.findData(game)
        if i >= 0:
            self.game_box.setCurrentIndex(i)

    def reconcile_and_reload(self):
        conn = connect(self.db_path)
        try:
            n = reconcile_predictions(conn)
            conn.commit()
        finally:
            conn.close()
        self.reload()
        self.count_note.setText(self.count_note.text() + (f"  Vừa đối chiếu thêm {n} dự đoán." if n else ""))

    def _refresh_models(self, conn, game):
        q = "SELECT DISTINCT model, model_label FROM prediction_log"
        args = []
        if game:
            q += " WHERE game=?"
            args.append(game)
        rows = conn.execute(q + " ORDER BY model", args).fetchall()
        sig = (game, tuple(r["model"] for r in rows))
        if self._models_loaded_for == sig:
            return
        self._models_loaded_for = sig
        prev = self.model_box.currentData()
        self.model_box.blockSignals(True)
        self.model_box.clear()
        self.model_box.addItem("Tất cả", None)
        seen = set()
        for r in rows:
            if r["model"] in seen:
                continue
            seen.add(r["model"])
            self.model_box.addItem(r["model_label"] or r["model"], r["model"])
        i = self.model_box.findData(prev)
        self.model_box.setCurrentIndex(i if i >= 0 else 0)
        self.model_box.blockSignals(False)

    def reload(self):
        game = self.game_box.currentData()
        conn = connect(self.db_path)
        try:
            self._refresh_models(conn, game)
            model = self.model_box.currentData()
            rows = list_predictions(conn, game=game, model=model, limit=400, status=self.status_box.currentData())
            summ = history_summary(conn, game=game, model=model)
            total = conn.execute(
                "SELECT COUNT(*) AS n, SUM(CASE WHEN actual IS NULL THEN 1 ELSE 0 END) AS p FROM prediction_log"
                + (" WHERE game=?" if game else ""),
                (game,) if game else (),
            ).fetchone()
        finally:
            conn.close()
        self._fill_summary(summ)
        self._fill_rows(rows)
        n_all, n_pend = total["n"] or 0, total["p"] or 0
        shown = f"Hiện {len(rows)} dòng mới nhất" if len(rows) < n_all else f"{len(rows)} dòng"
        self.count_note.setText(
            f"{shown} / {n_all} dự đoán đã lưu · {n_pend} đang chờ kết quả. "
            "Ô xanh = số trùng với kết quả thực tế."
        )

    def _fill_summary(self, summ: list[dict]):
        rows = []
        for d in summ:
            name = HISTORY_GAMES.get(d["game"], d["game"])
            avg_m, avg_c = d["avg_m"] or 0.0, d["avg_c"] or 0.0
            if d["game"] == "mn_lo2":
                unit = "đài"
            elif d["game"] == "mn_gdb6":
                unit = "chữ số (đài khớp nhất)"
            else:
                unit = f"/{d['k']}"
            if d.get("p_value") is None:
                concl = "Chỉ so sánh trung bình (không kiểm định)."
            elif d["n"] < 30:
                concl = f"Mới {d['n']} kỳ — quá ít để kết luận."
            elif d["p_value"] >= 0.05:
                concl = f"Không tốt hơn ngẫu nhiên ({format_p(d['p_value'])})."
            else:
                concl = f"Nhỉnh hơn ngẫu nhiên ({format_p(d['p_value'])}) — có thể do may."
            extra = ""
            if d.get("nb"):
                extra = f" · ĐB {d['bh']}/{d['nb']}"
            rows.append([
                name, d["label"] or d["model"], d["n"],
                f"{format_vn(avg_m, 2)} {unit}{extra}", format_vn(avg_c, 2), concl,
            ])
        if not rows:
            rows = [["—", "—", 0, "—", "—", "Chưa có dự đoán nào có kết quả thực tế để đối chiếu."]]
        fill_table(self.summary, rows)
        if len(rows) <= 8:
            fit_height(self.summary)
        else:
            self.summary.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            self.summary.setMinimumHeight(34 + 26 * 8)
            self.summary.setMaximumHeight(34 + 26 * 8)
        self.summary_note.setText(
            "Ngẫu nhiên = số trùng trung bình nếu chọn bừa cùng số lượng số. "
            "p một phía (nhị thức) — dưới 30 kỳ thì chưa kết luận; ĐB = số đặc biệt Lotto 5/35 trúng (ngẫu nhiên 1/12)."
        )

    def _fill_rows(self, rows: list[dict]):
        t = self.table
        t.clearContents()
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            name = HISTORY_GAMES.get(r["game"], r["game"])
            hits = set(r["matched"] or [])
            pred = list(r["predicted"])
            pred_txt = _chips(pred, hits) if r["game"] != "mn_gdb6" else self._gdb6_pred(pred, r)
            if r.get("pred_bonus"):
                ok = r.get("bonus_hit") == 1
                pred_txt += f" &nbsp;+ ĐB <span style='{HIT if ok else MISS}'>{r['pred_bonus']}</span>"
            if r["actual"] is None:
                act_txt = "<span style='color:#6B6A64'>Chưa có kết quả</span>"
                m_txt = "—"
            else:
                if r["game"] == "mn_gdb6":
                    act_txt = self._gdb6_actual(pred, r["actual"])
                else:
                    act_txt = _chips(list(r["actual"]), set(pred))
                if r.get("actual_bonus"):
                    act_txt += f" &nbsp;+ ĐB <span style='{HIT if r.get('bonus_hit') == 1 else MISS}'>{r['actual_bonus']}</span>"
                m_txt = self._match_text(r)
            when = vn_date(r["target_date"]) if r["target_date"] else ""
            when = when.replace("Chủ nhật, ", "CN ").replace("Thứ ", "T").replace(", ", " ")
            if r.get("target_time"):
                when += f" {r['target_time']}"
            cells = [name, r["target_draw"], when or "—", r["model_label"] or r["model"]]
            for j, val in enumerate(cells):
                fill_cell(t, i, j, val)
            it = t.item(i, 3)
            if it is not None:
                it.setToolTip(str(cells[3]))
            for j, html in ((4, pred_txt), (5, act_txt)):
                lab = QLabel(html)
                lab.setTextFormat(Qt.RichText)
                lab.setToolTip(re.sub(r"<[^>]+>", "", html).replace("&nbsp;", " "))
                lab.setContentsMargins(6, 0, 6, 0)
                t.setCellWidget(i, j, lab)
            fill_cell(t, i, 6, m_txt)
            fill_cell(t, i, 7, _local(r["created_at"]))

    def _match_text(self, r) -> str:
        g = r["game"]
        m = r["matches"] or 0
        if g == "mn_lo2":
            return f"{m}/{len(r['actual'] or [])} đài"
        if g == "mn_gdb6":
            return f"{m}/6 chữ số"
        return f"{m}/{r['k']}"

    @staticmethod
    def _gdb6_pred(pred, r):
        return f"<b>{pred[0] if pred else ''}</b>"

    @staticmethod
    def _gdb6_actual(pred, actual):
        p = pred[0] if pred else ""
        out = []
        for a in actual:
            chars = []
            for x, y in zip(p.ljust(len(a)), a):
                chars.append(f"<span style='{HIT}'>{y}</span>" if x == y else y)
            out.append("".join(chars))
        return " · ".join(out)


def fill_cell(t, i, j, val):
    from PySide6.QtWidgets import QTableWidgetItem

    it = QTableWidgetItem(str(val))
    it.setTextAlignment(Qt.AlignCenter)
    t.setItem(i, j, it)
