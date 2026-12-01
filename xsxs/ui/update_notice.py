"""Tóm tắt cập nhật ngắn + biểu tượng ⓘ/cảnh báo (tooltip và hộp chi tiết)."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from xsxs.ui.styles import ACCENT, CARD, LINE, TEXT


class UpdateNotice(QWidget):
    """Một dòng tóm tắt + nút ⓘ. Ẩn khi chưa có lần cập nhật nào."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._details = ""
        self._short = ""
        self._level = "ok"  # ok | warn | error
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.summary = QLabel("")
        self.summary.setObjectName("status-line")
        self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.btn = QPushButton("ⓘ")
        self.btn.setObjectName("info-chip")
        self.btn.setFixedSize(22, 22)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setToolTip("")
        self.btn.clicked.connect(self.show_details)
        self.btn.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.summary, 0, Qt.AlignVCenter)
        lay.addWidget(self.btn, 0, Qt.AlignVCenter)
        self.setVisible(False)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def clear(self) -> None:
        self._details = ""
        self._short = ""
        self.setVisible(False)

    def set_report(self, short: str, details: str, level: str = "ok") -> None:
        self._short = short or ""
        self._details = (details or short or "").strip()
        self._level = level if level in ("ok", "warn", "error") else "ok"
        self.summary.setText(self._short)
        tip = self._details.replace("  ", "\n")
        # tooltip: mỗi nguồn một dòng cho dễ đọc
        tip = (
            tip.replace(". vietlott", ".\nvietlott")
            .replace(". github", ".\ngithub")
            .replace(". ketquadientoan", ".\nketquadientoan")
            .replace(". Miền Nam", ".\nMiền Nam")
            .replace(". xsmn", ".\nxsmn")
        )
        self.btn.setToolTip(tip)
        self.summary.setToolTip(tip)
        if self._level == "ok":
            self.btn.setText("ⓘ")
            self.btn.setObjectName("info-chip")
        else:
            self.btn.setText("!")
            self.btn.setObjectName("warn-chip")
        # refresh stylesheet after objectName change
        self.btn.style().unpolish(self.btn)
        self.btn.style().polish(self.btn)
        self.setVisible(bool(self._short or self._details))

    def show_details(self) -> QDialog:
        dlg = QDialog(self.window())
        dlg.setWindowTitle("Chi tiết cập nhật")
        dlg.setModal(False)
        dlg.resize(460, 280)
        v = QVBoxLayout(dlg)
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(self._details or self._short or "Không có chi tiết.")
        v.addWidget(box)
        buttons = QDialogButtonBox()
        close_btn = buttons.addButton("Đóng", QDialogButtonBox.RejectRole)
        close_btn.clicked.connect(dlg.close)
        buttons.rejected.connect(dlg.close)
        v.addWidget(buttons)
        dlg.show()
        return dlg


class UpdateToast(QFrame):
    """Thông báo ngắn không chặn, tự ẩn sau vài giây."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("update-toast")
        self.setWindowFlags(Qt.SubWindow)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        self.label = QLabel("")
        self.label.setStyleSheet(f"color:{TEXT}; font-size:13px;")
        self.label.setWordWrap(True)
        lay.addWidget(self.label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def popup(self, text: str, ms: int = 4000) -> None:
        self.label.setText(text)
        self.adjustSize()
        self._reposition()
        self.show()
        self.raise_()
        self._timer.start(ms)

    def _reposition(self) -> None:
        parent = self.parentWidget()
        if not parent:
            return
        self.adjustSize()
        w = min(self.sizeHint().width() + 8, parent.width() - 24)
        self.setFixedWidth(max(200, w))
        self.adjustSize()
        x = parent.width() - self.width() - 16
        y = 12
        self.move(max(8, x), y)
