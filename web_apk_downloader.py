#!/usr/bin/env python3
"""EAGLE FOX - Descarga de APK desde una página web con un Chromium AISLADO.

- Usa su propio perfil QtWebEngine sin persistencia y un interceptor local separado: no toca
  el perfil, el User-Agent ni las descargas del navegador principal, ni el puente IPTV.
- No abre puertos ni escucha en 127.0.0.1, y no engancha javaScriptConsoleMessage.
- Solo captura SUS descargas, solo acepta .apk (rechaza .xapk/.apks/.apkm), comprueba que
  el archivo sea un ZIP/APK y la firma con apksigner antes de darlo por bueno.
- Si la página pide captcha o un clic manual, el usuario lo hace en la ventana: la descarga
  se captura igual.

Prueba suelta (abre una ventana):
    eaglefox-codecs web_apk_downloader.py https://... org.ejemplo.app
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import shutil
import subprocess
import sys
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineUrlRequestInterceptor,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView

from util import Blocklist, app_dir, data_dir

CARPETA_DESCARGAS = Path.home() / "Descargas" / "EagleFox_APKs"
RE_PAQUETE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
ESPERA_DESCARGA_MS = 180_000  # 3 min para que aparezca una descarga (por si hay captcha)
# Las cookies del captcha duran solo esta sesión y no se escriben en disco.
PERSISTIR_COOKIES = False

# Solo enlaces cuyo RUTA termine en .apk (no "contiene .apk"); se pulsa como máximo uno.
_JS_ENLACE_APK = """
(function () {
  var a = Array.from(document.querySelectorAll('a[href]')).find(function (x) {
    try { return new URL(x.href).pathname.toLowerCase().endsWith('.apk'); }
    catch (e) { return false; }
  });
  if (!a) return null;
  var h = a.href;
  a.click();
  return h;
})();
"""


def nombre_seguro(nombre, defecto: str = "descarga.apk") -> str:
    n = re.sub(r"[^A-Za-z0-9._+-]", "_", Path(str(nombre)).name).lstrip(".")
    return n or defecto


def sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def verificar_apk(ruta: Path):
    """(ok, texto). True firma válida, False inválida, None no se pudo comprobar."""
    h = sha256_archivo(ruta)
    exe = shutil.which("apksigner")
    if not exe:
        return None, f"sha256 {h[:16]}... | firma SIN verificar (instala apksigner: sudo apt install apksigner)"
    try:
        p = subprocess.run([exe, "verify", "--print-certs", str(ruta)],
                           capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"sha256 {h[:16]}... | firma SIN verificar (apksigner falló: {e})"
    if p.returncode != 0:
        return False, f"sha256 {h[:16]}... | FIRMA INVÁLIDA"
    m = re.search(r"certificate SHA-256 digest:\s*([0-9a-fA-F]{64})", p.stdout or "")
    cert = m.group(1) if m else "?"
    return True, f"sha256 {h[:16]}... | firma válida | huella del certificado SHA-256: {cert}"


def _cargar_dominios_bloqueados() -> Blocklist:
    blocklist = Blocklist()
    app = app_dir()
    data = data_dir()
    candidates = (
        app / "dominios_bloqueados.txt",
        app / "blocklist_hosts.txt",
        data / "dominios_bloqueados.txt",
        Path("/usr/share/doc/eagle-fox/examples/dominios_bloqueados.txt"),
        app / "popup_estricto.txt",
        data / "popup_estricto.txt",
    )
    for path in candidates:
        if path.is_file():
            blocklist.load_file(path)
            if path.name == "popup_estricto.txt":
                blocklist.domains.update(
                    domain.removeprefix("www.") for domain in tuple(blocklist.domains)
                )
    return blocklist


class WebApkRequestInterceptor(QWebEngineUrlRequestInterceptor):
    blocked_count_changed = pyqtSignal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.blocklist = _cargar_dominios_bloqueados()
        self.blocked_count = 0
        self._count_lock = Lock()

    def interceptRequest(self, info) -> None:
        host = info.requestUrl().host().lower().rstrip(".")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            blocked_domain = self.blocklist.match(host)
        else:
            return
        if blocked_domain:
            info.block(True)
            with self._count_lock:
                self.blocked_count += 1
                count = self.blocked_count
            self.blocked_count_changed.emit(count, host)


class _IsolatedWebPage(QWebEnginePage):
    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.newWindowRequested.connect(self._deny_new_window)
        if hasattr(self, "permissionRequested"):
            self.permissionRequested.connect(self._deny_permission)
        elif hasattr(self, "featurePermissionRequested"):
            self.featurePermissionRequested.connect(self._deny_legacy_permission)

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if url.scheme().lower() != "https":
            return False
        return super().acceptNavigationRequest(url, navigation_type, is_main_frame)

    def createWindow(self, window_type):
        return None

    def _deny_new_window(self, request) -> None:
        return None

    @staticmethod
    def _deny_permission(permission) -> None:
        permission.deny()

    def _deny_legacy_permission(self, origin, feature) -> None:
        self.setFeaturePermission(
            origin,
            feature,
            QWebEnginePage.PermissionPolicy.PermissionDeniedByUser,
        )

    def javaScriptAlert(self, security_origin, message) -> None:
        return None

    def javaScriptConfirm(self, security_origin, message) -> bool:
        return False

    def javaScriptPrompt(self, security_origin, message, default_value, result) -> bool:
        return False

    def chooseFiles(self, mode, old_files, accepted_mime_types):
        return []


class WebApkDownloader(QObject):
    log_signal = pyqtSignal(str)
    fin_signal = pyqtSignal(bool, str)   # se emite UNA sola vez por descarga

    def __init__(self, parent=None):
        super().__init__(parent)
        if PERSISTIR_COOKIES:
            self.profile = QWebEngineProfile("EagleFoxApkWeb", self)
            self.profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
            )
        else:
            self.profile = QWebEngineProfile(self)
        self.interceptor = WebApkRequestInterceptor(self)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.page = _IsolatedWebPage(self.profile, self)
        self.view = QWebEngineView()
        self.view.setPage(self.page)

        self.paquete = ""
        self.destino_dir = CARPETA_DESCARGAS
        self._ruta_final: Path | None = None
        self._activa = None
        self._terminado = False
        self._intento_clic = False
        self._current_domain = ""
        self._blocked_count = 0

        self._reloj = QTimer(self)
        self._reloj.setSingleShot(True)
        self._reloj.timeout.connect(self._sin_descarga)

        self.page.loadFinished.connect(self._on_load_finished)
        self.page.urlChanged.connect(self._url_changed)
        self.interceptor.blocked_count_changed.connect(self._request_blocked)
        self.profile.downloadRequested.connect(self._on_download_requested)
        self._update_window_title()

    # ----------------------------------------------------------------- API
    def descargar_desde_web(self, url_pagina: str, paquete: str) -> None:
        paquete = (paquete or "").strip()
        if paquete and not RE_PAQUETE.fullmatch(paquete):
            self._fin(False, "ID de paquete inválido (ej. org.ejemplo.app).")
            return
        partes = urlsplit((url_pagina or "").strip())
        if partes.scheme != "https" or not partes.hostname:
            self._fin(False, "Solo se admiten páginas https.")
            return

        self.paquete = paquete
        self.destino_dir = (
            CARPETA_DESCARGAS / nombre_seguro(paquete, "app")
            if paquete
            else CARPETA_DESCARGAS / "AFTV-Web"
        )
        self.destino_dir.mkdir(parents=True, exist_ok=True)
        self._terminado = False
        self._activa = None
        self._ruta_final = None
        self._intento_clic = False
        self._current_domain = partes.hostname
        self._update_window_title()
        self._reloj.start(ESPERA_DESCARGA_MS)
        self.log_signal.emit(f"▶ Abriendo en Chromium aislado: {partes.hostname}")
        self.page.load(QUrl(url_pagina.strip()))
        QTimer.singleShot(0, self._update_window_title)

    def cancelar(self) -> None:
        if self._activa is not None:
            try:
                self._activa.cancel()
            except RuntimeError:
                pass
        self._fin(False, "Descarga cancelada.")

    def cerrar(self) -> None:
        """Llamar al salir: borra la página antes que el perfil (evita el aviso de Qt)."""
        self._reloj.stop()
        self.page.deleteLater()
        self.profile.deleteLater()

    def _url_changed(self, url: QUrl) -> None:
        self._current_domain = url.host() or "(sin dominio)"
        self._update_window_title()

    def _request_blocked(self, count: int, _host: str) -> None:
        self._blocked_count = max(self._blocked_count, count)
        self._update_window_title()

    def _update_window_title(self) -> None:
        domain = self._current_domain or "(sin dominio)"
        self.view.setWindowTitle(
            f"Eagle Fox — descarga web de APK (aislada) — {domain} — "
            f"peticiones bloqueadas: {self._blocked_count}"
        )

    # -------------------------------------------------------------- internos
    def _fin(self, ok: bool, texto: str) -> None:
        if self._terminado:
            return
        self._terminado = True
        self._reloj.stop()
        self.fin_signal.emit(ok, texto)

    def _sin_descarga(self) -> None:
        if self._activa is None:
            self._fin(False, "No empezó ninguna descarga. Si la página pide captcha o un botón, "
                             "hazlo en la ventana y vuelve a intentar.")

    def _on_load_finished(self, ok: bool) -> None:
        if self._terminado or self._activa is not None:
            return                      # una descarga ya empezó: el 'fallo' de carga es normal
        if not ok:
            self.log_signal.emit("⚠ La página no cargó del todo (puede ser un desafío anti-bots). "
                                 "Resuélvelo en la ventana si aparece.")
            return
        if self._intento_clic:
            return
        self._intento_clic = True
        self.log_signal.emit("🔎 Buscando un enlace directo a .apk en la página...")
        self.page.runJavaScript(_JS_ENLACE_APK, self._resultado_js)

    def _resultado_js(self, href) -> None:
        if href:
            self.log_signal.emit(f"⬇ Enlace .apk pulsado: {str(href)[:120]}")
        else:
            self.log_signal.emit("ℹ No hay enlace .apk directo. Pulsa tú el botón de descarga en la "
                                 "ventana; yo capturo la descarga y la verifico.")

    def _on_download_requested(self, item: QWebEngineDownloadRequest) -> None:
        if self._terminado:
            item.cancel()
            return
        nombre = nombre_seguro(item.downloadFileName())
        if not nombre.lower().endswith(".apk"):
            item.cancel()
            self.log_signal.emit(f"⛔ Descarga rechazada (solo se admite .apk, no {nombre}). "
                                 "Los .xapk/.apks/.apkm son paquetes divididos y no se instalan directo.")
            return
        self._ruta_final = self.destino_dir / nombre
        self._ruta_final.unlink(missing_ok=True)
        self._activa = item
        item.setDownloadDirectory(str(self.destino_dir))
        item.setDownloadFileName(nombre)
        item.isFinishedChanged.connect(lambda it=item: self._al_terminar(it))
        item.accept()
        self.log_signal.emit(f"📦 Descargando {nombre}...")

    def _al_terminar(self, item: QWebEngineDownloadRequest) -> None:
        if not item.isFinished() or item is not self._activa:
            return
        ruta = self._ruta_final
        estado = item.state()
        if estado != QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
            if ruta:
                ruta.unlink(missing_ok=True)
            self._fin(False, "La descarga se interrumpió o fue cancelada.")
            return
        if ruta is None or not ruta.exists() or ruta.stat().st_size == 0:
            self._fin(False, "La descarga terminó vacía.")
            return
        with open(ruta, "rb") as f:
            if f.read(4) != b"PK\x03\x04":
                ruta.unlink(missing_ok=True)
                self._fin(False, f"{ruta.name} no es un APK válido (probablemente una página HTML); se borró.")
                return
        self.log_signal.emit("🔎 Comprobando firma...")
        ok, detalle = verificar_apk(ruta)
        self.log_signal.emit(f"   {detalle}")
        if ok is False:
            ruta.unlink(missing_ok=True)
            self._fin(False, "Archivo eliminado: firma inválida.")
        elif ok is None:
            ruta.unlink(missing_ok=True)
            self._fin(
                False,
                "Archivo eliminado: no se pudo verificar la firma con apksigner. "
                "Instala apksigner para validar APK descargados.",
            )
        else:
            self._fin(True, f"APK descargado y firma válida en:\n{ruta}")


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    if len(sys.argv) != 3:
        print("Uso: web_apk_downloader.py <url https de la página> <id.del.paquete>")
        sys.exit(2)
    app = QApplication(sys.argv)
    dl = WebApkDownloader()
    dl.log_signal.connect(print)
    dl.fin_signal.connect(lambda ok, t: print(("✅ " if ok else "❌ ") + t))
    dl.view.resize(1000, 700)
    dl.view.setWindowTitle("Eagle Fox — descarga web de APK (aislada)")
    dl.view.show()
    app.aboutToQuit.connect(dl.cerrar)
    dl.descargar_desde_web(sys.argv[1], sys.argv[2])
    sys.exit(app.exec())
