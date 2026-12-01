from pathlib import Path
import shutil, py_compile

p = Path(__file__).resolve().parent / "skins.py"
shutil.copy2(p, p.with_suffix(".py.bak_ocp"))
txt = p.read_text(encoding="utf-8")

if '"robocop_ocp"' not in txt:
    txt = txt.replace('"robocop",', '"robocop",\n    "robocop_ocp",', 1)

qss = '''
# ===== TEMA ROBOCOP OCP 3D BISELADO =====
ROBOCOP_OCP_QSS = """
QMainWindow, QDialog, QWidget#root { background: #070b0f; color: #e0f7fa; }
QWidget { color: #e0f7fa; }
QWidget#tabstrip {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #23313d, stop:0.12 #151e26, stop:0.88 #0c1217, stop:1 #06090c);
    border-top: 1px solid #486378; border-bottom: 2px solid #00e5ff;
}
QTabWidget::pane { border: none; background: #070b0f; }
QTabBar { background: transparent; qproperty-drawBase: 0; }
QTabBar::tab {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2b3b4a, stop:0.15 #1a2530, stop:0.85 #10171f, stop:1 #0a0f14);
    color: #93aebf; padding: 7px 14px; margin: 5px 2px 0 2px;
    border-top: 2px solid #56758c; border-left: 1px solid #3c5466; border-right: 1px solid #0d131a; border-bottom: none;
    border-top-left-radius: 7px; border-top-right-radius: 7px; min-width: 115px; max-width: 220px;
}
QTabBar::tab:hover:!selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #35495c, stop:0.5 #1f2e3b, stop:1 #131d26);
    color: #ffffff; border-top: 2px solid #00e5ff;
}
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #294659, stop:0.2 #182b38, stop:0.85 #101d26, stop:1 #0c161d);
    color: #00e5ff; font-weight: 700; border-top: 2px solid #00e5ff; border-left: 1px solid #00b8d4; border-right: 1px solid #006064;
}
QWidget#toolbar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #283745, stop:0.08 #1b2630, stop:0.5 #131c24, stop:0.92 #0c1217, stop:1 #06090c);
    border-top: 1px solid #4d6a80; border-bottom: 2px solid #00b8d4;
}
QToolButton, QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #324454, stop:0.15 #212e3b, stop:0.85 #141c24, stop:1 #0d1318);
    border-top: 1px solid #5c7c94; border-left: 1px solid #496478; border-right: 1px solid #0c1117; border-bottom: 2px solid #080b0f;
    border-radius: 6px; padding: 5px 10px; color: #cceef5; font-weight: 600;
}
QToolButton:hover, QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b5366, stop:0.5 #233545, stop:1 #16222e);
    border: 1px solid #00e5ff; color: #ffffff;
}
QToolButton#newtab { background: #18232e; border: 1px solid #56758c; border-radius: 13px; padding: 4px; }
QFrame#omnibox {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #060a0e, stop:1 #0d151d);
    border-top: 2px solid #05080b; border-left: 1px solid #0a121a; border-right: 1px solid #2b4457; border-bottom: 1px solid #00b8d4;
    border-radius: 17px;
}
QFrame#omnibox:hover, QFrame#omnibox[focused="true"] { border: 1px solid #00e5ff; }
QFrame#omnibox QLineEdit { background: transparent; border: none; color: #e0f7fa; }
QFrame#omnibox QToolButton { background: transparent; border: none; }
QLabel#shieldcount { color: #ff1744; font-weight: 700; }
QLabel#badge {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #9c1926, stop:1 #540b12);
    border-top: 1px solid #ff5252; border-bottom: 2px solid #2e0508; color: #ffffff; font-weight: 700; border-radius: 10px; padding: 2px 10px;
}
QMenu { background: #0d151d; border: 1px solid #00e5ff; border-radius: 8px; padding: 5px; color: #e0f7fa; }
QMenu::item:selected { background: #173647; color: #00e5ff; }
QStatusBar { background: #070b0f; border-top: 1px solid #283e4f; color: #93aebf; }
"""
_stylesheet_prev_ocp = stylesheet
def stylesheet(asset_dir):
    css = _stylesheet_prev_ocp(asset_dir)
    try:
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        if f.is_file() and f.read_text(encoding="utf-8").strip().lower() == "robocop_ocp":
            css += ROBOCOP_OCP_QSS
    except Exception:
        pass
    return css
'''
if "ROBOCOP_OCP_QSS" not in txt:
    p.write_text(txt + qss, encoding="utf-8")
py_compile.compile(str(p), doraise=True)
print("PARTE 1 OK")
