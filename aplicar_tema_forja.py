#!/usr/bin/env python3
"""Agrega el TEMA FORJA (placas de acero industrial + ambar de peligro + HUD verde-azulado)
a Eagle Fox como TERCER tema, apilable sobre el original o sobre el tema mecha ya instalado.

No modifica nada del codigo existente: solo agrega al final de theme.py y pages.py unas
funciones que envuelven a la version ACTUAL de stylesheet() y newtab_html() (la que este
activa en ese momento, sea la original o la del tema mecha). Con otro tema activo, todo
queda exactamente igual.

No usa NINGUN selector generico de widget (QPushButton, QToolButton, QLineEdit, QMenu a secas):
todo va anclado con selectores descendientes de #root / #toolbar / #tabstrip / #omnibox /
#sidetabs, para que sea IMPOSIBLE que esto toque el boton de Radio, el reproductor, o el
boton de Sniffer (son QPushButton sueltos, en una ventana aparte).

  cd ~/Escritorio/eagle-fox
  python3 ~/Descargas/aplicar_tema_forja.py            # instala (con respaldo)
  python3 ~/Descargas/aplicar_tema_forja.py activar    # usa el tema forja (reinicia Eagle Fox)
  python3 ~/Descargas/aplicar_tema_forja.py original   # vuelve al tema de siempre (quita cualquier tema)

Para volver al tema mecha despues de haber activado forja:
  python3 ~/Descargas/aplicar_tema_mecha.py activar

Si algo no coincide NO escribe nada. Respaldos: ~/theme_antes_forja.py y ~/pages_antes_forja.py

IMPORTANTE: hay que REINICIAR Eagle Fox por completo (no solo cerrar una ventana) para que
el cambio de toolbar/pestanas se vea. Si el proceso no muere con 'Ctrl+Q' o la X, usa:
  pkill -f "python.*main.py"
"""
import py_compile, re, shutil, sys, tempfile
from pathlib import Path

FORJA_QSS = r'''
/* ===== TEMA FORJA (placas de acero + ambar de peligro + HUD verde-azulado) ===== */

/* Franja de pestanas: placa de acero remachada */
#tabstrip {
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #2a2e33, stop:0.08 #1c2024,
                               stop:0.5 #14171a, stop:1 #0c0e10);
  border-bottom: 2px solid #ff9a1f;
}
#tabstrip QTabBar::tab {
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #3a4046, stop:1 #1b1f23);
  color: #9fb0ad;
  padding: 7px 14px;
  margin: 6px 2px 0 2px;
  border: 1px solid #10292b;
  border-bottom: none;
  border-top: 2px solid #4a545c;
  border-top-left-radius: 3px;
  border-top-right-radius: 3px;
  min-width: 110px;
  max-width: 220px;
}
#tabstrip QTabBar::tab:hover:!selected {
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #454d54, stop:1 #21262b);
  color: #eaf7f4;
  border-top: 2px solid #2be6c8;
}
#tabstrip QTabBar::tab:selected {
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #2a2016, stop:0.6 #1a1510, stop:1 #14171a);
  color: #ffd9a0;
  font-weight: 600;
  border-top: 2px solid #ff9a1f;
  border-left: 1px solid #7a4a0f;
  border-right: 1px solid #7a4a0f;
}
#newtab {
  background: #1b1f23;
  border: 1px solid #39404a;
  border-radius: 14px;
  padding: 4px;
}
#newtab:hover {
  border: 1px solid #2be6c8;
  background: #232a30;
}

/* Barra de herramientas: panel industrial con franja de peligro inferior */
#toolbar {
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #272c31, stop:0.5 #1a1e22, stop:1 #101316);
  border-top: 1px solid #454d54;
  border-bottom: 2px solid #ff9a1f;
}
#toolbar QToolButton {
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #343b42, stop:1 #1a1e22);
  border: 1px solid #39414a;
  border-radius: 5px;
  padding: 5px;
}
#toolbar QToolButton:hover {
  border: 1px solid #2be6c8;
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #3d464f, stop:1 #212830);
}
#toolbar QToolButton:pressed {
  background: #3a2810;
  border: 1px solid #ff9a1f;
}
#toolbar QToolButton:checked {
  background: #2a3a33;
  border: 1px solid #2be6c8;
}

/* Omnibox: visor de HUD */
#omnibox {
  background: #0c0f11;
  border: 1px solid #39414a;
  border-radius: 6px;
}
#omnibox:hover {
  border: 1px solid #ff9a1f;
}
#omnibox[focused="true"] {
  border: 1px solid #2be6c8;
  background: #090c0d;
}
#omnibox QLineEdit {
  background: transparent;
  border: none;
  color: #eaf7f4;
  selection-background-color: #2be6c8;
  selection-color: #0c0f11;
}
#omnibox QToolButton {
  background: transparent;
  border: none;
  border-radius: 4px;
}
#omnibox QToolButton:hover {
  background: rgba(43, 230, 200, 0.16);
}
#shieldcount {
  color: #2be6c8;
  font-weight: 700;
}
#badge {
  background: #ff9a1f;
  color: #141414;
  border: 1px solid #ffc87a;
  border-radius: 10px;
  padding: 2px 9px;
  font-weight: 700;
}

/* Barra lateral: marcadores / historial / descargas */
#sidetabs::pane {
  background: #14171a;
  border: 1px solid #39414a;
}
#sidetabs QTabBar::tab {
  background: #1b1f23;
  color: #9fb0ad;
  padding: 6px 10px;
  border: 1px solid #39414a;
}
#sidetabs QTabBar::tab:selected {
  background: #262b1a;
  color: #ffd9a0;
  border-bottom: 2px solid #ff9a1f;
}
#sidetabs QListWidget {
  background: #101316;
  color: #d7e6e2;
  border: none;
}
#sidetabs QListWidget::item:selected {
  background: #203a35;
  color: #2be6c8;
}

/* Menus colgados de la ventana principal (menu hamburguesa, clic derecho, escudo) */
#root QMenu {
  background: #16191c;
  border: 1px solid #ff9a1f;
  border-radius: 6px;
  padding: 5px;
  color: #eaf7f4;
}
#root QMenu::item:selected {
  background: #2a3a33;
  color: #2be6c8;
}

QStatusBar {
  background: #0c0f11;
  border-top: 1px solid #39414a;
  color: #9fb0ad;
}
'''

