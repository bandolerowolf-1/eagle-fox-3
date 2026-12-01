#!/usr/bin/env python3
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
SKINS_FILE = ROOT / "skins.py"
PAGES_FILE = ROOT / "pages.py"

# 1. Respaldo de seguridad antes de tocar nada
shutil.copy2(SKINS_FILE, ROOT / "skins.py.bak_ocp")
shutil.copy2(PAGES_FILE, ROOT / "pages.py.bak_ocp")

# 2. Bloque QSS puro para RoboCop OCP (solo se activa si tema == "robocop_ocp")
ROBOCOP_OCP_BLOCK = '''

# ===== TEMA ROBOCOP OCP (agregado por aplicar_tema_robocop_ocp.py) =====
ROBOCOP_OCP_QSS = """
/* ===== TEMA ROBOCOP OCP (acero Detroit + circuitos cian #00E5FF + sirena roja) ===== */
QMainWindow, QDialog, QWidget#root {
    background: #080d12;
    color: #e0f7fa;
}
QWidget {
    color: #e0f7fa;
}

/* Franja superior de pestanas estilo blindaje OCP */
QWidget#tabstrip {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #18232e, stop:0.5 #0f171f, stop:1 #090e14);
    border-bottom: 1px solid #00b8d4;
}
QTabWidget::pane {
    border: none;
    background: #080d12;
}
QTabBar {
    background: transparent;
    qproperty-drawBase: 0;
}
QTabBar::tab {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22303d, stop:1 #111921);
    color: #8fa8b8;
    padding: 7px 14px;
    margin: 5px 2px 0 2px;
    border: 1px solid #2c4152;
    border-bottom: none;
    border-top: 2px solid #3c5970;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    min-width: 115px;
    max-width: 220px;
}
QTabBar::tab:hover:!selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2a3d4d, stop:1 #16222c);
    color: #ffffff;
    border-top: 2px solid #00e5ff;
}
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1d3545, stop:0.65 #11222e, stop:1 #0c1720);
    color: #00e5ff;
    font-weight: 700;
    border-top: 2px solid #00e5ff;
    border-left: 1px solid #00838f;
    border-right: 1px solid #00838f;
}

/* Barra de herramientas metalica */
QWidget#toolbar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1b2733, stop:0.5 #121b24, stop:1 #0b1117);
    border-top: 1px solid #2b4254;
    border-bottom: 2px solid #00e5ff;
}
QToolButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #253545, stop:1 #131d26);
    border: 1px solid #2f485c;
    border-radius: 6px;
    padding: 5px;
    color: #b2ebf2;
}
QToolButton:hover {
    border: 1px solid #00e5ff;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2e4559, stop:1 #182633);
}
QToolButton:pressed {
    background: #103242;
    border: 1px solid #ff1744;
}
QToolButton:checked {
    background: #143847;
    border: 1px solid #00e5ff;
}
QToolButton#newtab {
    background: #131e29;
    border: 1px solid #2e4a5e;
    border-radius: 13px;
    padding: 4px;
}
QToolButton#newtab:hover {
    border: 1px solid #00e5ff;
    background: #1c2f40;
}

/* Omnibox HUD tactico */
QFrame#omnibox {
    background: #091017;
    border: 1px solid #0097a7;
    border-radius: 17px;
}
QFrame#omnibox:hover {
    border: 1px solid #00e5ff;
}
QFrame#omnibox[focused="true"] {
    border: 1px solid #00e5ff;
    background: #060b10;
}
QFrame#omnibox QLineEdit {
    background: transparent;
    border: none;
    color: #e0f7fa;
    selection-background-color: #00e5ff;
    selection-color: #060b10;
}
QFrame#omnibox QToolButton {
    background: transparent;
    border: none;
}
QFrame#omnibox QToolButton:hover {
    background: rgba(0, 229, 255, 0.16);
}

/* Contadores y badges con destello sirena */
QLabel#shieldcount {
    color: #ff1744;
    font-weight: 700;
}
QLabel#badge {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #7a1520, stop:1 #4a0a10);
    border: 1px solid #ff1744;
    color: #ffffff;
    font-weight: 700;
    border-radius: 10px;
    padding: 2px 9px;
}

/* Botones laterales (Radio, Musica, Sniffer) */
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #233342, stop:1 #121b24);
    border: 1px solid #2f495e;
    border-radius: 6px;
    padding: 5px 12px;
    color: #b2ebf2;
    font-weight: 600;
}
QPushButton:hover {
    border: 1px solid #00e5ff;
    color: #ffffff;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2d4357, stop:1 #182530);
}
QPushButton:pressed {
    border: 1px solid #ff1744;
}
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #00b8d4, stop:1 #006064);
    border: 1px solid #00e5ff;
    color: #ffffff;
    font-weight: 700;
}

/* Menus desplegables */
QMenu {
    background: #0d151d;
    border: 1px solid #00b8d4;
    border-radius: 8px;
    padding: 5px;
    color: #e0f7fa;
}
QMenu::item:selected {
    background: #173445;
    color: #00e5ff;
}
QStatusBar {
    background: #080d12;
    border-top: 1px solid #1f3647;
    color: #8fa8b8;
}
"""

_stylesheet_prev_ocp = stylesheet

def stylesheet(asset_dir):
    css = _stylesheet_prev_ocp(asset_dir)
    try:
        from pathlib import Path
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        if f.is_file() and f.read_text(encoding="utf-8").strip().lower() == "robocop_ocp":
            css += ROBOCOP_OCP_QSS
    except Exception:
        pass
    return css
'''

