"""Tema EAGLE FOX: aspecto tipo Chromium (pestanas que se funden con la barra,
omnibox en pastilla) con la paleta del aguila de Eagle Claw: azul noche, rojo y cian.

Compatible con la version anterior: se mantienen todas las claves de C y la
firma stylesheet(asset_dir). Las claves nuevas solo se anaden.
"""
from __future__ import annotations

from pathlib import Path

import icons

C = {
    # --- claves originales (otros modulos las usan) ---
    "bg": "#070A12",         # fondo general
    "surface": "#0F1628",    # barra de herramientas, menus, paneles
    "surface2": "#161E36",   # campos y omnibox enfocado
    "surface3": "#202B4A",   # pestana activa en paneles, botones
    "border": "#27345A",
    "text": "#E8EDFF",
    "muted": "#9AA6C7",      # un poco mas claro: mejor contraste sobre bg
    "red": "#FF3355",
    "red_dim": "#7A1F33",
    "cyan": "#22E6FF",
    "cyan_dim": "#0E5A68",
    "ok": "#31E0A1",
    # --- claves nuevas ---
    "tabstrip": "#04060C",   # franja de pestanas (mas oscura que la barra)
    "omnibox": "#1A2342",    # fondo de la barra de direcciones (mas clara que la barra)
    "hover": "rgba(255, 255, 255, 18)",
    "press": "rgba(255, 255, 255, 30)",
    "warn": "#FFB020",
    "tor": "#8E5BB0",
    "red_hover": "#FF5873",
}


def _export_assets(asset_dir: Path) -> dict[str, str]:
    asset_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "close": ("close", C["muted"]),
        "close_hover": ("close", C["red"]),
        "down": ("down", C["muted"], 12),
        "up": ("up", C["muted"], 10),
        "spin_down": ("down", C["muted"], 10),
        "check": ("check", "#04060C", 12),
    }
    out: dict[str, str] = {}
    for key, spec in files.items():
        name, color = spec[0], spec[1]
        size = spec[2] if len(spec) > 2 else 14
        p = asset_dir / f"{key.replace('_', '-')}.png"
        icons.export_png(name, p, color, size)
        out[key] = p.as_posix()
    return out


