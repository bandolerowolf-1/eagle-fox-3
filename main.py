#!/usr/bin/env python3
"""EAGLE FOX 2 - navegador en Python (PyQt6 + Chromium) protegido por Eagle Claw Antivirus."""
from __future__ import annotations

import os
import sys

# Juegos de la consola Games: en el programa empaquetado no existe 'python -m',
# asi que batocera_ui.py lanza --retro-run y aqui se ejecuta retro_lite.run.
if "--retro-run" in sys.argv:
    sys.argv.remove("--retro-run")
    import runpy
    runpy.run_module("retro_lite.run", run_name="__main__")
    sys.exit(0)

# Consola Games (retro_lite): en el programa empaquetado el boton Games se
# re-invoca con --retro para abrirla como proceso aparte (ventana flotante).
if "--retro" in sys.argv:
    sys.argv.remove("--retro")
    from retro_lite.batocera_ui import main as _retro_main
    _retro_main()
    sys.exit(0)

# Flags seguras para Chromium/QtWebEngine. En equipos con GPU integrada o poca RAM
# el motor grafico puede fallar con std::bad_alloc y cerrar el navegador al instalar
# extensiones MV3. Se deshabilitan por defecto; se pueden quitar si se quiere aceleracion.
_CHROMIUM_SAFE_FLAGS = (
    "--disable-gpu",
    "--disable-gpu-compositing",
    "--disable-software-rasterizer",
    "--disable-gpu-sandbox",
    "--enable-features=WebContentsForceDark:inversion_method/cielab_based/image_behavior/selective",
)
if hasattr(os, "geteuid") and os.geteuid() == 0:
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "--no-sandbox" not in flags:
        flags = (flags + " --no-sandbox").strip()
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = flags
else:
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "")
_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
if os.environ.get("EAGLEFOX_GPU", "1") != "1":
    for f in _CHROMIUM_SAFE_FLAGS:
        if f not in _flags:
            _flags.append(f)
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(_flags)


def _app_icon():
    """Icono del aguila para la ventana y la barra de tareas."""
    from PyQt6.QtGui import QIcon
    from util import app_dir

    names = ("eagle-fox.ico", "eagle-fox-256.png", "eagle-fox.png") if sys.platform == "win32" \
        else ("eagle-fox-256.png", "eagle-fox.png", "eagle-fox.ico")
    for name in names:
        p = app_dir() / name
        if p.exists():
            return QIcon(str(p))
    return QIcon()


def _setup_crash_log() -> None:
    """Escribe los errores (y los cierres bruscos de Qt/Chromium) en eagle-fox.log."""
    import datetime
    import faulthandler
    import traceback

    from util import data_dir

    log = data_dir() / "eagle-fox.log"
    global _LOG_FILE
    _LOG_FILE = open(log, "a", encoding="utf-8", buffering=1)
    _LOG_FILE.write(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} inicio ===\n")
    faulthandler.enable(_LOG_FILE)  # vuelca la traza si el programa se cierra por un fallo nativo

    busy = {"on": False}

    def hook(exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        _LOG_FILE.write(text)
        sys.__stderr__.write(text)
        if busy["on"]:
            return
        busy["on"] = True
        try:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(None, "EAGLE FOX 2 - Error", f"{exc_type.__name__}: {exc}\n\nDetalles en:\n{log}")
        finally:
            busy["on"] = False

    sys.excepthook = hook  # sin esto, PyQt6 cierra el programa en silencio ante cualquier error en un slot


_LOG_FILE = None


def main() -> int:
    try:
        return _main()
    except Exception as exc:  # muestra el error real si el programa se cierra al iniciar
        from PyQt6.QtWidgets import QApplication, QMessageBox
        QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, "EAGLE FOX 2 - Error al iniciar",
                             f"El navegador se cerró inesperadamente:\n\n{type(exc).__name__}: {exc}")
        return 1


def _main() -> int:
    from PyQt6.QtCore import Qt, QCoreApplication
    from PyQt6.QtWidgets import QApplication, QMessageBox

    QCoreApplication.setOrganizationName("EagleFox2")
    QCoreApplication.setApplicationName("EAGLE FOX 2")
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

    app = QApplication(sys.argv)
    app.setApplicationDisplayName("EAGLE FOX 2")
    app.setDesktopFileName("eagle-fox")

    import theme
    from browser import AppContext, BrowserWindow, configure_global_user_agent
    from util import data_dir

    # Configurar User-Agent moderno de Chrome a nivel global ANTES de crear
    # cualquier perfil o vista web, para que Google lo reconozca desde la
    # primera peticion y no bloquee funciones avanzadas (SGE / IA, etc.).
    configure_global_user_agent()

    _setup_crash_log()
    icon = _app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    app.setStyleSheet(theme.stylesheet(data_dir() / "assets"))
    ctx = AppContext()

    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    win = BrowserWindow(ctx)
    startup = ctx.store.get("startup")
    if args:
        for i, url in enumerate(args):
            win.new_tab(url, background=i > 0)
    elif startup == "restore" and ctx.store.get("session_urls"):
        for i, url in enumerate(ctx.store.get("session_urls")):
            win.new_tab(url, background=i > 0)
    elif startup == "home":
        win.new_tab("home")
    else:
        win.new_tab("newtab")
    win.show()

    if ctx.startup_connection_error:
        QMessageBox.warning(win, "Conexión", ctx.startup_connection_error + "\n\nSe usará conexión directa.")
    if not ctx.hub.supported:
        win.statusBar().showMessage(
            "Extensiones de Chromium desactivadas: requieren PyQt6 6.10 o superior (los addons propios sí funcionan).", 10000
        )
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