skins_txt = SKINS_FILE.read_text(encoding="utf-8")
if '"robocop_ocp"' not in skins_txt:
    skins_txt = skins_txt.replace('"robocop",', '"robocop",\n    "robocop_ocp",', 1)
if "ROBOCOP_OCP_QSS" not in skins_txt:
    skins_txt += ROBOCOP_OCP_BLOCK
SKINS_FILE.write_text(skins_txt, encoding="utf-8")

# 3. Gancho limpio en pages.py para renderizar el fondo de RoboCop OCP en Nueva Pestana
PAGES_OCP_HOOK = '''

# ===== HOOK VISUAL ROBOCOP OCP EN NUEVA PESTANA =====
_newtab_html_orig_ocp = newtab_html

def newtab_html(engine_template: str, tiles: list[tuple[str, str]], blocked_total: int, mode_label: str) -> str:
    html_out = _newtab_html_orig_ocp(engine_template, tiles, blocked_total, mode_label)
    try:
        from pathlib import Path
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        if not (f.is_file() and f.read_text(encoding="utf-8").strip().lower() == "robocop_ocp"):
            return html_out

        bg_b64 = ""
        mime = "image/jpeg"
        for fname, m in (("robocop_ocp_bg.jpg", "image/jpeg"), ("robocop_ocp_bg.png", "image/png"), ("robocop_ocp_bg.webp", "image/webp")):
            p = app_dir() / fname
            if p.exists():
                bg_b64 = base64.b64encode(p.read_bytes()).decode()
                mime = m
                break

        if not bg_b64:
            return html_out

        ocp_override_css = f"""
        <style id="robocop-ocp-style">
          body {{
            background: radial-gradient(circle at center, rgba(10, 18, 26, 0.35) 0%, rgba(6, 10, 15, 0.85) 100%),
                        url('data:{mime};base64,{bg_b64}') no-repeat center center fixed !important;
            background-size: cover !important;
          }}
          img.logo {{
            border-radius: 18px !important;
            border: 2px solid #00e5ff !important;
            box-shadow: 0 0 22px rgba(0, 229, 255, 0.55) !important;
          }}
          input, .search, .search-box, form {{
            background: rgba(12, 20, 28, 0.72) !important;
            backdrop-filter: blur(10px) !important;
            border: 1px solid rgba(0, 229, 255, 0.6) !important;
            box-shadow: 0 4px 20px rgba(0, 0, 0, 0.65) !important;
            color: #ffffff !important;
          }}
          .tile, .shortcut, a.card {{
            background: rgba(14, 24, 34, 0.72) !important;
            backdrop-filter: blur(8px) !important;
            border: 1px solid rgba(0, 229, 255, 0.4) !important;
            transition: all 0.22s ease !important;
          }}
          .tile:hover, .shortcut:hover, a.card:hover {{
            border-color: #ff1744 !important;
            box-shadow: 0 0 16px rgba(255, 23, 68, 0.65) !important;
            transform: translateY(-3px) !important;
          }}
        </style>
        """
        if "</head>" in html_out:
            html_out = html_out.replace("</head>", ocp_override_css + "\n</head>", 1)
    except Exception:
        pass
    return html_out
'''

pages_txt = PAGES_FILE.read_text(encoding="utf-8")
if "robocop-ocp-style" not in pages_txt:
    pages_txt += PAGES_OCP_HOOK
    PAGES_FILE.write_text(pages_txt, encoding="utf-8")

print("OK: Tema 'robocop_ocp' instalado limpiamente sin modificar temas anteriores.")
