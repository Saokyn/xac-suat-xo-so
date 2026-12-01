BG = "#F6F5F2"
CARD = "#FFFFFF"
LINE = "#E4E2DC"
TEXT = "#1F1F1C"
MUTED = "#6B6A64"
ACCENT = "#1F5C4D"
ACCENT_SOFT = "#E7F1ED"
WARN_BG = "#F8F1E3"
WARN_FG = "#5C4A1F"
BAR = "#2C7A68"
BAR_HILITE = "#C45C26"
BAR_LOW = "#4A7A9B"
DANGER = "#8A2F2F"

STYLE = f"""
QMainWindow, QWidget#root {{
    background: {BG};
    color: {TEXT};
    font-family: 'Noto Sans', 'Noto Sans CJK VN', 'Segoe UI', sans-serif;
    font-size: 13px;
}}
QLabel#title {{ font-size: 20px; font-weight: 700; color: {TEXT}; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 12px; }}
QComboBox, QLineEdit, QPlainTextEdit, QTableView, QTableWidget, QSpinBox {{
    background: {CARD};
    border: 1px solid {LINE};
    border-radius: 6px;
    padding: 4px 8px;
    color: {TEXT};
    selection-background-color: {ACCENT_SOFT};
}}
QPushButton {{
    background: {CARD};
    border: 1px solid {LINE};
    border-radius: 6px;
    padding: 6px 12px;
    color: {TEXT};
}}
QPushButton#update {{
    background: {ACCENT};
    color: white;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton#update:disabled {{ background: #8AA89F; }}
QTabWidget::pane {{ background: {BG}; border: none; top: 8px; }}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 8px 14px;
    margin-right: 2px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{
    color: {ACCENT};
    font-weight: 600;
    border-bottom: 2px solid {ACCENT};
}}
QHeaderView::section {{
    background: {BG};
    color: {MUTED};
    border: none;
    padding: 6px;
    font-weight: 600;
}}
QTableView {{
    gridline-color: {LINE};
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    alternate-background-color: #FBFBF8;
}}
QFrame#card {{
    background: {CARD};
    border: 1px solid {LINE};
    border-radius: 10px;
}}
QFrame#warn {{
    background: {WARN_BG};
    border: 1px solid #E6D7B3;
    border-radius: 8px;
}}
QFrame#warn QLabel {{ color: {WARN_FG}; padding: 8px 12px; }}
QScrollBar:vertical {{
    width: 12px;
    background: #EFEDE7;
    margin: 0;
    border-radius: 6px;
}}
QScrollBar::handle:vertical {{
    background: #A8A59C;
    border-radius: 6px;
    min-height: 40px;
}}
QScrollBar::handle:vertical:hover {{ background: #8E8B82; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; width: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollArea#page-scroll {{ background: transparent; border: none; }}

QLabel#link {{ color: {ACCENT}; font-size: 12px; text-decoration: underline; }}
QMenuBar {{
    background: {BG};
    color: {TEXT};
    border: none;
    padding: 2px 8px;
}}
QMenuBar::item {{ padding: 4px 10px; border-radius: 4px; }}
QMenuBar::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT}; }}
QMenu {{
    background: {CARD};
    border: 1px solid {LINE};
    padding: 4px;
}}
QMenu::item {{ padding: 6px 18px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT}; }}
QStatusBar {{
    background: {BG};
    color: {MUTED};
    border-top: 1px solid {LINE};
    font-size: 12px;
}}
QDialog {{
    background: {BG};
    color: {TEXT};
    font-family: 'Noto Sans', 'Noto Sans CJK VN', 'Segoe UI', sans-serif;
    font-size: 13px;
}}
QProgressBar {{
    border: 1px solid {LINE};
    border-radius: 4px;
    background: {CARD};
    text-align: center;
    height: 16px;
}}
QProgressBar::chunk {{ background: {BAR}; border-radius: 3px; }}

QWidget#compact-status {{
    background: transparent;
}}
QLabel#status-line {{
    color: #6B6A64;
    font-size: 12px;
}}
QPushButton#info-chip {{
    background: #E7F1ED;
    color: #1F5C4D;
    border: 1px solid #E4E2DC;
    border-radius: 11px;
    padding: 0px;
    font-weight: 700;
    font-size: 13px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
}}
QPushButton#info-chip:hover {{ background: #D5E8E1; }}
QPushButton#warn-chip {{
    background: #F8F1E3;
    color: #5C4A1F;
    border: 1px solid #E6D7B3;
    border-radius: 11px;
    padding: 0px;
    font-weight: 700;
    font-size: 13px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
}}
QFrame#stat-card {{
    background: #FFFFFF;
    border: 1px solid #E4E2DC;
    border-radius: 10px;
}}
QLabel#stat-card-kicker {{
    color: #6B6A64;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#stat-card-value {{
    font-size: 16px;
    font-weight: 700;
    color: #1F1F1C;
}}
QLabel#stat-card-detail {{
    color: #6B6A64;
    font-size: 12px;
}}
QLabel#chi-sentence {{
    font-size: 13px;
    color: #1F1F1C;
}}
QFrame#update-toast {{
    background: #FFFFFF;
    border: 1px solid #E4E2DC;
    border-radius: 10px;
}}
QTabWidget#main-tabs::pane {{
    background: #F6F5F2;
    border: none;
    top: 4px;
}}
QTabWidget#main-tabs QTabBar::tab {{
    padding: 7px 11px;
}}
QFrame#next-card {{
    background: #FFFFFF;
    border: 2px solid #1F5C4D;
    border-radius: 12px;
}}
QLabel#next-kicker {{ color: #1F5C4D; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QLabel#next-game {{ font-size: 18px; font-weight: 700; color: #1F1F1C; }}
QLabel#next-target {{ font-size: 14px; color: #1F1F1C; }}
QLabel#ball {{
    background: #1F5C4D;
    color: #FFFFFF;
    font-size: 20px;
    font-weight: 700;
    border-radius: 22px;
    min-width: 44px;
    min-height: 44px;
    max-height: 44px;
    padding: 0px 6px;
}}
QLabel#ball-bonus {{
    background: #C45C26;
    color: #FFFFFF;
    font-size: 20px;
    font-weight: 700;
    border-radius: 22px;
    min-width: 44px;
    min-height: 44px;
    max-height: 44px;
    padding: 0px 6px;
}}
QLabel#ball-caption {{ color: #6B6A64; font-size: 11px; font-weight: 600; }}
QLabel#next-model {{ color: #1F1F1C; font-size: 12px; }}
QLabel#next-honest {{
    background: #F8F1E3;
    color: #5C4A1F;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}}
QLabel#section-title {{ font-weight: 600; font-size: 14px; }}
QLabel#policy-note {{
    background: #E7F1ED;
    color: #1F5C4D;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}}
"""