def stylesheet(asset_dir: Path) -> str:
    c = dict(C)
    c.update(_export_assets(asset_dir))
    return """
* { font-family: "Segoe UI", "Inter", "Noto Sans", "Ubuntu", sans-serif; font-size: 13px; }
QMainWindow, QDialog, QWidget#root { background: %(bg)s; color: %(text)s; }
QWidget { color: %(text)s; }
QToolTip { background: %(surface3)s; color: %(text)s; border: 1px solid %(border)s; border-radius: 6px; padding: 4px 8px; }

QWidget#tabstrip { background: %(tabstrip)s; }

/* ---- pestanas (estilo Chromium: la activa se funde con la barra de herramientas) ---- */
QTabWidget::pane { border: none; background: %(bg)s; }
QTabBar { background: %(tabstrip)s; qproperty-drawBase: 0; }
QTabBar::tab {
    background: transparent; color: %(muted)s;
    padding: 8px 10px 8px 12px; margin: 6px 1px 0 1px;
    border: none; border-top-left-radius: 10px; border-top-right-radius: 10px;
    border-bottom-left-radius: 0; border-bottom-right-radius: 0;
    min-width: 110px; max-width: 220px;
}
QTabBar::tab:hover:!selected { background: %(hover)s; color: %(text)s; }
QTabBar::tab:selected { background: %(surface)s; color: %(text)s; border-top: 2px solid %(cyan)s; }
QTabBar::close-button { image: url(%(close)s); subcontrol-position: right; border-radius: 8px; padding: 2px; }
QTabBar::close-button:hover { image: url(%(close_hover)s); background: %(hover)s; }

/* ---- barra de herramientas ---- */
QWidget#toolbar { background: %(surface)s; border-bottom: 1px solid %(border)s; }
QToolButton { background: transparent; border: none; border-radius: 8px; padding: 6px; }
QToolButton:hover { background: %(hover)s; }
QToolButton:pressed { background: %(press)s; }
QToolButton:checked { background: %(surface3)s; }
QToolButton:disabled { background: transparent; }
QToolButton::menu-indicator { image: none; width: 0px; }
QToolButton#newtab { background: transparent; border-radius: 14px; padding: 4px; }
QToolButton#newtab:hover { background: %(hover)s; }
QToolButton#newtab:pressed { background: %(press)s; }

/* ---- omnibox ---- */
QFrame#omnibox { background: %(omnibox)s; border: 1px solid transparent; border-radius: 18px; }
QFrame#omnibox:hover { border: 1px solid %(border)s; }
QFrame#omnibox[focused="true"] { border: 1px solid %(cyan)s; background: %(bg)s; }
QFrame#omnibox QLineEdit { background: transparent; border: none; color: %(text)s; selection-background-color: %(cyan_dim)s; padding: 6px 2px; }
QFrame#omnibox QToolButton { padding: 4px; border-radius: 12px; }
QLabel#shieldcount { color: %(cyan)s; font-weight: 600; font-size: 11px; padding-right: 2px; }
QLabel#badge { background: %(red)s; color: white; border-radius: 9px; padding: 2px 9px; font-weight: 600; font-size: 11px; }
QLabel#badge[kind="tor"] { background: %(tor)s; }
QLabel#badge[kind="proxy"] { background: %(cyan_dim)s; color: %(text)s; }
QLabel#badge[kind="private"] { background: %(red_dim)s; color: %(text)s; }

/* ---- listas, campos, botones ---- */
QListWidget, QTextEdit, QPlainTextEdit {
    background: %(surface)s; border: 1px solid %(border)s; border-radius: 10px; padding: 4px; outline: 0;
}
QListWidget::item { padding: 7px 8px; border-radius: 8px; }
QListWidget::item:hover { background: %(hover)s; }
QListWidget::item:selected { background: %(surface3)s; color: %(text)s; }
QLineEdit, QSpinBox, QComboBox {
    background: %(surface)s; border: 1px solid %(border)s; border-radius: 9px; padding: 6px 9px;
    selection-background-color: %(cyan_dim)s;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid %(cyan)s; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: %(muted)s; background: %(bg)s; }
QSpinBox { padding-right: 26px; }
QSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 22px; border: none;
    border-top-right-radius: 8px; background: transparent; }
QSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 22px; border: none;
    border-bottom-right-radius: 8px; background: transparent; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: %(hover)s; }
QSpinBox::up-arrow { image: url(%(up)s); width: 10px; height: 10px; }
QSpinBox::down-arrow { image: url(%(spin_down)s); width: 10px; height: 10px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url(%(down)s); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: %(surface)s; border: 1px solid %(border)s; selection-background-color: %(surface3)s; outline: 0; }
QPushButton { background: %(surface3)s; border: 1px solid %(border)s; border-radius: 9px; padding: 7px 14px; }
QPushButton:hover { border: 1px solid %(cyan)s; }
QPushButton:pressed { background: %(border)s; }
QPushButton:disabled { color: %(muted)s; background: %(surface)s; border: 1px solid %(border)s; }
QPushButton:focus { border: 1px solid %(cyan)s; }
QPushButton#primary { background: %(red)s; border: 1px solid %(red)s; color: white; font-weight: 600; }
QPushButton#primary:hover { background: %(red_hover)s; border: 1px solid %(red_hover)s; }
QCheckBox, QRadioButton { spacing: 8px; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; border: 1px solid %(border)s; background: %(surface)s; border-radius: 4px; }
QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border: 1px solid %(cyan)s; }
QCheckBox::indicator:checked { background: %(cyan)s; border: 1px solid %(cyan)s; image: url(%(check)s); }
QRadioButton::indicator:checked { border: 1px solid %(cyan)s;
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
                stop:0 %(cyan)s, stop:0.4 %(cyan)s, stop:0.5 %(surface)s, stop:1 %(surface)s); }
QListWidget::indicator { width: 16px; height: 16px; border: 1px solid %(border)s; background: %(surface)s; border-radius: 4px; }
QListWidget::indicator:hover { border: 1px solid %(cyan)s; }
QListWidget::indicator:checked { background: %(cyan)s; border: 1px solid %(cyan)s; image: url(%(check)s); }
QProgressBar { background: %(surface)s; border: none; border-radius: 3px; height: 6px; text-align: center; color: transparent; }
QProgressBar::chunk { border-radius: 3px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 %(red)s, stop:1 %(cyan)s); }
QLabel#h1 { font-size: 20px; font-weight: 700; }
QLabel#muted { color: %(muted)s; }

/* ---- barra lateral y paneles ---- */
QDockWidget { color: %(text)s; titlebar-close-icon: none; }
QDockWidget::title { background: %(surface)s; padding: 6px 10px; border-bottom: 1px solid %(border)s; }
QListWidget#settingsnav { background: %(surface)s; border: none; border-right: 1px solid %(border)s; border-radius: 0; }
QListWidget#settingsnav::item { padding: 10px 14px; }
QTabWidget#sidetabs QTabBar { background: %(surface)s; }
QTabWidget#sidetabs QTabBar::tab { min-width: 60px; padding: 6px 10px; margin: 4px 2px; border-radius: 8px; border-top: none; }
QTabWidget#sidetabs QTabBar::tab:selected { background: %(surface3)s; border-top: none; }

/* ---- menus ---- */
QMenu { background: %(surface)s; border: 1px solid %(border)s; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 7px 22px 7px 14px; border-radius: 7px; }
QMenu::item:selected { background: %(surface3)s; }
QMenu::item:disabled { color: %(muted)s; }
QMenu::separator { height: 1px; background: %(border)s; margin: 5px 8px; }

/* ---- barras de desplazamiento ---- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: %(border)s; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: %(cyan_dim)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: %(border)s; border-radius: 5px; min-width: 30px; }
QScrollBar::handle:horizontal:hover { background: %(cyan_dim)s; }
QStatusBar { background: %(surface)s; color: %(muted)s; border-top: 1px solid %(border)s; }
QMessageBox { background: %(surface)s; }
""" % c

# ===== GESTOR DE SKINS (centralizado en skins.py) =====
_base_stylesheet = stylesheet

def stylesheet(asset_dir: Path) -> str:
    css = _base_stylesheet(asset_dir)
    try:
        import skins
        return skins.aplicar_qss(css, asset_dir)
    except Exception:
        return css
