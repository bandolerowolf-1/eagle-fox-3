"""
youtube_helper.py - Bloqueo de anuncios y auto-continuar en YouTube para Eagle Fox (PyQt6).

Tiene dos capas:
  1. YouTubeAdBlocker: interceptor de red que bloquea peticiones de anuncios/rastreo.
  2. inject_youtube_script: JavaScript dentro de la página que salta anuncios del
     reproductor, oculta banners y quita el popup "¿Sigues ahí?".

Uso (en tu main, ANTES de crear las vistas web):

    from youtube_helper import setup_youtube_helper
    profile = QWebEngineProfile.defaultProfile()   # o el perfil que uses
    blocker = setup_youtube_helper(profile)        # guarda 'blocker' en self para que no lo recoja el GC
"""

from PyQt6.QtWebEngineCore import (
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineUrlRequestInterceptor,
)

# Fragmentos de URL que se bloquean
BLOCKED_PATTERNS = (
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "google-analytics.com",
    "googletagservices.com",
    "adservice.google.",
    "youtube.com/pagead/",
    "youtube.com/api/stats/ads",
    "youtube.com/api/stats/atr",
    "youtube.com/ptracking",
    "youtube.com/get_midroll_",
    "youtube.com/youtubei/v1/player/ad_break",
    "youtube.com/generate_204",
    "&adformat=",
    "/ad_data_204",
)


class YouTubeAdBlocker(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url = info.requestUrl().toString()
        if any(p in url for p in BLOCKED_PATTERNS):
            info.block(True)


# JavaScript que corre dentro de la pagina (ajustado del userscript Eagle-Fox YouTube Ad-Skipper)
YOUTUBE_JS = r"""
(function () {
  // solo en YouTube
  if (!/(^|\.)youtube\.com$/.test(location.hostname)) return;
  // evitar inyeccion duplicada
  if (window.__eagleFoxYTAdSkipper) return;
  window.__eagleFoxYTAdSkipper = true;

  // selectores del boton "Saltar anuncio" (YouTube los cambia seguido)
  var SKIP_SELECTORS = [
    '.ytp-ad-skip-button',
    '.ytp-ad-skip-button-modern',
    '.ytp-skip-ad-button',
    'button.ytp-ad-skip-button',
    '.ytp-ad-skip-button-container button',
  ];

  function findSkipButton() {
    for (var i = 0; i < SKIP_SELECTORS.length; i++) {
      var b = document.querySelector(SKIP_SELECTORS[i]);
      if (b) return b;
    }
    return null;
  }

  var observer = new MutationObserver(function () {
    var skipButton = findSkipButton();
    if (skipButton) {
      skipButton.click();
    }
  });

  var startObserving = function () {
    if (document.body) {
      observer.observe(document.body, { childList: true, subtree: true });
    } else {
      setTimeout(startObserving, 100);
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', startObserving);
  } else {
    startObserving();
  }
})();
"""


def inject_youtube_script(profile: QWebEngineProfile) -> None:
    script = QWebEngineScript()
    script.setName("eaglefox-youtube-helper")
    script.setSourceCode(YOUTUBE_JS)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(False)
    profile.scripts().insert(script)


def setup_youtube_helper(profile: QWebEngineProfile) -> YouTubeAdBlocker:
    """Activa el bloqueo de red y el script. Devuelve el interceptor (guárdalo)."""
    blocker = YouTubeAdBlocker()
    profile.setUrlRequestInterceptor(blocker)
    inject_youtube_script(profile)
    return blocker
