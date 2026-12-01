#!/usr/bin/env python3
"""Prueba AISLADA del motor de extensiones de Qt (sin EAGLE FOX).

Uso:  python test_extensiones_qt.py RUTA_AL_ZIP_O_CARPETA
Si el programa se cierra justo despues de "llamando setExtensionEnabled...",
el fallo esta dentro de Qt WebEngine y no en el codigo de EAGLE FOX.
"""
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWebEngineCore import QWebEngineProfile
from PyQt6.QtWidgets import QApplication

if len(sys.argv) < 2:
    sys.exit(__doc__)

app = QApplication(sys.argv)
profile = QWebEngineProfile("ext-test")
mgr = profile.extensionManager()
print("Qt WebEngine con soporte de extensiones:", mgr is not None, flush=True)


def show(tag, info):
    print(f"{tag} | nombre: {info.name()} | cargada: {info.isLoaded()} | activa: {info.isEnabled()}"
          f" | error: {info.error()!r}", flush=True)


def key(info):
    return info.id() if hasattr(info, "id") else info.path()


def try_enable(k):
    for info in mgr.extensions():
        if key(info) == k:
            print("llamando setExtensionEnabled...", flush=True)
            mgr.setExtensionEnabled(info, True)
            print("setExtensionEnabled volvio sin cerrarse", flush=True)
            show("estado final", info)
            QTimer.singleShot(2000, app.quit)
            return
    print("no encontre la extension en la lista", flush=True)
    app.quit()


def on_install(info):
    show("installFinished", info)
    if info.error():
        app.quit()
        return
    k = key(info)
    QTimer.singleShot(1500, lambda: try_enable(k))


mgr.installFinished.connect(on_install)
mgr.loadFinished.connect(lambda info: show("loadFinished", info))
print("instalando", sys.argv[1], flush=True)
mgr.installExtension(sys.argv[1])
QTimer.singleShot(30000, app.quit)
sys.exit(app.exec())
