"""App style sheet. Colors come from the palette, so light and dark modes both work."""

STYLE_SHEET = """
QFrame#card, QPushButton#moduleCard {
    background: palette(base);
    border: 1px solid palette(mid);
    border-radius: 10px;
    text-align: left;
}
QPushButton#moduleCard:hover { border-color: palette(highlight); }
QPushButton#moduleCard:focus { border: 2px solid palette(highlight); }
QPushButton#moduleCard:disabled { background: palette(window); }
QLabel#cardTitle { font-size: 15px; font-weight: 600; }
QLabel#sectionTitle { font-size: 13px; font-weight: 600; color: palette(placeholder-text); }
QLabel#moduleTitle { font-size: 20px; font-weight: 600; }
QLabel#muted, QLabel#emptyState { color: palette(placeholder-text); }
QLabel#emptyState { font-size: 14px; }
QLabel#warning { color: #b45309; }
QFrame#sidebar { background: palette(base); border-right: 1px solid palette(mid); }
QFrame#pendingBar, QFrame#playerBar {
    background: palette(base);
    border-top: 1px solid palette(mid);
}
QToolButton:checked { background: palette(highlight); border-radius: 8px; }
"""
