# TAREA: integrar el descargador web aislado en apk_downloader.py (y terminar la limpieza)

Lee apk_downloader.py, tests/test_apk_downloader_local.py y prompt_apk_v2.md COMPLETOS. Antes: `git add -A && git commit -m "respaldo antes de integrar modo web"`.

## Parte A: limpieza (de prompt_apk_v2.md) con UNA excepción
Aplica prompt_apk_v2.md, PERO:
- CONSERVA la fuente "Aurora Store (oficial)" (descarga el APK del instalador desde GitLab Releases) y su corrección de URLs /uploads/. No la borres.
- Quita F-Droid y la opción anónima "Play Store Oficial (Motor Aurora)" como indica el v2.
- Mantén Google Play con cuenta secundaria como el v2 la describe (manual, nunca en Automático).
- Ignora del v2 la instrucción de quitar el modo Web: ese modo se integra ahora (Parte B).
- No toques tvremote.py, chatnet.py, interceptor.py, eagleclaw.py, browser.py ni nada del puente IPTV. No abras puertos ni escuches en 127.0.0.1.

## Parte B: modo "Web (Chromium aislado)"
1. Crea el archivo web_apk_downloader.py EXACTAMENTE con el código de abajo (es un módulo aparte; no copies su contenido dentro de apk_downloader.py). Verifica con `python3 -m py_compile`. No cambies su lógica sin decírmelo; si ves un error real, repórtalo y propón el cambio.
2. En apk_downloader.py añade al combo "Web (Chromium aislado)" (valor "web"). Esta fuente NUNCA entra en Automático. Al elegirla: el campo de texto recibe la URL https de la página de descarga y aparece un segundo campo para el ID del paquete (ej. org.ejemplo.app), con validación (RE_PAQUETE y esquema https). Importa web_apk_downloader de forma perezosa (solo al usar esta fuente); si falla el import, mensaje claro sin romper el resto.
3. Crea un WebApkDownloader por ventana, conecta log_signal a la consola y fin_signal a finalizar_descarga, muestra su `view` en una ventana aparte (dl.view.show()) para que el usuario resuelva captchas o pulse el botón, y llama a dl.cerrar() al cerrar la ventana principal. Botón/atajo para cancelar con dl.cancelar().
4. Textos honestos: "firma comprobada con apksigner", nunca "oficial" ni "verificado por el desarrollador". Sin User-Agent falso. Sin librerías nuevas (nada de curl_cffi, Playwright, requests, bs4).
5. Si apksigner no está, el mensaje final debe decir "firma SIN verificar".

## Pruebas
Amplía tests/test_apk_downloader_local.py: validación de ID y de URL del modo web, nombre_seguro con "../", que fin_signal se emita UNA sola vez aunque lleguen varios eventos, rechazo de .xapk/.apks/.apkm, descarga que no empieza con PK\x03\x04 (se borra), firma inválida (se borra), apksigner ausente ("SIN verificar"), cancelar. Usa objetos falsos para el item de descarga (sin red) y QT_QPA_PLATFORM=offscreen, HOME temporal. Ejecuta TODA la suite y reporta resultados reales. Al final lista lo que NO se pudo probar sin red/sin un sitio real, y dime el comando exacto para la prueba manual: `eaglefox-codecs web_apk_downloader.py "https://URL" org.ejemplo.app`.

## Código de web_apk_downloader.py (crear tal cual)
```python
#!/usr/bin/env python3
"""EAGLE FOX - Descarga de APK desde una página web con un Chromium AISLADO.

- Usa su PROPIO perfil QtWebEngine ("EagleFoxApkWeb"): no toca el perfil, el User-Agent,
  el interceptor ni las descargas del navegador principal, ni el puente IPTV.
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
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView

CARPETA_DESCARGAS = Path.home() / "Descargas" / "EagleFox_APKs"
RE_PAQUETE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
ESPERA_DESCARGA_MS = 180_000  # 3 min para que aparezca una descarga (por si hay captcha)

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


class WebApkDownloader(QObject):
    log_signal = pyqtSignal(str)
    fin_signal = pyqtSignal(bool, str)   # se emite UNA sola vez por descarga

    def __init__(self, parent=None):
        super().__init__(parent)
        # Perfil propio y SIEMPRE aislado. Sin setHttpUserAgent: se usa el UA real del motor.
        self.profile = QWebEngineProfile("EagleFoxApkWeb", self)
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.page = QWebEnginePage(self.profile, self)
        self.view = QWebEngineView()
        self.view.setPage(self.page)

        self.paquete = ""
        self.destino_dir = CARPETA_DESCARGAS
        self._ruta_final: Path | None = None
        self._activa = None
        self._terminado = True
        self._intento_clic = False

        self._reloj = QTimer(self)
        self._reloj.setSingleShot(True)
        self._reloj.timeout.connect(self._sin_descarga)

        self.page.loadFinished.connect(self._on_load_finished)
        self.profile.downloadRequested.connect(self._on_download_requested)

    # ----------------------------------------------------------------- API
    def descargar_desde_web(self, url_pagina: str, paquete: str) -> None:
        paquete = (paquete or "").strip()
        if not RE_PAQUETE.fullmatch(paquete):
            self._fin(False, "ID de paquete inválido (ej. org.ejemplo.app).")
            return
        partes = urlsplit((url_pagina or "").strip())
        if partes.scheme != "https" or not partes.hostname:
            self._fin(False, "Solo se admiten páginas https.")
            return

        self.paquete = paquete
        self.destino_dir = CARPETA_DESCARGAS / nombre_seguro(paquete, "app")
        self.destino_dir.mkdir(parents=True, exist_ok=True)
        self._terminado = False
        self._activa = None
        self._ruta_final = None
        self._intento_clic = False
        self._reloj.start(ESPERA_DESCARGA_MS)
        self.log_signal.emit(f"▶ Abriendo en Chromium aislado: {partes.hostname}")
        self.page.load(QUrl(url_pagina.strip()))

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
            self._fin(True, f"APK descargado en:\n{ruta}\n⚠ La firma NO se pudo comprobar.")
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
```
