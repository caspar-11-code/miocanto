"""Motywy (ciemny/jasny) jako arkusz QSS budowany z palety + ikona aplikacji."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPalette

THEME_DIR = Path(__file__).resolve().parent

# kolory MioCanto: burgund i bursztyn; niebieski zostaje dla zaznaczonej nuty, czerwony i żółty dla wątpliwości
PALETTES = {
    "dark": {
        "bg": "#1c1016", "panel": "#28171f", "panel2": "#35202b", "border": "#4e3340", "text": "#f8ecef",
        "muted": "#c3a7b2", "accent": "#ffb454", "accent2": "#ffd08f", "accent_text": "#33061b",
        "danger": "#ef5350", "warn": "#ffd54f", "ok": "#66bb6a", "hover": "#432a37", "input": "#160c11",
        "paper": "#fffdfb", "ink": "#1b1b1b", "sel": "#2962ff",
        "flag_low": "#ffcdd2", "flag_med": "#fff3c4", "flag_edit": "#d7f5dd",
    },
    "light": {
        "bg": "#fbf5f5", "panel": "#ffffff", "panel2": "#f5eaec", "border": "#e3cfd5", "text": "#2a0c1a",
        "muted": "#75545f", "accent": "#6b1540", "accent2": "#96285f", "accent_text": "#ffffff",
        "danger": "#d32f2f", "warn": "#e39100", "ok": "#2e7d32", "hover": "#efdde1", "input": "#ffffff",
        "paper": "#ffffff", "ink": "#111111", "sel": "#2962ff",
        "flag_low": "#ffcdd2", "flag_med": "#fff3c4", "flag_edit": "#d7f5dd",
    },
}

_current = "dark"


def colors(name: str | None = None) -> dict:
    return PALETTES.get(name or _current, PALETTES["dark"])


def qss(c: dict, name: str = "dark") -> str:
    up, down = ((THEME_DIR / f"arrow_{d}_{name}.png").as_posix() for d in ("up", "down"))
    return f"""
* {{ font-family: "Segoe UI"; font-size: 10.5pt; color: {c['text']}; }}
QMainWindow, QDialog, QWidget#page {{ background: {c['bg']}; }}
QWidget#sidebar {{ background: {c['panel']}; border-right: 1px solid {c['border']}; }}
QFrame#card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; }}
QLabel#h1 {{ font-size: 18pt; font-weight: 600; }}
QLabel#h2 {{ font-size: 13pt; font-weight: 600; }}
QLabel#muted, QLabel[muted="true"] {{ color: {c['muted']}; }}
QFrame#banner, QFrame#bannerBad, QFrame#bannerOk {{ background: {c['panel2']}; border-left: 4px solid {c['warn']}; border-radius: 6px; }}
QFrame#bannerBad {{ border-left-color: {c['danger']}; }}
QFrame#bannerOk {{ border-left-color: {c['ok']}; }}
QLabel#banner {{ padding: 8px 12px; }}
QPushButton {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:disabled {{ color: {c['muted']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['accent_text']}; border: none; font-weight: 600; padding: 10px 22px; font-size: 11.5pt; }}
QPushButton#primary:hover {{ background: {c['accent2']}; }}
QPushButton#primary:disabled {{ background: {c['border']}; color: {c['muted']}; }}
QPushButton#step {{ text-align: left; padding: 12px 14px; border: none; border-radius: 8px; background: transparent; font-size: 11pt; }}
QPushButton#step:hover {{ background: {c['hover']}; }}
QPushButton#step:checked {{ background: {c['accent']}; color: {c['accent_text']}; font-weight: 600; }}
QPushButton#choice {{ padding: 8px 18px; }}
QPushButton#choice:checked, QPushButton#lang:checked, QToolButton#note:checked {{ background: {c['accent']}; color: {c['accent_text']};
    border-color: {c['accent']}; font-weight: 600; }}
QPushButton#lang {{ border-radius: 0; padding: 7px 0; }}
QPushButton#link {{ border: none; background: transparent; color: {c['accent2']}; text-decoration: underline; padding: 2px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {c['input']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 5px 8px; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 24px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 22px;
    background: {c['panel2']}; border-left: 1px solid {c['border']}; border-top-right-radius: 6px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 22px;
    background: {c['panel2']}; border-left: 1px solid {c['border']}; border-bottom-right-radius: 6px; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background: {c['hover']}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{up}"); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{down}"); width: 9px; height: 9px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 9px; height: 9px; }}
QToolButton {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 7px 12px; }}
QToolButton:hover {{ background: {c['hover']}; }}
QToolButton:disabled {{ color: {c['muted']}; }}
QToolButton#note {{ padding: 0; font-size: 13pt; }}
QToolButton::menu-indicator {{ image: none; }}
QGroupBox {{ border: 1px solid {c['border']}; border-radius: 8px; margin-top: 10px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; selection-background-color: {c['accent']}; }}
QListWidget, QTreeWidget, QTableWidget {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 8px; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{ background: {c['accent']}; color: {c['accent_text']}; }}
QHeaderView::section {{ background: {c['panel2']}; border: none; padding: 6px; }}
QProgressBar {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 6px; text-align: center; height: 20px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 6px; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 8px; }}
QTabBar::tab {{ background: {c['panel2']}; padding: 7px 14px; border-top-left-radius: 6px; border-top-right-radius: 6px; }}
QTabBar::tab:selected {{ background: {c['accent']}; color: {c['accent_text']}; }}
QSlider::groove:horizontal {{ height: 6px; background: {c['panel2']}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {c['accent']}; width: 16px; margin: -6px 0; border-radius: 8px; }}
QSplitter::handle {{ background: {c['border']}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {c['panel2']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 2px solid {c['muted']}; border-radius: 4px; background: {c['input']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url("{(THEME_DIR / f'check_{name}.png').as_posix()}"); }}
QLabel#brand {{ font-family: "Palatino Linotype", "Book Antiqua", Georgia, serif; font-size: 16pt; font-weight: 700; }}
QLabel#version {{ color: {c['muted']}; font-size: 9pt; }}
"""


def apply_theme(app, name: str = "dark") -> None:
    global _current
    _current = name if name in PALETTES else "dark"
    c = colors()
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(c["bg"]))
    pal.setColor(QPalette.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.Base, QColor(c["input"]))
    pal.setColor(QPalette.Text, QColor(c["text"]))
    pal.setColor(QPalette.Button, QColor(c["panel2"]))
    pal.setColor(QPalette.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.Highlight, QColor(c["accent"]))
    pal.setColor(QPalette.HighlightedText, QColor(c["accent_text"]))
    app.setPalette(pal)
    app.setStyleSheet(qss(c, _current))


def app_icon() -> QIcon:
    p = THEME_DIR / "icon.ico"
    return QIcon(str(p)) if p.exists() else QIcon()