FORJA_NEWTAB_CSS = r'''
/* ===== TEMA FORJA: nueva pestana (placas remachadas + HUD) ===== */
:root {
  --bg: #0c0f11; --surface: #14171a; --surface2: #1b1f23;
  --border: #39414a; --amber: #ff9a1f; --hud: #2be6c8;
  --text: #eaf7f4;
}
body {
  background:
    repeating-linear-gradient(135deg, rgba(255,154,31,0.05) 0 2px, transparent 2px 40px),
    radial-gradient(600px 300px at 50% 0%, rgba(43,230,200,0.10), transparent 70%),
    linear-gradient(180deg, #14171a 0%, #0a0c0e 100%) !important;
}
/* Marco de placas remachadas */
body::before {
  content: "";
  position: fixed;
  inset: 10px;
  pointer-events: none;
  z-index: 0;
  border: 3px solid #39414a;
  border-radius: 10px;
  box-shadow:
    inset 0 0 0 2px #0c0f11,
    inset 0 0 50px rgba(0,0,0,0.85),
    0 0 18px rgba(255,154,31,0.22);
  background:
    radial-gradient(circle 5px at 24px 24px, #5b6670 0 60%, transparent 62%) top left no-repeat,
    radial-gradient(circle 5px at calc(100% - 24px) 24px, #5b6670 0 60%, transparent 62%) top right no-repeat,
    radial-gradient(circle 5px at 24px calc(100% - 24px), #5b6670 0 60%, transparent 62%) bottom left no-repeat,
    radial-gradient(circle 5px at calc(100% - 24px) calc(100% - 24px), #5b6670 0 60%, transparent 62%) bottom right no-repeat;
}
body::after {
  content: "";
  position: fixed;
  left: 50%;
  bottom: 16px;
  width: min(420px, 55vw);
  height: 2px;
  transform: translateX(-50%);
  pointer-events: none;
  z-index: 0;
  background: linear-gradient(90deg, transparent, #ff9a1f, #2be6c8, #ff9a1f, transparent);
  box-shadow: 0 0 10px #ff9a1f;
}
.tile, .tiles a {
  background: linear-gradient(180deg, rgba(58,65,74,0.6), rgba(12,15,17,0.9)) !important;
  border: 1px solid #39414a !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.08), 0 4px 10px rgba(0,0,0,0.6);
}
.tile:hover, .tiles a:hover {
  border-color: #2be6c8 !important;
  box-shadow: 0 0 12px rgba(43,230,200,0.45), inset 0 0 8px rgba(255,154,31,0.2);
}
input {
  background: #0a0c0e !important;
  border: 1px solid #39414a !important;
  border-radius: 10px !important;
  box-shadow: inset 0 0 12px #000;
}
input:focus {
  border-color: #2be6c8 !important;
  box-shadow: inset 0 0 12px #000, 0 0 12px rgba(43,230,200,0.35);
}
h1 {
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: #ffd9a0 !important;
  text-shadow: 0 0 12px rgba(255,154,31,0.55), 0 0 20px rgba(43,230,200,0.2);
}
'''

