"""Aislar el segfault de setExtensionEnabled.

Uso (cada variante en una ejecucion aparte):
  python -X faulthandler prueba_ext2.py                      # base: igual que la prueba que funciono
  python -X faulthandler prueba_ext2.py --interceptor        # + interceptor de peticiones en Python
  python -X faulthandler prueba_ext2.py --storage            # + rutas de almacenamiento/cache propias
  python -X faulthandler prueba_ext2.py --dialog             # activar desde un checkbox dentro de un dialogo modal
  python -X faulthandler prueba_ext2.py --interceptor --storage --dialog   # todo junto

Al final imprime "TERMINO SIN CRASH" si no se cayo.
"""
import argparse
import os
import sys
import tempfile
import faulthandler

faulthandler.enable()

from PyQt6.QtCore import QTimer, QUrl, Qt
from PyQt6.QtWidgets import QApplication, QDialog, QListWidget, QListWidgetItem, QVBoxLayout, QLabel
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor
from PyQt6.QtWebEngineWidgets import QWebEngineView

ap = argparse.ArgumentParser()
ap.add_argument("--interceptor", action="store_true")
ap.add_argument("--storage", action="store_true", help="las tres cosas de abajo juntas")
ap.add_argument("--storage-path", action="store_true", help="solo setPersistentStoragePath")
ap.add_argument("--cache-path", action="store_true", help="solo setCachePath")
ap.add_argument("--cookies", action="store_true", help="solo ForcePersistentCookies")
ap.add_argument("--storage-default", action="store_true")
ap.add_argument("--mkdir", action="store_true", help="crear antes las carpetas de storage/cache")
ap.add_argument("--dialog", action="store_true")
ap.add_argument("--delay-ms", type=int, default=1500)
ap.add_argument("--ext", default=os.path.expanduser("~/ext-prueba"))
args = ap.parse_args()

NAME = "Prueba Eagle Fox"

app = QApplication(sys.argv)
tmp = tempfile.mkdtemp(prefix="eftest-")
profile = QWebEngineProfile("eftest-%d" % os.getpid())
if args.mkdir:
    os.makedirs(os.path.join(tmp, "storage"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "cache"), exist_ok=True)
if args.storage or args.storage_path:
    profile.setPersistentStoragePath(os.path.join(tmp, "storage"))
if args.storage_default:
    _d = profile.persistentStoragePath()
    print("ruta por defecto de Qt:", _d)
    profile.setPersistentStoragePath(_d)
if args.storage or args.cache_path:
    profile.setCachePath(os.path.join(tmp, "cache"))
if args.storage or args.cookies:
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)


class Nada(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        pass


interceptor = Nada()
if args.interceptor:
    profile.setUrlRequestInterceptor(interceptor)

mgr = profile.extensionManager()
view = QWebEngineView()
view.setPage(QWebEnginePage(profile, view))
view.resize(900, 600)
view.show()
print("config:", vars(args))
print("tmp:", tmp)

state = {"started": False}


def fresh():
    for e in mgr.extensions():
        if e.name() == NAME:
            return e
    return None


def activar():
    e = fresh()
    if e is None:
        print("no encontre la extension")
        return
    print("-> llamando setExtensionEnabled ...", flush=True)
    mgr.setExtensionEnabled(e, True)
    print("-> setExtensionEnabled volvio sin caerse", flush=True)
    QTimer.singleShot(1500, lambda: view.load(QUrl("https://example.com")))


def al_cargar(i):
    print("evento:", i.name(), "| loaded:", i.isLoaded(), "| enabled:", i.isEnabled(), "| error:", repr(i.error()), flush=True)
    if state["started"] or i.name() != NAME or not i.isLoaded():
        return
    state["started"] = True
    if not args.dialog:
        QTimer.singleShot(args.delay_ms, activar)
        return

    def mostrar():
        dlg = QDialog()
        dlg.setWindowTitle("Marca la casilla para activar")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Marca la casilla (simula Configuracion > Complementos)"))
        lst = QListWidget()
        it = QListWidgetItem(NAME)
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Unchecked)
        lst.addItem(it)
        lay.addWidget(lst)
        lst.itemChanged.connect(lambda _it: activar())
        dlg.resize(360, 160)
        dlg.exec()

    QTimer.singleShot(args.delay_ms, mostrar)


mgr.installFinished.connect(al_cargar)
mgr.loadFinished.connect(al_cargar)
mgr.installExtension(args.ext)


def final():
    for e in mgr.extensions():
        print("estado final |", e.name(), "| enabled:", e.isEnabled(), "| error:", repr(e.error()))
    print("TERMINO SIN CRASH")
    app.quit()


if not args.dialog:
    QTimer.singleShot(8000, final)
sys.exit(app.exec())
