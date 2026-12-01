"""
dark_theme_helper.py - Tema oscuro / inversion de colores para Eagle Fox (PyQt6).

Inyecta una hoja de estilos global que aplica una inversion inteligente de colores
en paginas web, dejando imagenes, videos e iframes con sus colores originales
para que no se vean en negativo.

Uso:

    from dark_theme_helper import inject_dark_theme
    profile = QWebEngineProfile.defaultProfile()
    inject_dark_theme(profile)
"""

from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEngineScript

DARK_THEME_CSS = """
:root {
  --eagle-bg: #0a0a0a;
  --eagle-text: #e0e0e0;
}
html {
  background-color: #0a0a0a !important;
  filter: invert(95%) hue-rotate(180deg) brightness(100%) contrast(95%) !important;
}
body {
  background-color: #0a0a0a !important;
  color: #e0e0e0 !important;
}
/* Multimedia: deshacer la inversion para que no se vean en negativo */
img, video, canvas, svg, iframe {
  filter: invert(95%) hue-rotate(180deg) !important;
}
/* Enlaces legibles */
a {
  color: #64b5f6 !important;
}
/* Formularios oscuros */
input, textarea, select, button {
  background-color: #121212 !important;
  color: #ffffff !important;
  border: 1px solid #333333 !important;
}
"""

DARK_THEME_JS = """
(function () {
  if (window.__eagleFoxDarkTheme) return;
  window.__eagleFoxDarkTheme = true;
  var css = __EAGLEFOX_CSS__;
  var style = document.createElement('style');
  style.type = 'text/css';
  style.textContent = css;
  var head = document.head || document.documentElement;
  if (head) {
    head.insertBefore(style, head.firstChild);
  } else {
    document.documentElement.appendChild(style);
  }
})();
"""


def inject_dark_theme(profile: QWebEngineProfile) -> None:
    js = DARK_THEME_JS.replace("__EAGLEFOX_CSS__", repr(DARK_THEME_CSS))
    script = QWebEngineScript()
    script.setName("eaglefox-dark-theme")
    script.setSourceCode(js)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(True)
    profile.scripts().insert(script)