WRAP_THEME = '''

# ===== TEMA FORJA (agregado por aplicar_tema_forja.py; no modifica nada de arriba) =====
FORJA_QSS = %(qss)r
_stylesheet_forja_base = stylesheet


def _tema_activo_forja() -> str:
    try:
        from pathlib import Path
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        return f.read_text(encoding="utf-8").strip().lower() if f.is_file() else "original"
    except Exception:
        return "original"


def stylesheet(asset_dir):
    css = _stylesheet_forja_base(asset_dir)
    if _tema_activo_forja() == "forja":
        css += FORJA_QSS
    return css
'''

WRAP_PAGES = '''

# ===== TEMA FORJA: nueva pestana (agregado por aplicar_tema_forja.py) =====
FORJA_NEWTAB_CSS = %(css)r
_newtab_html_forja_base = newtab_html


def newtab_html(*args, **kwargs):
    html = _newtab_html_forja_base(*args, **kwargs)
    try:
        from pathlib import Path
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        if f.is_file() and f.read_text(encoding="utf-8").strip().lower() == "forja" and "</style>" in html:
            html = html.replace("</style>", FORJA_NEWTAB_CSS + "</style>", 1)
    except Exception:
        pass
    return html
'''

FLAG = Path.home() / ".config" / "eaglefox" / "tema.txt"
if len(sys.argv) > 1 and sys.argv[1] in ("activar", "original"):
    FLAG.parent.mkdir(parents=True, exist_ok=True)
    FLAG.write_text("forja" if sys.argv[1] == "activar" else "original", encoding="utf-8")
    sys.exit(f"Tema {'forja' if sys.argv[1] == 'activar' else 'original'} guardado. "
             f"Reinicia Eagle Fox POR COMPLETO (pkill -f 'python.*main.py' si hace falta).")

T, P = Path("theme.py"), Path("pages.py")
if not (T.is_file() and P.is_file()):
    sys.exit("Corre esto dentro de ~/Escritorio/eagle-fox (no veo theme.py / pages.py).")

t, p = T.read_text(encoding="utf-8"), P.read_text(encoding="utf-8")
if "TEMA FORJA" in t or "TEMA FORJA" in p:
    sys.exit("El tema forja ya esta instalado; restaura primero el respaldo si quieres actualizarlo.")

# Al menos 1 (no exactamente 1): puede ser el original, o el ya apilado con el tema mecha.
if len(re.findall(r"(?m)^def stylesheet\(", t)) < 1:
    sys.exit("ABORTADO (no se escribio nada): no encuentro 'def stylesheet(' en theme.py")
if len(re.findall(r"(?m)^def newtab_html\(", p)) < 1:
    sys.exit("ABORTADO (no se escribio nada): no encuentro 'def newtab_html(' en pages.py")

t2 = t.rstrip("\n") + "\n" + WRAP_THEME % {"qss": FORJA_QSS}
p2 = p.rstrip("\n") + "\n" + WRAP_PAGES % {"css": FORJA_NEWTAB_CSS}

with tempfile.TemporaryDirectory() as d:
    for nombre, txt in (("theme.py", t2), ("pages.py", p2)):
        f = Path(d) / nombre
        f.write_text(txt, encoding="utf-8")
        try:
            py_compile.compile(str(f), doraise=True)
        except py_compile.PyCompileError as e:
            sys.exit(f"ABORTADO: {nombre} quedaria con error de sintaxis: {e}")

shutil.copy(T, Path.home() / "theme_antes_forja.py")
shutil.copy(P, Path.home() / "pages_antes_forja.py")
T.write_text(t2, encoding="utf-8")
P.write_text(p2, encoding="utf-8")
print("OK: tema forja instalado. Para verlo: python3 ~/Descargas/aplicar_tema_forja.py activar")
