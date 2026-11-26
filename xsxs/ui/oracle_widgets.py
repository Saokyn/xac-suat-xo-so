# -*- coding: utf-8 -*-
"""QPainter widgets for the I Ching / Tarot tab — no WebEngine, no image assets."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from xsxs.ui.styles import ACCENT, ACCENT_SOFT, BAR_HILITE, BG, CARD, LINE, MUTED, TEXT, WARN_BG, WARN_FG
from xsxs.oracle.trigrams import TRIGRAMS

# Palette extras that stay in the same family as the app.
INK = QColor("#24352F")
YANG = QColor(ACCENT)
YIN = QColor(ACCENT)
MOVE = QColor(BAR_HILITE)
PAPER = QColor("#FFFDF8")
CARD_BACK = QColor("#F3EFE6")
SUIT_WANDS = QColor("#C45C26")
SUIT_CUPS = QColor("#2C6A7A")
SUIT_SWORDS = QColor("#4A5560")
SUIT_PENTS = QColor("#8A6A1F")

# Nhãn từ khóa — "lá" (lá bài), không phải "là" (động từ).
KW_UPRIGHT = "Từ khóa (lá xuôi)"
KW_REVERSED = "Từ khóa (lá ngược)"
BADGE_REVERSED = "Lá ngược"

_ROMAN = (
    "0", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX", "XXI",
)


def app_font(size_px: int, bold: bool = False, serif_cjk: bool = False) -> QFont:
    f = QFont()
    if serif_cjk:
        f.setFamilies(["Noto Serif CJK SC", "Noto Serif CJK TC", "Noto Sans", "DejaVu Sans"])
    else:
        f.setFamilies(["Noto Sans", "Noto Serif CJK SC", "Noto Serif CJK TC", "DejaVu Sans"])
    f.setPixelSize(size_px)
    f.setBold(bold)
    f.setStyleStrategy(QFont.PreferAntialias)
    return f


def _elide(fm: QFontMetrics, text: str, width: int) -> str:
    return fm.elidedText(text or "", Qt.ElideRight, max(0, width))


# ---------------------------------------------------------------------------
# Hexagram bars (bottom → top: index 0 is hào 1 at the bottom)
# ---------------------------------------------------------------------------
class HexagramBars(QWidget):
    """Six solid/broken bars. values 6/7/8/9 on the primary; 0/1 yang bits on the changed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bits: list[int] = [1] * 6  # 1 yang, 0 yin, bottom→top
        self.values: list[int] | None = None  # 6/7/8/9 or None
        self.moving: list[int] = []  # 1–6
        self.setMinimumSize(148, 188)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(160, 200)

    def set_from_cast(self, bits, values=None, moving=None):
        self.bits = list(bits)
        self.values = list(values) if values is not None else None
        self.moving = list(moving or [])
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), Qt.transparent)
        pad_l, pad_r, pad_t, pad_b = 18, 20, 10, 10
        usable = QRect(pad_l, pad_t, max(10, w - pad_l - pad_r), max(10, h - pad_t - pad_b))
        gap = 12
        bar_h = 9
        # vertically centre the 6 bars
        total = 6 * bar_h + 5 * gap
        y0 = usable.top() + max(0, (usable.height() - total) // 2)
        for vis in range(6):
            idx = 5 - vis  # data index
            y = y0 + vis * (bar_h + gap)
            rect = QRect(usable.left(), y, usable.width(), bar_h)
            is_move = (idx + 1) in self.moving
            self._paint_bar(p, rect, self.bits[idx] == 1, is_move)
            p.setFont(app_font(9))
            p.setPen(QColor(MUTED))
            p.drawText(QRect(0, y - 4, pad_l - 3, bar_h + 8), Qt.AlignRight | Qt.AlignVCenter, str(idx + 1))
            mark = ""
            if self.values is not None:
                v = self.values[idx]
                if v == 9:
                    mark = "○"
                elif v == 6:
                    mark = "×"
            if mark:
                p.setFont(app_font(13, bold=True))
                p.setPen(MOVE)
                p.drawText(QRect(usable.right() + 3, y - 6, pad_r - 2, bar_h + 12), Qt.AlignLeft | Qt.AlignVCenter, mark)

    def _paint_bar(self, p: QPainter, rect: QRect, yang: bool, moving: bool):
        color = MOVE if moving else YANG
        p.setPen(QPen(color.darker(118), 0.8))
        p.setBrush(color)
        r = 1.6
        if yang:
            p.drawRoundedRect(QRectF(rect), r, r)
        else:
            gap = max(10, int(rect.width() * 0.16))
            seg = (rect.width() - gap) // 2
            left = QRect(rect.left(), rect.top(), seg, rect.height())
            right = QRect(rect.right() - seg + 1, rect.top(), seg, rect.height())
            p.drawRoundedRect(QRectF(left), r, r)
            p.drawRoundedRect(QRectF(right), r, r)


class TrigramBadge(QWidget):
    """Mini 3-line trigram + name, element, Tiên/Hậu Thiên. Drawn, not a Unicode-only glyph."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tri: dict | None = None
        self.role = ""  # "trên" / "dưới"
        self.setMinimumHeight(36)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(240, 40)

    def set_trigram(self, key: str, role: str):
        self.tri = TRIGRAMS[key]
        self.role = role
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), Qt.transparent)
        if not self.tri:
            return
        t = self.tri
        # mini bars on the left, 18×28
        box = QRect(2, 4, 20, self.height() - 8)
        lines = t["lines"]  # bottom→top
        gap = 3
        bh = 3
        total = 3 * bh + 2 * gap
        y0 = box.top() + max(0, (box.height() - total) // 2)
        for vis in range(3):
            idx = 2 - vis
            y = y0 + vis * (bh + gap)
            r = QRect(box.left(), y, box.width(), bh)
            p.setPen(Qt.NoPen)
            p.setBrush(YANG)
            if lines[idx] == 1:
                p.drawRoundedRect(QRectF(r), 0.8, 0.8)
            else:
                g = 5
                seg = (r.width() - g) // 2
                p.drawRoundedRect(QRectF(r.left(), r.top(), seg, r.height()), 0.8, 0.8)
                p.drawRoundedRect(QRectF(r.right() - seg + 1, r.top(), seg, r.height()), 0.8, 0.8)
        # caption
        x = box.right() + 8
        p.setPen(QColor(TEXT))
        p.setFont(app_font(11, bold=True))
        title = f"Quẻ {self.role}: {t['hv']} ({t['symbol']})"
        p.drawText(QRect(x, 2, self.width() - x - 4, 18), Qt.AlignLeft | Qt.AlignVCenter, title)
        p.setFont(app_font(10))
        p.setPen(QColor(MUTED))
        sub = f"hành {t['element']}  ·  Tiên Thiên {t['tien_thien']}  ·  Hậu Thiên {t['hau_thien']}"
        p.drawText(QRect(x, 18, self.width() - x - 4, 18), Qt.AlignLeft | Qt.AlignVCenter, sub)


class HexagramInfo(QWidget):
    """Names + quái từ as wrapping labels — data passed through unchanged."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.num = QLabel("")
        self.num.setStyleSheet(f"color:{MUTED}; font-size:11px;")
        self.hv = QLabel("")
        self.hv.setStyleSheet(f"color:{TEXT}; font-weight:700; font-size:16px;")
        self.hv.setWordWrap(True)
        self.han = QLabel("")
        self.han.setStyleSheet(f"color:{ACCENT}; font-size:14px; font-family: 'Noto Serif CJK SC', 'Noto Serif CJK TC', serif;")
        self.zh_h = QLabel("Quái từ")
        self.zh_h.setStyleSheet(f"color:{MUTED}; font-size:10px; font-weight:600; padding-top:4px;")
        self.zh = QLabel("")
        self.zh.setWordWrap(True)
        self.zh.setStyleSheet(f"color:{TEXT}; font-size:12px; font-family: 'Noto Serif CJK SC', 'Noto Serif CJK TC', serif;")
        self.vi_h = QLabel("Diễn ý ngắn")
        self.vi_h.setStyleSheet(f"color:{MUTED}; font-size:10px; font-weight:600;")
        self.vi = QLabel("")
        self.vi.setWordWrap(True)
        self.vi.setStyleSheet(f"color:{TEXT}; font-size:12px;")
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color:{MUTED}; font-size:11px;")
        # Labels are re-parented by HexagramColumn (names, trigrams, then quái từ).
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def set_hexagram(self, h: dict | None):
        if not h:
            for w in (self.num, self.hv, self.han, self.zh, self.vi, self.note):
                w.clear()
            self.zh_h.hide()
            self.vi_h.hide()
            self.note.hide()
            return
        self.num.setText(f"số Văn Vương {h['number']:02d}")
        self.hv.setText(h["hv"])
        self.han.setText(h.get("han") or "")
        if h.get("judgment_zh"):
            self.zh_h.show()
            self.zh.setText(h["judgment_zh"])
            self.zh.show()
        else:
            self.zh_h.hide()
            self.zh.hide()
        if h.get("judgment_vi"):
            self.vi_h.show()
            self.vi.setText(h["judgment_vi"])
            self.vi.show()
        else:
            self.vi_h.hide()
            self.vi.hide()
        if h.get("note"):
            self.note.setText("Ghi chú: " + h["note"])
            self.note.show()
        else:
            self.note.hide()


class HexagramColumn(QFrame):
    """One hexagram: caption, bars, trigram badges, names and judgment."""

    def __init__(self, caption: str, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        self.caption = QLabel(caption)
        self.caption.setStyleSheet(f"color:{MUTED}; font-weight:600; font-size:11px;")
        v.addWidget(self.caption)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.bars = HexagramBars()
        row.addWidget(self.bars, 0, Qt.AlignTop)
        right = QVBoxLayout()
        right.setSpacing(2)
        self.info = HexagramInfo()
        self.upper = TrigramBadge()
        self.lower = TrigramBadge()
        # names, then trigrams, then quái từ (info is a single column we split visually
        # by re-parenting the judgment labels below the badges)
        right.addWidget(self.info.num)
        right.addWidget(self.info.hv)
        right.addWidget(self.info.han)
        right.addSpacing(4)
        right.addWidget(self.upper)
        right.addWidget(self.lower)
        right.addSpacing(4)
        right.addWidget(self.info.zh_h)
        right.addWidget(self.info.zh)
        right.addWidget(self.info.vi_h)
        right.addWidget(self.info.vi)
        right.addWidget(self.info.note)
        right.addStretch(1)
        row.addLayout(right, 1)
        v.addLayout(row, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.setMinimumWidth(320)

    def _content_widgets(self):
        return [
            self.bars, self.info.num, self.info.hv, self.info.han,
            self.upper, self.lower,
            self.info.zh_h, self.info.zh, self.info.vi_h, self.info.vi, self.info.note,
        ]

    def set_empty(self, message: str):
        for w in self._content_widgets():
            w.hide()
        if not hasattr(self, "_empty"):
            self._empty = QLabel(message)
            self._empty.setWordWrap(True)
            self._empty.setAlignment(Qt.AlignCenter)
            self._empty.setStyleSheet(f"color:{MUTED}; padding:28px 16px; font-size:13px;")
            self.layout().addWidget(self._empty, 1)
        self._empty.setText(message)
        self._empty.show()

    def set_hexagram(self, h: dict, values=None, moving=None):
        if hasattr(self, "_empty"):
            self._empty.hide()
        for w in self._content_widgets():
            w.show()
        bits = list(h["lines"])
        self.bars.set_from_cast(bits, values, moving)
        self.info.set_hexagram(h)
        self.upper.set_trigram(h["upper"], "trên")
        self.lower.set_trigram(h["lower"], "dưới")


class ChangeArrow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.moving: list[int] = []
        self.setFixedWidth(64)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

    def set_moving(self, moving: list[int]):
        self.moving = list(moving or [])
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2 - 8
        p.setPen(QPen(QColor(ACCENT), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(QPointF(8, cy), QPointF(self.width() - 10, cy))
        head = QPolygonF([
            QPointF(self.width() - 8, cy),
            QPointF(self.width() - 18, cy - 7),
            QPointF(self.width() - 18, cy + 7),
        ])
        p.setBrush(QColor(ACCENT))
        p.setPen(Qt.NoPen)
        p.drawPolygon(head)
        p.setPen(QColor(MUTED))
        p.setFont(app_font(9))
        if self.moving:
            txt = "hào " + ", ".join(str(x) for x in self.moving)
        else:
            txt = ""
        p.drawText(QRect(0, int(cy) + 12, self.width(), 32), Qt.AlignHCenter | Qt.TextWordWrap, txt)


class HexagramPairView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.legend = QLabel("Hào (dưới → trên, hào 1 ở dưới).  ○  lão dương (9, động)    ×  lão âm (6, động)")
        self.legend.setStyleSheet(f"color:{MUTED}; font-size:11px;")
        self.primary = HexagramColumn("Quẻ chính")
        self.arrow = ChangeArrow()
        self.changed = HexagramColumn("Quẻ biến")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.primary, 1)
        row.addWidget(self.arrow, 0)
        row.addWidget(self.changed, 1)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addWidget(self.legend)
        v.addLayout(row, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def clear(self):
        self.setVisible(False)

    def show_cast(self, cast):
        self.setVisible(True)
        self.primary.set_hexagram(cast.primary, values=cast.values, moving=cast.moving)
        self.arrow.set_moving(cast.moving)
        if cast.changed and cast.moving:
            self.arrow.show()
            self.changed.show()
            # highlight the lines that flipped; no 6/9 marks on the resulting hexagram
            self.changed.set_hexagram(cast.changed, values=None, moving=cast.moving)
        else:
            self.arrow.hide()
            self.changed.set_empty("Không có hào động — không có quẻ biến lần này.")
            self.changed.show()


# ---------------------------------------------------------------------------
# Tarot card (QPainter, no bitmaps)
# ---------------------------------------------------------------------------
def roman_major(n: int) -> str:
    if 0 <= n <= 21:
        return _ROMAN[n]
    return str(n)


def suit_color(suit: str | None) -> QColor:
    return {
        "wands": SUIT_WANDS,
        "cups": SUIT_CUPS,
        "swords": SUIT_SWORDS,
        "pentacles": SUIT_PENTS,
    }.get(suit or "", QColor(ACCENT))


def _draw_suit(p: QPainter, suit: str, cx: float, cy: float, s: float, color: QColor):
    """Simple geometric suit mark, centred on (cx, cy), size s."""
    p.save()
    p.setPen(QPen(color, max(1.2, s * 0.06), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(color)
    if suit == "wands":
        # staff with a small sprout
        p.drawLine(QPointF(cx, cy + s * 0.45), QPointF(cx, cy - s * 0.45))
        p.setPen(QPen(color, max(1.0, s * 0.05)))
        p.drawLine(QPointF(cx, cy - s * 0.25), QPointF(cx + s * 0.18, cy - s * 0.40))
        p.drawLine(QPointF(cx, cy - s * 0.18), QPointF(cx - s * 0.16, cy - s * 0.32))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy - s * 0.45), s * 0.07, s * 0.07)
    elif suit == "cups":
        path = QPainterPath()
        path.moveTo(cx - s * 0.28, cy - s * 0.22)
        path.lineTo(cx + s * 0.28, cy - s * 0.22)
        path.quadTo(cx + s * 0.28, cy + s * 0.18, cx, cy + s * 0.22)
        path.quadTo(cx - s * 0.28, cy + s * 0.18, cx - s * 0.28, cy - s * 0.22)
        p.setPen(Qt.NoPen)
        p.drawPath(path)
        p.setPen(QPen(color, max(1.2, s * 0.07), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx, cy + s * 0.22), QPointF(cx, cy + s * 0.32))
        p.drawLine(QPointF(cx - s * 0.16, cy + s * 0.38), QPointF(cx + s * 0.16, cy + s * 0.38))
    elif suit == "swords":
        p.drawLine(QPointF(cx, cy + s * 0.42), QPointF(cx, cy - s * 0.46))
        p.setPen(Qt.NoPen)
        blade = QPainterPath()
        blade.moveTo(cx, cy - s * 0.48)
        blade.lineTo(cx + s * 0.08, cy - s * 0.20)
        blade.lineTo(cx - s * 0.08, cy - s * 0.20)
        blade.closeSubpath()
        p.drawPath(blade)
        p.setPen(QPen(color, max(1.2, s * 0.07), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx - s * 0.18, cy + s * 0.08), QPointF(cx + s * 0.18, cy + s * 0.08))
    else:  # pentacles / coin
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, max(1.4, s * 0.07)))
        p.drawEllipse(QPointF(cx, cy), s * 0.36, s * 0.36)
        p.drawEllipse(QPointF(cx, cy), s * 0.26, s * 0.26)
        # five-point star
        star = QPolygonF()
        from math import cos, sin, pi
        for i in range(5):
            a = -pi / 2 + i * 2 * pi / 5
            star.append(QPointF(cx + s * 0.20 * cos(a), cy + s * 0.20 * sin(a)))
        # draw as a star by connecting every second point would need a path;
        # a pentagon is enough at this size, plus inner tick
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        inner = QPainterPath()
        pts = []
        for i in range(5):
            a = -pi / 2 + i * 2 * pi / 5
            pts.append(QPointF(cx + s * 0.18 * cos(a), cy + s * 0.18 * sin(a)))
        for i in range(5):
            if i == 0:
                inner.moveTo(pts[i])
            inner.lineTo(pts[(i * 2) % 5])
        inner.closeSubpath()
        # simpler: filled small disk
        p.drawEllipse(QPointF(cx, cy), s * 0.08, s * 0.08)
    p.restore()


class TarotCardFace(QWidget):
    """One card face; reversed = painted rotated 180°, with an upright 'Lá ngược' badge."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.card: dict | None = None
        self.reversed = False
        # Portrait playing-card proportion; do not stretch wide.
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setFixedSize(148, 214)

    def set_card(self, card: dict, reversed_: bool):
        self.card = card
        self.reversed = bool(reversed_)
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        # leave 18px at the bottom for the upright badge if reversed
        badge_h = 18 if self.reversed else 0
        margin = 4
        outer = QRect(margin, margin, self.width() - 2 * margin, self.height() - 2 * margin - badge_h)
        if outer.width() < 40 or outer.height() < 60:
            return
        # drop shadow
        shadow = QRect(outer.adjusted(2, 3, 2, 3))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 28))
        p.drawRoundedRect(QRectF(shadow), 8, 8)

        p.save()
        if self.reversed:
            p.translate(outer.center())
            p.rotate(180)
            p.translate(-outer.center())
        self._paint_face(p, outer)
        p.restore()

        if self.reversed:
            # upright badge, not rotated
            p.setPen(Qt.NoPen)
            p.setBrush(MOVE)
            br = QRect(outer.left(), outer.bottom() + 3, outer.width(), 16)
            p.drawRoundedRect(QRectF(br), 3, 3)
            p.setPen(QColor("white"))
            p.setFont(app_font(9, bold=True))
            p.drawText(br, Qt.AlignCenter, BADGE_REVERSED)

    def _paint_face(self, p: QPainter, r: QRect):
        c = self.card or {}
        color = suit_color(c.get("suit")) if c.get("arcana") == "minor" else QColor(ACCENT)
        # frame
        p.setPen(QPen(color.darker(120), 1.6))
        p.setBrush(PAPER)
        p.drawRoundedRect(QRectF(r), 8, 8)
        inner = r.adjusted(7, 7, -7, -7)
        p.setPen(QPen(color, 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(inner), 5, 5)

        top = inner.adjusted(6, 6, -6, 0)
        # index line
        p.setFont(app_font(11, bold=True))
        p.setPen(color)
        if c.get("arcana") == "major":
            idx = roman_major(int(c.get("number") or 0))
        else:
            idx = str(c.get("rank") or "")
        p.drawText(QRect(top.left(), top.top(), top.width(), 18), Qt.AlignLeft | Qt.AlignVCenter, idx)

        # names
        p.setFont(app_font(11, bold=True))
        p.setPen(QColor(TEXT))
        name_r = QRect(top.left(), top.top() + 18, top.width(), 34)
        p.drawText(name_r, Qt.AlignHCenter | Qt.TextWordWrap, c.get("vi") or "")
        p.setFont(app_font(9))
        p.setPen(QColor(MUTED))
        en_r = QRect(top.left(), name_r.bottom() + 1, top.width(), 16)
        p.drawText(en_r, Qt.AlignHCenter | Qt.AlignTop, _elide(p.fontMetrics(), c.get("en") or "", top.width()))

        # central emblem
        cy = inner.center().y() + 6
        cx = inner.center().x()
        s = min(inner.width() * 0.48, inner.height() * 0.26)
        if c.get("arcana") == "major":
            # large roman in a circle
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(color, 1.4))
            p.drawEllipse(QPointF(cx, cy), s * 0.55, s * 0.55)
            p.setFont(app_font(int(max(16, s * 0.42)), bold=True))
            p.setPen(color)
            p.drawText(QRect(int(cx - s), int(cy - s * 0.4), int(2 * s), int(s * 0.8)), Qt.AlignCenter, idx)
        else:
            _draw_suit(p, c.get("suit") or "pentacles", cx, cy, s, color)

        # footer repeats the index, playing-card style
        p.setFont(app_font(11, bold=True))
        p.setPen(color)
        p.drawText(QRect(inner.left() + 6, inner.bottom() - 20, inner.width() - 12, 16), Qt.AlignRight | Qt.AlignVCenter, idx)


class TarotSpreadSlot(QWidget):
    """One position in the 3-card spread: convention label, card, keywords."""

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 0, 4, 0)
        v.setSpacing(4)
        self.pos = QLabel(label)
        self.pos.setAlignment(Qt.AlignCenter)
        self.pos.setStyleSheet(f"color:{ACCENT}; font-weight:600; font-size:12px;")
        self.face = TarotCardFace()
        self.kw = QLabel("")
        self.kw.setWordWrap(True)
        self.kw.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.kw.setStyleSheet(f"color:{TEXT}; font-size:12px; font-family: 'Noto Sans', 'Segoe UI', sans-serif;")
        self.kw.setMinimumHeight(40)
        v.addWidget(self.pos)
        v.addWidget(self.face, 0, Qt.AlignHCenter)
        v.addWidget(self.kw, 0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMinimumWidth(130)

    def set_drawn(self, drawn):
        c = drawn.card
        self.face.set_card(c, drawn.reversed)
        kw = c["reversed"] if drawn.reversed else c["upright"]
        orient = KW_REVERSED if drawn.reversed else KW_UPRIGHT
        self.kw.setText(f"{orient}: {kw}")


class TarotSpreadView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.note = QLabel(
            "Cách trải 3 lá — Quá khứ / Hiện tại / Tương lai — là ước lệ phổ biến trong giải bài, "
            "không phải quy tắc duy nhất của bộ Rider–Waite–Smith và không thuộc truyền thống đổi bài thành số đề."
        )
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color:{MUTED}; font-size:11px;")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.slots = [
            TarotSpreadSlot("Quá khứ"),
            TarotSpreadSlot("Hiện tại"),
            TarotSpreadSlot("Tương lai"),
        ]
        for s in self.slots:
            row.addWidget(s, 1)
        v.addWidget(self.note)
        v.addLayout(row, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def set_draw(self, draw):
        for slot, dc in zip(self.slots, draw.cards):
            slot.set_drawn(dc)


# ---------------------------------------------------------------------------
# Number chips
# ---------------------------------------------------------------------------
class NumberChipBar(QWidget):
    """Pills for derived numbers; hover/click shows the app formula. No invented meaning."""

    picked = Signal(int, str)  # value, formula

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[tuple[int, str]] = []
        self._rects: list[QRect] = []
        self._hover = -1
        self._sel = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(36)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(400, 40)

    def set_items(self, items: list[tuple[int, str]]):
        self._items = list(items)
        self._hover = -1
        self._sel = -1
        self.updateGeometry()
        self.update()

    def _layout_rects(self) -> list[QRect]:
        fm = QFontMetrics(app_font(12, bold=True))
        x, y = 0, 4
        h = 26
        gap = 6
        rects = []
        max_w = max(40, self.width())
        for val, _ in self._items:
            label = f"{val:02d}"
            w = fm.horizontalAdvance(label) + 18
            if x + w > max_w and x > 0:
                x = 0
                y += h + gap
            rects.append(QRect(x, y, w, h))
            x += w + gap
        return rects

    def minimumSizeHint(self) -> QSize:
        # at least one row; height is computed after a resize
        rows = 1
        if self._rects:
            if self._rects:
                bottom = max(r.bottom() for r in self._rects)
                return QSize(200, bottom + 6)
        return QSize(200, 36)

    def resizeEvent(self, ev):
        self._rects = self._layout_rects()
        if self._rects:
            h = max(r.bottom() for r in self._rects) + 6
            self.setFixedHeight(h)
        super().resizeEvent(ev)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._rects = self._layout_rects()
        if self._rects:
            h = max(r.bottom() for r in self._rects) + 6
            if h != self.height():
                self.setFixedHeight(h)
        p.setFont(app_font(12, bold=True))
        for i, ((val, _), r) in enumerate(zip(self._items, self._rects)):
            if i == self._sel:
                p.setBrush(QColor(ACCENT))
                p.setPen(Qt.NoPen)
                fg = QColor("white")
            elif i == self._hover:
                p.setBrush(QColor(ACCENT_SOFT))
                p.setPen(QPen(QColor(ACCENT), 1))
                fg = QColor(ACCENT)
            else:
                p.setBrush(QColor(CARD))
                p.setPen(QPen(QColor(LINE), 1))
                fg = QColor(ACCENT)
            p.drawRoundedRect(QRectF(r), 13, 13)
            p.setPen(fg)
            p.drawText(r, Qt.AlignCenter, f"{val:02d}")

    def _hit(self, pos: QPoint) -> int:
        for i, r in enumerate(self._rects):
            if r.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, ev):
        i = self._hit(ev.position().toPoint())
        if i != self._hover:
            self._hover = i
            if i >= 0:
                self.setToolTip(self._items[i][1])
            else:
                self.setToolTip("")
            self.update()

    def leaveEvent(self, _ev):
        self._hover = -1
        self.setToolTip("")
        self.update()

    def mousePressEvent(self, ev):
        i = self._hit(ev.position().toPoint())
        if i >= 0:
            self._sel = i
            self.update()
            self.picked.emit(self._items[i][0], self._items[i][1])


# ---------------------------------------------------------------------------
# Collapsible section
# ---------------------------------------------------------------------------
class CollapsibleSection(QWidget):
    def __init__(self, title: str, parent=None, expanded: bool = False):
        super().__init__(parent)
        self._title = title
        self.btn = QToolButton()
        self.btn.setObjectName("oracle-section-btn")
        self.btn.setText(title)
        self.btn.setCheckable(True)
        self.btn.setChecked(expanded)
        self.btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.btn.setStyleSheet(
            f"QToolButton {{ border: none; color: {TEXT}; font-weight: 600; font-size: 13px; padding: 4px 0; }}"
            f"QToolButton:hover {{ color: {ACCENT}; }}"
        )
        self.btn.toggled.connect(self._on_toggle)
        self.body = QFrame()
        self.body.setObjectName("card")
        self.body.setVisible(expanded)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(12, 10, 12, 10)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        v.addWidget(self.btn)
        v.addWidget(self.body)

    def _on_toggle(self, on: bool):
        self.btn.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)

    def set_expanded(self, on: bool):
        self.btn.setChecked(bool(on))

    def is_expanded(self) -> bool:
        return self.btn.isChecked()


# ---------------------------------------------------------------------------
# Short, skippable coin-toss animation
# ---------------------------------------------------------------------------
class CoinTossBar(QWidget):
    finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frame = 0
        self._n = 10
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)
        self.setFixedHeight(52)
        self.hide()

    def start(self):
        self._frame = 0
        self.show()
        self._timer.start()
        self.update()

    def stop(self, emit=False):
        self._timer.stop()
        self.hide()
        if emit:
            self.finished.emit()

    def _tick(self):
        self._frame += 1
        self.update()
        if self._frame >= self._n:
            self.stop(emit=True)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(MUTED))
        p.setFont(app_font(10))
        p.drawText(QRect(0, 0, 120, self.height()), Qt.AlignVCenter | Qt.AlignLeft, "Gieo ba đồng xu")
        # three coins
        phase = self._frame
        for i in range(3):
            cx = 140 + i * 40
            cy = self.height() / 2
            # squash on even frames to suggest a flip
            squash = 1.0 if (phase + i) % 2 == 0 else 0.25
            yang = ((phase + i) % 4) < 2
            rx, ry = 12, 12 * squash
            color = QColor(ACCENT) if yang else QColor(BAR_HILITE)
            p.setPen(QPen(color.darker(130), 1.2))
            p.setBrush(color if yang else QColor(WARN_BG))
            p.drawEllipse(QPointF(cx, cy), rx, max(2.0, ry))
