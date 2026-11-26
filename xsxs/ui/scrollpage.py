# -*- coding: utf-8 -*-
"""Vertical page scroller so tab contents are not squeezed on short windows."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QSizePolicy, QWidget


def wrap_page_scroll(inner: QWidget) -> QScrollArea:
    """Put *inner* in a QScrollArea with a always-visible vertical scrollbar."""
    scroll = QScrollArea()
    scroll.setObjectName("page-scroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
    inner.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
    scroll.setWidget(inner)
    return scroll
