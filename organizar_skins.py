#!/usr/bin/env python3
import py_compile, shutil, sys, tempfile
from pathlib import Path

T, P = Path("theme.py"), Path("pages.py")
if not (T.is_file() and P.is_file()):
    sys.exit("Corre esto dentro de ~/Escritorio/eagle-fox")

t_txt = T.read_text(encoding="utf-8")
p_txt = P.read_text(encoding="utf-8")

shutil.copy(T, Path.home() / "theme_backup_antes_organizar.py")
shutil.copy(P, Path.home() / "pages_backup_antes_organizar.py")

t_split = t_txt.split("# ===== TEMA FORJA", 1)
p_split = p_txt.split("# ===== TEMA FORJA", 1)

if len(t_split) < 2 or len(p_split) < 2:
    sys.exit("No se encontraron los bloques '# ===== TEMA FORJA'.")

t_base = t_split[0].rstrip() + "\n"
t_patches = "# ===== TEMA FORJA" + t_split[1]

p_base = p_split[0].rstrip() + "\n"
p_patches = "# ===== TEMA FORJA" + p_split[1]

skins_code = f'''"""Gestor centralizado de skins fijos para Eagle Fox."""
from pathlib import Path

TEMAS_DISPONIBLES = [
    "original",
    "forja",
    "matrix",
    "cyber",
    "robocop",
    "transformers",
    "megatron",
]

def obtener_tema_actual() -> str:
    try:
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        if f.is_file():
            return f.read_text(encoding="utf-8").strip().lower()
    except Exception:
        pass
    return "original"

def stylesheet(asset_dir):
    return ""

{t_patches}

_aplicar_qss_skins = stylesheet

def aplicar_qss(css_base: str, asset_dir) -> str:
    return css_base + _aplicar_qss_skins(asset_dir)

def newtab_html(html_base: str) -> str:
    return html_base

{p_patches}

_aplicar_html_skins = newtab_html

def aplicar_newtab(html_base: str) -> str:
    return _aplicar_html_skins(html_base)
'''

t_clean = t_base + '''
# ===== GESTOR DE SKINS (centralizado en skins.py) =====
_base_stylesheet = stylesheet

def stylesheet(asset_dir: Path) -> str:
    css = _base_stylesheet(asset_dir)
    try:
        import skins
        return skins.aplicar_qss(css, asset_dir)
    except Exception:
        return css
'''

p_clean = p_base + '''
# ===== GESTOR DE SKINS (centralizado en skins.py) =====
_base_newtab_html = newtab_html

def newtab_html(*args, **kwargs) -> str:
    html = _base_newtab_html(*args, **kwargs)
    try:
        import skins
        return skins.aplicar_newtab(html)
    except Exception:
        return html
'''

tema_cli = '''#!/usr/bin/env python3
import sys
from pathlib import Path
import skins

FLAG = Path.home() / ".config" / "eaglefox" / "tema.txt"

if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "lista"):
    print(f"Tema fijo actual: {skins.obtener_tema_actual()}")
    print("Disponibles:", ", ".join(skins.TEMAS_DISPONIBLES))
    print("Uso: python3 tema.py <nombre_del_tema>")
    sys.exit(0)

nuevo = sys.argv[1].strip().lower()
if nuevo not in skins.TEMAS_DISPONIBLES:
    print(f"Tema '{nuevo}' no existe. Disponibles:", ", ".join(skins.TEMAS_DISPONIBLES))
    sys.exit(1)

FLAG.parent.mkdir(parents=True, exist_ok=True)
FLAG.write_text(nuevo, encoding="utf-8")
print(f"OK: Tema fijado en '{nuevo}'. Reinicia Eagle Fox para aplicarlo.")
'''

with tempfile.TemporaryDirectory() as d:
    for nombre, contenido in (("skins.py", skins_code), ("theme.py", t_clean), ("pages.py", p_clean), ("tema.py", tema_cli)):
        tmp = Path(d) / nombre
        tmp.write_text(contenido, encoding="utf-8")
        try:
            py_compile.compile(str(tmp), doraise=True)
        except py_compile.PyCompileError as e:
            sys.exit(f"ABORTADO: Error de sintaxis en {nombre}: {e}")

Path("skins.py").write_text(skins_code, encoding="utf-8")
T.write_text(t_clean, encoding="utf-8")
P.write_text(p_clean, encoding="utf-8")
Path("tema.py").write_text(tema_cli, encoding="utf-8")
print("¡LISTO! Todo organizado y tu tema actual sigue fijo.")
