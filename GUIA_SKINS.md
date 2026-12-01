# Guía Técnica para Crear Skins en Eagle Fox

Esta guía documenta el método seguro para agregar nuevos temas visuales a **Eagle Fox** (`skins.py`) sin provocar pantallas negras, conflictos entre temas ni recorte de logotipos.

---

## 1. Reglas de Oro (Evitar Errores Comunes)

1. **Peso máximo de imagen (~120 KB):** Qt WebEngine (`QWebEngineView`) falla o muestra pantalla negra si se inyectan imágenes de varios megabytes en Base64. Toda imagen debe redimensionarse a un máximo de `1600px` de ancho y convertirse a **JPG (calidad 80–82%)** antes de codificarla.
2. **Aislamiento estricto (`==`):** Nunca uses condiciones parciales como `if "batman" in tema:` porque un tema pisará a sus variantes (`_v2`, `_v3`). Usa siempre coincidencia exacta (`t == "nombre_tema"`).
3. **Limpieza de HUDs anteriores:** Todo skin nuevo debe incluir `display: none !important;` para los IDs de HUD de otros temas (`#robocop-hud`, `#decep-g1-hud`, etc.) para evitar elementos residuales al cambiar de tema sin reiniciar.
4. **Encuadre según composición:**
   * Usa `background-size: cover` para ilustraciones panorámicas o retratos.
   * Usa `background-size: contain` con fondo oscuro sólido (`#030508`) si la imagen contiene textos grandes o logotipos en los bordes que no deben recortarse al maximizar la ventana.

---

## 2. Arquitectura en `skins.py`

Cada skin se compone de dos capas independientes que envuelven (*hook*) las funciones existentes sin borrar los temas previos:

* **`aplicar_qss(css_base, asset_dir)`:** Controla la interfaz nativa de PyQt6 (`QTabBar`, `QWidget#toolbar`, `QFrame#omnibox`, botones y menús contextuales).
* **`aplicar_newtab(html_base)`:** Inyecta un bloque `<style>` y un `<div id="tema-hud">` justo antes de `</body>` en la página de Nueva Pestaña, dejando transparente el contenedor de accesos (`.tiles`) y estilizando cada ícono individual (`.tile .icon`) con bordes redondeados y brillo neón.
* **`TEMAS_DISPONIBLES`:** Lista al inicio de `skins.py` que `browser.py` lee en minúsculas para poblar el menú de selección.

---

## 3. Plantilla Rápida para Agregar un Nuevo Skin

Guarda tu imagen en `/home/wolf/Escritorio/eagle-fox/` (por ejemplo `nuevo.png`) y ejecuta en terminal:

```bash
python3 -c '
import base64, shutil, subprocess
from pathlib import Path

raiz = Path("/home/wolf/Escritorio/eagle-fox")
skins_file = raiz / "skins.py"
shutil.copy(skins_file, raiz / "skins.py.bak")

# --- CONFIGURACIÓN DEL NUEVO SKIN ---
TEMA_ID     = "mi_nuevo_skin"
IMAGEN_FILE = "nuevo.png"
HUD_ID      = "mi-nuevo-hud"
BG_DARK     = "#080a10"
BG_PANEL    = "#161d2e"
BORDE_CLARO = "#bae6fd"
ACENTO      = "#38bdf8"
ACENTO_OSC  = "#0284c7"
GLOW        = "rgba(56,189,248,0.48)"
ENCAJE      = "cover"  # Cambiar a "contain" si tiene logos en los bordes
# ------------------------------------

src = raiz / IMAGEN_FILE
tmp = Path("/tmp/skin_opt.jpg")
try:
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > 1600:
            im = im.resize((1600, int(im.height * (1600 / im.width))))
        im.save(tmp, "JPEG", quality=82)
except Exception:
    subprocess.run(["ffmpeg", "-y", "-i", str(src), "-vf", "scale=\x27min(1600,iw)\x27:-1", "-q:v", "4", str(tmp)], check=True)

b64 = base64.b64encode(tmp.read_bytes()).decode("ascii")
tmp.unlink(missing_ok=True)

qss = f"""
QMainWindow, QDialog, QWidget#root {{ background: {BG_DARK}; color: #f8fafc; }}
QWidget#tabstrip {{ background: {BG_PANEL}; border-bottom: 2px solid {ACENTO}; }}
QTabBar::tab {{ background: {BG_PANEL}; color: #cbd5e1; padding: 6px 14px; border-top: 2px solid {BORDE_CLARO}; }}
QTabBar::tab:selected {{ background: {ACENTO_OSC}; color: #ffffff; font-weight: 700; border-top: 2px solid #ffffff; }}
QWidget#toolbar {{ background: {BG_PANEL}; border-bottom: 2px solid {ACENTO}; }}
QFrame#omnibox {{ background: {BG_DARK}; border: 1px solid {ACENTO}; border-radius: 14px; }}
"""

html = f"""<style id="{HUD_ID}-style">
body {{
  background-color: {BG_DARK} !important;
  background-image: radial-gradient(circle at 50% 45%, rgba(6,8,14,0.28) 0%, rgba(3,4,8,0.84) 88%), url("data:image/jpeg;base64,{b64}") !important;
  background-size: {ENCAJE} !important; background-position: center center !important; background-repeat: no-repeat !important; background-attachment: fixed !important;
}}
body > *:not(#{HUD_ID}) {{ position: relative; z-index: 3; }}
#{HUD_ID} {{
  position: fixed; inset: 8px; border-radius: 10px; pointer-events: none; z-index: 1;
  border-top: 2px solid {BORDE_CLARO}; border-bottom: 2px solid {ACENTO};
  box-shadow: inset 0 0 60px rgba(0,0,0,0.9), 0 0 18px {GLOW};
}}
.tiles, .grid, #tiles, .shortcuts, .container {{ background: transparent !important; border: none !important; box-shadow: none !important; }}
input {{ background: rgba(10,14,24,0.92) !important; border-top: 2px solid {BORDE_CLARO} !important; border-bottom: 2px solid {ACENTO} !important; border-radius: 18px !important; color: #fff !important; }}
.tile, .tiles a {{ background: transparent !important; border: none !important; box-shadow: none !important; }}
.tile .icon, .tiles a .icon, .tile span:first-child {{ border-radius: 12px !important; background: linear-gradient(145deg, {BG_PANEL}, {BG_DARK}) !important; border: 2px solid {BORDE_CLARO} !important; box-shadow: 0 0 0 2px {ACENTO_OSC}, 0 0 14px {GLOW} !important; }}
.tile span, .tiles a span {{ color: #fff !important; text-shadow: 0 1px 4px #000 !important; font-weight: 700 !important; }}
h1 {{ color: #f8fafc !important; text-shadow: 0 2px 5px #000, 0 0 16px {ACENTO} !important; }}
.greeting, .clock, #clock, #greeting, h1 + p, h1 + div, .subtitle, .stats {{ color: {BORDE_CLARO} !important; text-shadow: 0 2px 4px #000 !important; font-weight: 700 !important; }}
</style><div id="{HUD_ID}"></div>"""

txt = skins_file.read_text(encoding="utf-8")
lineas = txt.splitlines()
for i, l in enumerate(lineas):
    if l.startswith("TEMAS_DISPONIBLES") and f"\x22{TEMA_ID}\x22" not in l:
        lineas[i] = l.rstrip("]") + f", \x22{TEMA_ID}\x22]"
        break

bloque = f"""
_prev_qss_{TEMA_ID} = aplicar_qss
def aplicar_qss(css_base: str, asset_dir) -> str:
    res = _prev_qss_{TEMA_ID}(css_base, asset_dir)
    return res + r\x22\x22\x22{qss}\x22\x22\x22 if obtener_tema_actual() == "{TEMA_ID}" else res

_prev_nt_{TEMA_ID} = aplicar_newtab
def aplicar_newtab(html_base: str) -> str:
    res = _prev_nt_{TEMA_ID}(html_base)
    return res.replace("</body>", r\x22\x22\x22{html}\x22\x22\x22 + "</body>", 1) if obtener_tema_actual() == "{TEMA_ID}" and "</body>" in res else res
"""
skins_file.write_text("\n".join(lineas) + bloque, encoding="utf-8")
print(f"Skin {TEMA_ID} instalado correctamente.")
' && python3 -m py_compile ~/Escritorio/eagle-fox/skins.py
```

---

## 4. Flujo de Validación y Commit

1. **Validar sintaxis:** `python3 -m py_compile skins.py`
2. **Reiniciar navegador:** `pkill -f browser.py; sleep 1 && python3 browser.py &`
3. **Guardar en Git:**
   ```bash
   rm -f skins.py.bak*
   git add skins.py GUIA_SKINS.md *.png
   git commit -m "Agrega nuevo skin en Eagle Fox"
   ```
