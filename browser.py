"""Ventana principal, paginas y contexto de la aplicacion EAGLE FOX."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from urllib.parse import urlparse

from PyQt6.QtCore import QObject, QStandardPaths, QThread, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence
from PyQt6.QtWebEngineCore import (
    QWebEngineDownloadRequest, QWebEngineNewWindowRequest, QWebEnginePage, QWebEngineProfile,
    QWebEngineSettings,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication, QDialog, QDockWidget, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QStackedWidget,
    QTabBar,
    QTabWidget, QVBoxLayout, QWidget,
)

import icons
import pages
import extplayer
from addons import ExtensionHub, UserAddonManager
from eagleclaw import EagleClaw
from interceptor import EagleInterceptor
from netproxy import TorProcess, apply_application_proxy
from obs_bridge import ObsBridge
from settings_dialog import SettingsDialog
from store import Store
from theme import C
from util import APP_NAME, SEARCH_ENGINES, app_dir, data_dir, is_popup_strict_host, resolve_input
from widgets import DownloadRow, FindBar, Omnibox, tool_button
from kpxc_ui import KeePassXCController, KeePassXCUI
from keepassxc import KeePassXCClient, KeePassXCError
from sniffer_button import SnifferButton
from retro_launcher import RetroButton
import imgclean
import localsite
import vmlauncher
import chatnet
chatnet.start()
import command_palette
import vkeyboard
import sys
try:
    if sys.platform == "win32":
        raise ImportError
    from terminal import TerminalDock
except ImportError:  # Windows: sin terminal integrada
    TerminalDock = None

try:  # Qt >= 6.8
    from PyQt6.QtWebEngineCore import QWebEnginePermission
except ImportError:  # pragma: no cover
    QWebEnginePermission = None

# ---------------------------------------------------------------------------
# User-Agent real y moderno de Google Chrome.
# ---------------------------------------------------------------------------
CHROME_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)


from PyQt6.QtWidgets import QScrollArea, QGridLayout

def _chrome_ua() -> str:
    """Devuelve el User-Agent moderno de Chrome para los perfiles de Eagle Fox."""
    return CHROME_USER_AGENT


def configure_global_user_agent(ua: str | None = None) -> None:
    """
    Aplica el User-Agent al perfil por defecto de QtWebEngine
    (QWebEngineProfile.defaultProfile()).

    Debe llamarse DESPUES de crear QApplication y ANTES de crear cualquier
    QWebEngineProfile / QWebEngineView, para que se use desde la primera peticion.
    """
    profile = QWebEngineProfile.defaultProfile()
    profile.setHttpUserAgent(ua or CHROME_USER_AGENT)
    profile.setPersistentCookiesPolicy(
        QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
    )


_INTERNAL_SCHEMES = ("eaglefox", "data", "about", "")


def display_url(url: QUrl) -> str:
    return "" if url.scheme() in _INTERNAL_SCHEMES else url.toString()


def _attr(name: str):
    return getattr(QWebEngineSettings.WebAttribute, name, None)


def configure_profile_settings(profile: QWebEngineProfile, tor_mode: bool) -> None:
    s = profile.settings()
    wanted = {
        "JavascriptEnabled": True, "LocalStorageEnabled": True, "PluginsEnabled": True,
        "FullScreenSupportEnabled": True, "PlaybackRequiresUserGesture": False,
        "ScrollAnimatorEnabled": True, "WebGLEnabled": True, "Accelerated2dCanvasEnabled": True,
        "ErrorPageEnabled": True, "AutoLoadIconsForPage": True, "PdfViewerEnabled": True,
        "JavascriptCanOpenWindows": True, "WebRTCPublicInterfacesOnly": True,
        "DnsPrefetchEnabled": not tor_mode,
    }
    for name, value in wanted.items():
        attr = _attr(name)
        if attr is not None:
            s.setAttribute(attr, value)


class AndroidPackageVerificationThread(QThread):
    result_ready = pyqtSignal(str, str, bool)
    AVISO_FIRMA = (
        "Una firma válida solo indica que el archivo está firmado, no de quién es: "
        "compara el certificado con el de una copia que ya tengas instalada."
    )

    def __init__(self, path: Path, package_module) -> None:
        super().__init__()
        self.path = path
        self.package_module = package_module

    def run(self) -> None:
        lines = [f"Archivo: {self.path.name}"]
        verified = False
        try:
            digest = self.package_module.sha256_archivo(self.path)
            lines.append(f"SHA-256: {digest}")
            if self.path.suffix.lower() == ".apk":
                valid, details = self.package_module.verificar_apk(self.path)
                lines.append(f"Firma: {details}")
                verified = valid is True
            else:
                import tempfile

                logs = []
                try:
                    with tempfile.TemporaryDirectory(
                        prefix="eaglefox-android-verification-"
                    ) as temporary:
                        ok, message, _parts = self.package_module.procesar_archivo_local(
                            self.path,
                            Path(temporary),
                            logs.append,
                            incluir_sha256_completo=True,
                        )
                    if not ok:
                        raise RuntimeError(message)
                    verified = True
                finally:
                    lines.append("Verificación de APK internos:")
                    lines.extend(
                        log.removeprefix("🔎 ")
                        for log in logs
                        if log.startswith("🔎 ")
                    )
            lines.append(self.AVISO_FIRMA)
        except Exception as error:
            lines.append(f"No se pudo completar la verificación: {error}")
            lines.append(self.AVISO_FIRMA)
        self.result_ready.emit(self.path.name, "\n".join(lines), verified)


# =============================================================================== contexto
class AppContext(QObject):
    """Estado compartido entre ventanas: ajustes, Eagle Claw, perfil, Tor, extensiones."""

    def __init__(self) -> None:
        super().__init__()
        self.store = Store()
        self.popup_strict_domains: set[str] = set()
        for path in (app_dir() / "popup_estricto.txt", data_dir() / "popup_estricto.txt"):
            if not path.is_file():
                continue
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                domain = line.split("#", 1)[0].strip().lower().removeprefix("www.")
                if domain:
                    self.popup_strict_domains.add(domain)
        self.eagle = EagleClaw(self.store.get)
        self.tor = TorProcess()
        self.windows: list[BrowserWindow] = []
        self.closed_tabs: list[str] = []
        self._android_verification_queue = []
        self._android_verification_worker = None
        self._android_verification_dialog = None
        self._android_verification_window = None
        self._android_verification_result_received = False
        self._android_verification_thread_ended = False
        self.userscripts = UserAddonManager(self.store)
        self.interceptor = EagleInterceptor(self.eagle, self.store.get, self)
        self.interceptor.blocked.connect(self.on_blocked)
        self._private_profiles: list[QWebEngineProfile] = []

        self.startup_connection_error = self._apply_connection_initial()
        self.profile = self._make_profile(private=False)
        self.hub = ExtensionHub(self.profile, self.eagle, self, store=self.store)
        self.reload_addons()
        self.kpxc = KeePassXCController(self.store.dir, self, store=self.store)

    # ---------------------------------------------------------------- perfiles
    def _make_profile(self, private: bool) -> QWebEngineProfile:
        if private:
            p = QWebEngineProfile(self)  # sin nombre = fuera de registro (no guarda nada)
            self._private_profiles.append(p)
        else:
            p = QWebEngineProfile("EagleFox", self)
            base = self.store.dir / "webprofile"
            # p.setPersistentStoragePath(str(base / "storage"))
            p.setCachePath(str(base / "cache"))
            p.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        p.setUrlRequestInterceptor(self.interceptor)
        configure_profile_settings(p, self.store.get("proxy_mode") == "tor")
        p.downloadRequested.connect(self.on_download)
        self.userscripts.install_into(p)
        return p

    def new_private_profile(self) -> QWebEngineProfile:
        return self._make_profile(private=True)

    # ---------------------------------------------------------------- addons
    def reload_addons(self) -> None:
        self.userscripts.scan()
        self.userscripts.install_into(self.profile)
        for p in self._private_profiles:
            self.userscripts.install_into(p)

    # ---------------------------------------------------------------- conexion
    def _apply_connection_initial(self) -> str:
        mode = self.store.get("proxy_mode")
        if mode == "tor":
            port = int(self.store.get("tor_port"))
            if not self.tor.start(port, self.store.get("tor_path")):
                apply_application_proxy("direct", "socks5", "", 0)
                self.store.set("proxy_mode", "direct")
                return self.tor.error
            apply_application_proxy("tor", "socks5", "127.0.0.1", port)
        elif mode in ("doh", "warp"):
            err = apply_application_proxy(mode, "socks5", "", 0, self.store.get("doh_server", "cloudflare"))
            if err:
                self.store.set("proxy_mode", "direct")
            return err
        elif mode == "custom":
            apply_application_proxy("custom", self.store.get("proxy_type"),
                                    self.store.get("proxy_host"), int(self.store.get("proxy_port")))
        else:
            apply_application_proxy("direct", "socks5", "", 0)
        return ""

    def apply_connection(self) -> str:
        mode = self.store.get("proxy_mode")
        err = ""
        if mode == "tor":
            port = int(self.store.get("tor_port"))
            if not self.tor.start(port, self.store.get("tor_path")):
                return self.tor.error
            apply_application_proxy("tor", "socks5", "127.0.0.1", port)
        elif mode in ("doh", "warp"):
            self.tor.stop()
            err = apply_application_proxy(mode, "socks5", "", 0, self.store.get("doh_server", "cloudflare"))
            if err:
                return err
        else:
            self.tor.stop()
            if mode == "custom":
                apply_application_proxy("custom", self.store.get("proxy_type"),
                                        self.store.get("proxy_host"), int(self.store.get("proxy_port")))
            else:
                apply_application_proxy("direct", "socks5", "", 0)
        tor_mode = mode == "tor"
        configure_profile_settings(self.profile, tor_mode)
        for p in self._private_profiles:
            configure_profile_settings(p, tor_mode)
        for w in self.windows:
            w.update_badges()
        return err

    def mode_label(self) -> str:
        return {
            "tor": "Tor",
            "custom": "Proxy personalizado",
            "doh": "DNS de Cloudflare",
            "warp": "VPN gratis (Cloudflare WARP)",
        }.get(self.store.get("proxy_mode"), "Conexión directa")

    # ---------------------------------------------------------------- utilidades
    def active_window(self) -> "BrowserWindow | None":
        w = QApplication.activeWindow()
        if isinstance(w, BrowserWindow):
            return w
        return self.windows[-1] if self.windows else None

    def default_download_dir(self) -> Path:
        d = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        return Path(d or Path.home() / "Downloads")

    def blocked_total(self) -> int:
        return int(self.store.get("stats_blocked_total", 0)) + self.eagle.navigations_blocked + self.eagle.requests_blocked

    def refresh_shields(self) -> None:
        for w in self.windows:
            w.update_shield()

    def clear_browsing_data(self) -> None:
        self.profile.clearHttpCache()
        self.profile.cookieStore().deleteAllCookies()
        QMessageBox.information(self.active_window(), APP_NAME, "Cookies y caché borradas.")

    def on_blocked(self, host: str, first_party: str) -> None:
        for w in self.windows:
            w.note_blocked(first_party)

    # ---------------------------------------------------------------- descargas
    def on_download(self, dl) -> None:
        win = self.active_window()
        name, url = dl.downloadFileName(), dl.url().toString()
        verdict = self.eagle.check_download(url, name)
        if verdict.blocked:
            QMessageBox.warning(win, "Eagle Claw", f"Descarga bloqueada:\n{name}\n\n{verdict.reason}")
            dl.cancel()
            return
        folder = Path(self.store.get("download_dir") or self.default_download_dir())
        folder.mkdir(parents=True, exist_ok=True)
        if self.store.get("ask_download_location"):
            path, _ = QFileDialog.getSaveFileName(win, "Guardar archivo", str(folder / name))
            if not path:
                dl.cancel()
                return
            dl.setDownloadDirectory(str(Path(path).parent))
            dl.setDownloadFileName(Path(path).name)
        else:
            dl.setDownloadDirectory(str(folder))
        dl.accept()
        if self.store.get("strip_metadata", True):
            dl.isFinishedChanged.connect(lambda d=dl, w=win: self._clean_download(d, w))
        if (
            Path(dl.downloadFileName()).suffix.lower()
            in (".apk", ".xapk", ".apks", ".apkm")
            and self.store.get("verify_android_packages", True)
        ):
            dl.isFinishedChanged.connect(
                lambda *_args, d=dl, w=win: self._verify_android_package(d, w)
            )
        if win:
            win.add_download(dl)

    def _verify_android_package(self, dl, win) -> None:
        if dl.state() != QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
            return
        if dl.property("_eaglefoxAndroidPackageVerified"):
            return
        dl.setProperty("_eaglefoxAndroidPackageVerified", True)

        path = Path(dl.downloadDirectory()) / dl.downloadFileName()
        try:
            import apk_packages
        except Exception as error:
            self._android_verification_queue.append(
                (path, win, None, f"No se pudo cargar apk_packages: {error}")
            )
        else:
            self._android_verification_queue.append((path, win, apk_packages, ""))
        self._start_next_android_verification()

    def _start_next_android_verification(self) -> None:
        if (
            self._android_verification_worker is not None
            or self._android_verification_dialog is not None
            or not self._android_verification_queue
        ):
            return
        path, win, apk_module, import_error = self._android_verification_queue.pop(0)
        if import_error:
            self._show_android_verification_result(
                path.name,
                f"Archivo: {path.name}\n{import_error}\n"
                f"{AndroidPackageVerificationThread.AVISO_FIRMA}",
                False,
                win,
            )
            return

        worker = AndroidPackageVerificationThread(path, apk_module)
        self._android_verification_worker = worker
        self._android_verification_window = win
        self._android_verification_result_received = False
        self._android_verification_thread_ended = False
        worker.result_ready.connect(self._android_package_verification_result)
        worker.finished.connect(self._android_verification_thread_finished)
        worker.start()

    def _android_package_verification_result(
        self, name: str, details: str, verified: bool
    ) -> None:
        self._android_verification_result_received = True
        self._show_android_verification_result(
            name, details, verified, self._android_verification_window
        )
        if self._android_verification_thread_ended:
            self._android_verification_worker = None
            self._start_next_android_verification()

    def _android_verification_thread_finished(self) -> None:
        worker = self._android_verification_worker
        if worker is not None:
            worker.deleteLater()
        self._android_verification_thread_ended = True
        if self._android_verification_result_received:
            self._android_verification_worker = None
            self._start_next_android_verification()

    def _show_android_verification_result(
        self, name: str, details: str, verified: bool, win
    ) -> None:
        if win is not None:
            try:
                win.statusBar().showMessage(
                    ("Verificación completada: " if verified else "Verificación incompleta: ")
                    + name,
                    7000,
                )
            except RuntimeError:
                win = None
        dialog = QMessageBox(win)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setWindowTitle("Verificación de paquete Android")
        dialog.setText(details)
        dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(self._android_verification_dialog_finished)
        self._android_verification_dialog = dialog
        dialog.show()

    def _android_verification_dialog_finished(self, _result: int) -> None:
        self._android_verification_dialog = None
        self._start_next_android_verification()

    def _clean_download(self, dl, win) -> None:
        if not dl.isFinished():
            return
        path = str(Path(dl.downloadDirectory()) / dl.downloadFileName())
        if imgclean.clean_file(path) and win:
            win.statusBar().showMessage("Metadatos ocultos eliminados de " + dl.downloadFileName(), 5000)

    # ---------------------------------------------------------------- cierre
    def window_closed(self, win: "BrowserWindow") -> None:
        if win in self.windows:
            self.windows.remove(win)
        if not self.windows:
            self.store.set("stats_blocked_total", self.blocked_total())
            self.store.flush()
            self.tor.stop()


# =============================================================================== pagina
class BrowserPage(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, win: "BrowserWindow") -> None:
        super().__init__(profile, win)
        self.win = win
        self.ctx = win.ctx
        self.linkHovered.connect(lambda u: win.statusBar().showMessage(u, 4000) if u else win.statusBar().clearMessage())
        self.fullScreenRequested.connect(self._fullscreen)
        self.certificateError.connect(self._cert_error)
        self.authenticationRequired.connect(self._auth)
        self.newWindowRequested.connect(self._handle_new_window_requested)
        if QWebEnginePermission is not None and hasattr(self, "permissionRequested"):
            self.permissionRequested.connect(self._permission)
        elif hasattr(self, "featurePermissionRequested"):
            self.featurePermissionRequested.connect(self._legacy_permission)

    # -- navegacion
    def javaScriptConsoleMessage(self, level, message, line, source):

        if message.startswith("EFOBS:"):
            self.win.handle_obs_recorder_message(self, message[len("EFOBS:"):])
            return

        if self.win.kpxc_ui.handle_console(message):
            return

        super().javaScriptConsoleMessage(level, message, line, source)

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        if is_main_frame and url.scheme() in ("http", "https") and extplayer.is_tiktok_video(url.toString()):
            if self.ctx.store.get("ext_player", True) and extplayer.play(url.toString()):
                self.win.statusBar().showMessage("Reproduciendo en el reproductor externo…", 4000)
                return False
        if url.scheme() == "eaglefox-allow":
            from urllib.parse import parse_qs
            query = url.query(QUrl.ComponentFormattingOption.FullyEncoded)
            target = parse_qs(query).get("u", [""])[0]
            if target:
                self.ctx.eagle.allow_once(urlparse(target).hostname or "")
                QTimer.singleShot(0, lambda: self.setUrl(QUrl(target)))
            return False
        if is_main_frame and url.scheme() in ("http", "https"):
            verdict = self.ctx.eagle.check_navigation(url.toString())
            if verdict.blocked:
                u = url.toString()
                QTimer.singleShot(0, lambda: self.setHtml(pages.blocked_html(u, verdict.reason, verdict.source), QUrl("eaglefox://blocked/")))
                self.win.note_navigation_blocked()
                return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def chooseFiles(self, mode, old_files, accepted_mime_types):
        files = super().chooseFiles(mode, old_files, accepted_mime_types)
        if not self.ctx.store.get("strip_upload_metadata", True):
            return files
        import shutil
        import tempfile
        out = []
        for f in files:
            try:
                if Path(f).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                    d = Path(tempfile.mkdtemp(prefix="eaglefox-up-"))
                    dst = d / Path(f).name
                    shutil.copy2(f, dst)
                    if imgclean.clean_file(str(dst)):
                        self.win.statusBar().showMessage("Metadatos ocultos eliminados de la foto que subes", 4000)
                    out.append(str(dst))
                    continue
            except Exception:
                pass
            out.append(f)
        return out

    def createWindow(self, wtype):
        return None

    def _handle_new_window_requested(self, request: QWebEngineNewWindowRequest) -> None:
        host = self.url().host().lower()
        background = (
            request.destination()
            == QWebEngineNewWindowRequest.DestinationType.InNewBackgroundTab
        )
        if not background and is_popup_strict_host(host, self.ctx.popup_strict_domains):
            self.win.statusBar().showMessage(
                f"Ventana emergente bloqueada en {host} (Ctrl+clic para abrir)", 4000
            )
            self.win.note_navigation_blocked()
            return

        target = request.requestedUrl()
        target_host = target.host().lower()
        if target_host and self.ctx.eagle.blocklist.match(target_host):
            verdict = self.ctx.eagle.check_navigation(target.toString())
            if verdict.blocked:
                self.win.note_navigation_blocked()
                self.win.statusBar().showMessage(
                    f"Enlace bloqueado: {target_host} está en la lista de bloqueo.", 5000
                )
                return

        view = self.win.new_tab(None, background=background)
        request.openIn(view.page())

    # -- pantalla completa
    def _fullscreen(self, req) -> None:
        req.accept()
        self.win.set_html_fullscreen(req.toggleOn())

    # -- certificados
    def _cert_error(self, error) -> None:
        if not error.isOverridable():
            error.rejectCertificate()
            return
        error.defer()

        def ask() -> None:
            r = QMessageBox.warning(
                self.win, "Conexión no segura",
                f"{error.url().host()}\n\n{error.description()}\n\n¿Continuar de todos modos?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            )
            error.acceptCertificate() if r == QMessageBox.StandardButton.Yes else error.rejectCertificate()

        QTimer.singleShot(0, ask)

    # -- autenticacion HTTP
    def _auth(self, url: QUrl, auth) -> None:
        user, ok = QInputDialog.getText(self.win, "Iniciar sesión", f"Usuario para {url.host()}:")
        if not ok:
            return
        pw, ok = QInputDialog.getText(self.win, "Iniciar sesión", "Contraseña:", QLineEdit.EchoMode.Password)
        if ok:
            auth.setUser(user)
            auth.setPassword(pw)

    # -- permisos (camara, microfono, ubicacion...)
    def _permission(self, perm) -> None:
        PT = QWebEnginePermission.PermissionType
        names = {}
        for attr, text in (
            ("MediaAudioCapture", "usar el micrófono"), ("MediaVideoCapture", "usar la cámara"),
            ("MediaAudioVideoCapture", "usar la cámara y el micrófono"), ("Geolocation", "conocer tu ubicación"),
            ("Notifications", "enviarte notificaciones"), ("DesktopVideoCapture", "compartir tu pantalla"),
            ("DesktopAudioVideoCapture", "compartir tu pantalla y audio"), ("ClipboardReadWrite", "leer el portapapeles"),
        ):
            if hasattr(PT, attr):
                names[getattr(PT, attr)] = text
        what = names.get(perm.permissionType(), "usar una función del navegador")
        host = perm.origin().host() or "Este sitio"
        r = QMessageBox.question(self.win, "Permiso solicitado", f"{host} quiere {what}.\n\n¿Permitir?")
        perm.grant() if r == QMessageBox.StandardButton.Yes else perm.deny()

    def _legacy_permission(self, origin: QUrl, feature) -> None:  # pragma: no cover
        r = QMessageBox.question(self.win, "Permiso solicitado", f"{origin.host()} solicita un permiso. ¿Permitir?")
        P = QWebEnginePage.PermissionPolicy
        self.setFeaturePermission(origin, feature, P.PermissionGrantedByUser if r == QMessageBox.StandardButton.Yes else P.PermissionDeniedByUser)


# =============================================================================== ventana
class EagleView(QWebEngineView):
    """Vista web con el menú contextual estándar de Qt + el traductor nativo."""

    def __init__(self, win: "BrowserWindow") -> None:
        super().__init__()
        self.win = win
        self._translated = False

    def contextMenuEvent(self, ev) -> None:
        menu = None
        for maker in (getattr(self, "createStandardContextMenu", None),
                      getattr(self.page(), "createStandardContextMenu", None)):
            if maker is None:
                continue
            try:
                menu = maker()
                break
            except Exception:
                menu = None
        if menu is None:
            super().contextMenuEvent(ev)
            return
        self._ctx_menu = menu  # mantiene vivo el menú mientras está abierto
        from PyQt6.QtGui import QGuiApplication
        W = QWebEnginePage.WebAction
        page = self.page()
        have = " | ".join(a.text().replace("&", "").lower() for a in menu.actions())

        def need(*words) -> bool:
            return not any(w in have for w in words)

        def add(text, slot):
            a = menu.addAction(text)
            a.triggered.connect(lambda _=False: slot())
            return a

        try:
            r = self.lastContextMenuRequest()
            blank = (not r.linkUrl().isValid() and not r.selectedText()
                     and r.mediaType() == type(r).MediaType.MediaTypeNone
                     and not r.isContentEditable())
        except Exception:
            blank = True

        # Atrás / Adelante / Recargar arriba (solo en espacio libre)
        if blank and need("back", "atrás", "atras", "reload", "recargar"):
            hist = page.history()
            nav = []
            for text, act, ok in (("←  Atrás", W.Back, hist.canGoBack()),
                                  ("→  Adelante", W.Forward, hist.canGoForward()),
                                  ("⟳  Recargar", W.Reload, True)):
                a = QAction(text, menu)
                a.setEnabled(ok)
                a.triggered.connect(lambda _=False, w=act: page.triggerAction(w))
                nav.append(a)
            existing = menu.actions()
            if existing:
                menu.insertActions(existing[0], nav)
                menu.insertSeparator(existing[0])
            else:
                for a in nav:
                    menu.addAction(a)

        menu.addSeparator()
        if need("save page", "guardar página", "guardar pagina"):
            add("Guardar página como…", lambda: page.triggerAction(W.SavePage))
        add("Guardar como PDF…", self.win.save_pdf)
        if need("select all", "seleccionar todo"):
            add("Seleccionar todo", lambda: page.triggerAction(W.SelectAll))
        if need("source", "código fuente", "codigo fuente"):
            add("Ver código fuente de la página", self.win.view_source)
        add("Copiar dirección de la página",
            lambda: QGuiApplication.clipboard().setText(self.url().toString()))

        def inspect():
            w = self.win
            if w._devtools_dock is None or not w._devtools_dock.isVisible():
                w.toggle_devtools()
            QTimer.singleShot(200, lambda: page.triggerAction(W.InspectElement))

        if need("inspect", "inspeccion"):
            add("Inspeccionar elemento", inspect)

        if self.url().scheme() in ("http", "https"):
            menu.addSeparator()
            link = ""
            try:
                lu = self.lastContextMenuRequest().linkUrl()
                if lu.isValid() and lu.scheme() in ("http", "https"):
                    link = lu.toString()
            except Exception:
                pass
            if link:
                add("Descargar video de este enlace…", lambda: self.win.download_video(link))
            add("Descargar video de esta página…", lambda: self.win.download_video(self.url().toString()))
            add("Traducir al español (Google)", self.win.translate_page)
            if self._translated:
                add("Ver página original", self.win.untranslate_page)
        menu.popup(ev.globalPos())


class BrowserWindow(QMainWindow):
    obs_result = pyqtSignal(object, object, object)

    def __init__(self, ctx: AppContext, private: bool = False) -> None:
        super().__init__()
        self.ctx = ctx
        self.store = ctx.store
        self.private = private
        self._obs_bridge = ObsBridge()
        self._obs_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="eaglefox-obs")
        self.obs_result.connect(self._deliver_obs_result)
        self.profile = ctx.new_private_profile() if private else ctx.profile
        self._html_fs = False
        self._devtools_dock: QDockWidget | None = None
        self._devtools_view: QWebEngineView | None = None
        self._apk_downloader_window = None
        self._apk_downloader_close_pending = False

        icon_path = app_dir() / "eagle-fox.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.setWindowTitle(APP_NAME + (" — Privada" if private else ""))
        self.resize(1280, 820)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        col = QVBoxLayout(root)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        # ---- franja de pestanas
        self.tabstrip = QWidget()
        self.tabstrip.setObjectName("tabstrip")
        strip = QHBoxLayout(self.tabstrip)
        strip.setContentsMargins(8, 0, 8, 0)
        strip.setSpacing(4)
        self.tabbar = QTabBar()
        self.tabbar.setTabsClosable(True)
        self.tabbar.setMovable(True)
        self.tabbar.setExpanding(False)
        self.tabbar.setDocumentMode(True)
        self.tabbar.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabbar.setUsesScrollButtons(True)
        self.tabbar.setDrawBase(False)
        self.tabbar.tabCloseRequested.connect(self.close_tab)
        self.tabbar.currentChanged.connect(self._current_changed)
        self.newtab_btn = tool_button("plus", "Nueva pestaña (Ctrl+T)", 16, C["text"])
        self.newtab_btn.setObjectName("newtab")
        self.newtab_btn.setFixedSize(28, 28)
        self.newtab_btn.clicked.connect(lambda: self.new_tab("newtab"))
        # como en Chromium: el "+" va pegado a la ultima pestana, no al borde de la ventana
        strip.addWidget(self.tabbar)
        strip.addWidget(self.newtab_btn)
        strip.addStretch(1)
        col.addWidget(self.tabstrip)

        # ---- barra de herramientas
        self.toolbar = QWidget()
        self.toolbar.setObjectName("toolbar")
        tb = QHBoxLayout(self.toolbar)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(4)
        self.btn_back = tool_button("back", "Atrás (Alt+←)")
        self.btn_fwd = tool_button("forward", "Adelante (Alt+→)")
        self.btn_reload = tool_button("reload", "Recargar (F5)")
        self.btn_home = tool_button("home", "Inicio (Alt+Inicio)")
        self.btn_back.clicked.connect(lambda: self._cur_do("back"))
        self.btn_fwd.clicked.connect(lambda: self._cur_do("forward"))
        self.btn_reload.clicked.connect(self._reload_or_stop)
        self.btn_home.clicked.connect(self.go_home)
        self.omnibox = Omnibox()
        self.omnibox.submitted.connect(self.navigate)
        self.omnibox.shield_clicked.connect(self._shield_menu)
        self.omnibox.star_clicked.connect(self.toggle_bookmark)
        self.badge_mode = QLabel("")
        self.badge_mode.setObjectName("badge")
        self.btn_ext = tool_button("puzzle", "Extensiones")
        self.btn_ext.clicked.connect(self._extensions_menu)
        self.btn_side = tool_button("sidebar", "Barra lateral (Ctrl+H)")
        self.btn_side.setCheckable(True)
        self.btn_side.clicked.connect(lambda: self.toggle_sidebar())
        self.btn_menu = tool_button("menu", "Menú")
        self.btn_menu.clicked.connect(self._main_menu)
        self.kpxc_ui = KeePassXCUI(self)
        self.sniffer_btn = SnifferButton(self)
        self.retro_btn = RetroButton(self)
        self.btn_radio = QPushButton("Radio", self.toolbar)
        self.btn_radio.clicked.connect(self.open_radio)
        self.btn_music = QPushButton("Música", self.toolbar)
        self.btn_music.clicked.connect(self.open_music)
        for w in (self.btn_back, self.btn_fwd, self.btn_reload, self.btn_home):
            tb.addWidget(w)
        tb.addSpacing(4)
        tb.addWidget(self.omnibox, 1)
        tb.addSpacing(4)
        tb.addWidget(self.badge_mode)
        for w in (self.kpxc_ui.button, self.btn_ext, self.btn_side, self.btn_menu):
            tb.addWidget(w)
        tb.addWidget(self.btn_radio)
        tb.addWidget(self.btn_music)
        self.sniffer_btn.hide()  # ya está en el menú hamburguesa
        tb.addWidget(self.retro_btn)
        col.addWidget(self.toolbar)

        self.findbar = FindBar()
        self.findbar.find_requested.connect(self._find)
        find_row = QHBoxLayout()
        find_row.setContentsMargins(0, 0, 0, 0)
        find_row.addStretch(1)
        find_row.addWidget(self.findbar)
        self.find_wrap = QWidget()
        self.find_wrap.setLayout(find_row)
        col.addWidget(self.find_wrap)

        self.stack = QStackedWidget()
        col.addWidget(self.stack, 1)
        self.statusBar().setSizeGripEnabled(False)

        self._build_sidebar()
        self._build_actions()
        self.terminal_dock = TerminalDock(self) if TerminalDock else None
        self.vkeyboard = vkeyboard.VKeyboardDock(self)
        self.update_badges()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)
        self._flush_timer = QTimer(self)
        self._flush_timer.timeout.connect(self.store.flush)
        self._flush_timer.start(15000)

        ctx.windows.append(self)
        ctx.hub.message.connect(lambda m: self.statusBar().showMessage(m, 8000))

    # ================================================================ pestanas
    def views(self) -> list[QWebEngineView]:
        return [self.tabbar.tabData(i) for i in range(self.tabbar.count())]

    def current_view(self) -> QWebEngineView | None:
        i = self.tabbar.currentIndex()
        return self.tabbar.tabData(i) if i >= 0 else None

    def _index_of(self, view) -> int:
        for i in range(self.tabbar.count()):
            if self.tabbar.tabData(i) is view:
                return i
        return -1

    def new_tab(self, url, background: bool = False) -> QWebEngineView:
        view = EagleView(self)
        page = BrowserPage(self.profile, self)
        view.setPage(page)
        try:
            view.page().setBackgroundColor(QColor("transparent"))
        except Exception:
            pass
        self.kpxc_ui.install_into(page)
        view.blocked_count = 0
        view.loading = False
        view.setZoomFactor(int(self.store.get("default_zoom", 100)) / 100)
        view.titleChanged.connect(lambda t, v=view: self._title_changed(v, t))
        view.iconChanged.connect(lambda ic, v=view: self._icon_changed(v, ic))
        view.urlChanged.connect(lambda u, v=view: self._url_changed(v, u))
        view.loadStarted.connect(lambda v=view: self._load_started(v))
        view.loadFinished.connect(lambda ok, v=view: self._load_finished(v, ok))

        self.stack.addWidget(view)
        idx = self.tabbar.addTab(icons.icon("globe", C["muted"], 16), "Nueva pestaña")
        self.tabbar.setTabData(idx, view)
        if not background:
            self.tabbar.setCurrentIndex(idx)
        if url == "newtab":
            self.show_newtab(view)
        elif url == "home":
            view.load(QUrl.fromUserInput(self.store.get("homepage")))
        elif url:
            view.load(QUrl.fromUserInput(url))
        if url == "newtab" and not background:
            self.omnibox.focus_and_select()
        return view

    def show_newtab(self, view=None) -> None:
        view = view or self.current_view()
        if view is None:
            return
        engine = SEARCH_ENGINES.get(self.store.get("search_engine"), SEARCH_ENGINES["DuckDuckGo"])
        view.setHtml(
            pages.newtab_html(engine, [] if self.private else self.store.top_sites(), self.ctx.blocked_total(), self.ctx.mode_label()),
            QUrl("eaglefox://newtab/"),
        )

    def close_tab(self, index: int) -> None:
        view = self.tabbar.tabData(index)
        if view is None:
            return
        if self.tabbar.count() == 1:
            self.close()
            return
        url = view.url().toString()
        if not self.private and url.startswith("http"):
            self.ctx.closed_tabs.append(url)
        self.tabbar.removeTab(index)
        self.stack.removeWidget(view)
        view.deleteLater()

    def reopen_closed_tab(self) -> None:
        if self.ctx.closed_tabs:
            self.new_tab(self.ctx.closed_tabs.pop())

    def _current_changed(self, index: int) -> None:
        view = self.tabbar.tabData(index) if index >= 0 else None
        if view is None:
            return
        self.stack.setCurrentWidget(view)
        self._refresh_chrome(view)
        if self._devtools_dock is not None and self._devtools_dock.isVisible():
            self._bind_devtools()

    # ================================================================ senales de las pestanas
    def _title_changed(self, view, title: str) -> None:
        i = self._index_of(view)
        if i < 0:
            return
        title = title or "Nueva pestaña"
        self.tabbar.setTabText(i, title)
        self.tabbar.setTabToolTip(i, title)
        if view is self.current_view():
            self.setWindowTitle(f"{title} — {APP_NAME}" + (" (Privada)" if self.private else ""))

    def _icon_changed(self, view, ic) -> None:
        i = self._index_of(view)
        if i >= 0:
            self.tabbar.setTabIcon(i, ic if not ic.isNull() else icons.icon("globe", C["muted"], 16))

    def _url_changed(self, view, url: QUrl) -> None:
        if view is self.current_view():
            self._refresh_chrome(view)

    def _load_started(self, view) -> None:
        view.loading = True
        view.blocked_count = 0
        if view is self.current_view():
            self._refresh_chrome(view)

    def _load_finished(self, view, ok: bool) -> None:
        view.loading = False
        url = view.url().toString()
        if ok and not self.private:
            self.store.add_history(url, view.title())
        if view is self.current_view():
            self._refresh_chrome(view)
            if not self.private:
                self._update_suggestions()

    def _refresh_chrome(self, view) -> None:
        url = view.url()
        self.omnibox.set_url(display_url(url), url.scheme() in ("https", "eaglefox", "data", "about"))
        self.omnibox.set_bookmarked(self.store.is_bookmarked(url.toString()))
        self.update_shield()
        self.btn_reload.setIcon(icons.icon("stop" if view.loading else "reload", C["text"], 20))
        self.btn_reload.setToolTip("Detener" if view.loading else "Recargar (F5)")
        hist = view.history()
        self.btn_back.setEnabled(hist.canGoBack())
        self.btn_fwd.setEnabled(hist.canGoForward())
        title = view.title() or "Nueva pestaña"
        self.setWindowTitle(f"{title} — {APP_NAME}" + (" (Privada)" if self.private else ""))

    def _update_suggestions(self) -> None:
        seen, items = set(), []
        for h in reversed(self.store.history[-400:]):
            for text in (h["url"], h["title"]):
                if text and text not in seen:
                    seen.add(text)
                    items.append(text)
        self.omnibox.set_suggestions(items[:300])

    # ================================================================ navegacion
    def navigate(self, text: str) -> None:
        engine = SEARCH_ENGINES.get(self.store.get("search_engine"), SEARCH_ENGINES["DuckDuckGo"])
        url = resolve_input(text, engine, bool(self.store.get("https_first", True)))
        if not url:
            return
        view = self.current_view() or self.new_tab(None)
        view.load(QUrl.fromUserInput(url))
        view.setFocus()

    def go_home(self) -> None:
        if self.store.get("startup") == "home":
            self.navigate(self.store.get("homepage"))
        else:
            self.show_newtab()

    def _cur_do(self, what: str) -> None:
        v = self.current_view()
        if v:
            (v.back if what == "back" else v.forward)()

    def _reload_or_stop(self) -> None:
        v = self.current_view()
        if v:
            v.stop() if v.loading else v.reload()

    # ================================================================ escudos
    def note_blocked(self, first_party: str) -> None:
        host = urlparse(first_party).hostname or ""
        for v in self.views():
            if host and v.url().host() == host:
                v.blocked_count += 1
                if v is self.current_view():
                    self.update_shield()
                return

    def note_navigation_blocked(self) -> None:
        self.update_shield()

    def update_shield(self) -> None:
        v = self.current_view()
        self.omnibox.set_shield(getattr(v, "blocked_count", 0) if v else 0, self.ctx.eagle.enabled(),
                                self.ctx.eagle.service_state())

    def _shield_menu(self) -> None:
        v = self.current_view()
        count = getattr(v, "blocked_count", 0) if v else 0
        m = QMenu(self)
        info = m.addAction(f"Eagle Claw ha bloqueado {count} elementos aquí")
        info.setEnabled(False)
        info2 = m.addAction(f"Total: {self.ctx.blocked_total()} amenazas y rastreadores")
        info2.setEnabled(False)
        state = self.ctx.eagle.service_state()
        svc = {"ok": "Servicio Eagle Claw: conectado",
               "down": "Servicio Eagle Claw: sin respuesta (solo lista local)",
               "local": "Servicio Eagle Claw: desactivado (solo lista local)"}[state]
        m.addAction(svc).setEnabled(False)
        m.addSeparator()
        enabled = self.ctx.eagle.enabled()
        toggle = m.addAction("Desactivar protección" if enabled else "Activar protección")
        toggle.triggered.connect(self._toggle_shields)
        m.addAction("Ajustes de Eagle Claw…").triggered.connect(lambda: self.open_settings(1))
        m.exec(self.omnibox.shield.mapToGlobal(self.omnibox.shield.rect().bottomLeft()))

    def _toggle_shields(self) -> None:
        self.store.set("eagleclaw_enabled", not self.ctx.eagle.enabled())
        self.store.flush()
        self.ctx.refresh_shields()
        if self.current_view():
            self.current_view().reload()

    def update_badges(self) -> None:
        kind, text = "", ""
        mode = self.store.get("proxy_mode")
        if self.private:
            kind, text = "private", "Privada"
        if mode == "tor":
            p = self.ctx.tor.progress
            kind, text = "tor", ("Tor" if p >= 100 else f"Tor {p}%") + (" · Privada" if self.private else "")
        elif mode == "doh":
            kind, text = "doh", "DNS Cloudflare" + (" · Privada" if self.private else "")
        elif mode == "warp":
            kind, text = "warp", "WARP VPN" + (" · Privada" if self.private else "")
        elif mode == "custom" and not self.private:
            kind, text = "proxy", "Proxy"
        elif mode == "custom":
            text += " · Proxy"
        self.badge_mode.setVisible(bool(text))
        self.badge_mode.setText(text)
        self.badge_mode.setProperty("kind", kind)
        self.badge_mode.style().unpolish(self.badge_mode)
        self.badge_mode.style().polish(self.badge_mode)

    def _tick(self) -> None:
        if self.store.get("proxy_mode") == "tor":
            self.update_badges()

    # ================================================================ marcadores / barra lateral
    def toggle_bookmark(self) -> None:
        v = self.current_view()
        if not v or self.private or not v.url().scheme().startswith("http"):
            return
        on = self.store.toggle_bookmark(v.url().toString(), v.title())
        self.store.flush()
        self.omnibox.set_bookmarked(on)
        self._fill_bookmarks()
        self.statusBar().showMessage("Marcador añadido" if on else "Marcador eliminado", 2500)

    def _build_sidebar(self) -> None:
        self.dock = QDockWidget("Barra lateral", self)
        self.dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        tabs = QTabWidget()
        tabs.setObjectName("sidetabs")
        self.side_tabs = tabs
        self.bm_list, self.hist_list, self.dl_list = QListWidget(), QListWidget(), QListWidget()
        tabs.addTab(self.bm_list, "Marcadores")
        tabs.addTab(self.hist_list, "Historial")
        tabs.addTab(self.dl_list, "Descargas")
        self.bm_list.itemActivated.connect(lambda it: self._open_item(it))
        self.hist_list.itemActivated.connect(lambda it: self._open_item(it))
        self.hist_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.hist_list.customContextMenuRequested.connect(self._hist_menu)
        self.bm_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.bm_list.customContextMenuRequested.connect(self._bm_menu_full)
        self.dl_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.dl_list.customContextMenuRequested.connect(self._dl_menu)
        self.dock.setWidget(tabs)
        self.dock.setMinimumWidth(280)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock)
        self.dock.hide()
        self.dock.visibilityChanged.connect(lambda vis: self.btn_side.setChecked(vis))

    def toggle_sidebar(self, tab: int | None = None) -> None:
        if tab is not None:
            self.side_tabs.setCurrentIndex(tab)
            self._fill_bookmarks()
            self._fill_history()
            self.dock.show()
            return
        if self.dock.isVisible():
            self.dock.hide()
        else:
            self._fill_bookmarks()
            self._fill_history()
            self.dock.show()

    def _fill_bookmarks(self) -> None:
        self.bm_list.clear()
        for b in self.store.bookmarks:
            it = QListWidgetItem(f"{b['title'][:60]}\n{b['url'][:70]}")
            it.setData(Qt.ItemDataRole.UserRole, b["url"])
            self.bm_list.addItem(it)

    def _fill_history(self) -> None:
        self.hist_list.clear()
        for h in reversed(self.store.history[-300:]):
            it = QListWidgetItem(f"{h['title'][:60]}\n{h['url'][:70]}")
            it.setData(Qt.ItemDataRole.UserRole, h["url"])
            self.hist_list.addItem(it)

    def _open_item(self, item: QListWidgetItem) -> None:
        self.navigate(item.data(Qt.ItemDataRole.UserRole))

    def _hist_menu(self, pos) -> None:
        from PyQt6.QtGui import QGuiApplication
        item = self.hist_list.itemAt(pos)
        if not item:
            return
        url = item.data(Qt.ItemDataRole.UserRole)
        if not url:
            return
        m = QMenu(self)
        a_open = m.addAction("Abrir aquí")
        a_new = m.addAction("Abrir en pestaña nueva")
        a_bg = m.addAction("Abrir en segundo plano")
        a_copy = m.addAction("Copiar enlace")
        m.addSeparator()
        a_del = m.addAction("Eliminar del historial")
        a_clear = m.addAction("Borrar todo el historial")
        chosen = m.exec(self.hist_list.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is a_open:
            self.navigate(url)
        elif chosen is a_new:
            self.new_tab(url)
        elif chosen is a_bg:
            self.new_tab(url, background=True)
        elif chosen is a_copy:
            QGuiApplication.clipboard().setText(url)
            self.statusBar().showMessage("Enlace copiado", 2500)
        elif chosen is a_del:
            self.store.history[:] = [h for h in self.store.history if h["url"] != url]
            self.store.flush()
            self._fill_history()
        elif chosen is a_clear:
            r = QMessageBox.question(self, APP_NAME, "¿Borrar todo el historial?")
            if r == QMessageBox.StandardButton.Yes:
                self.store.history.clear()
                self.store.flush()
                self._fill_history()

    def _bm_menu_full(self, pos) -> None:
        from PyQt6.QtGui import QGuiApplication
        item = self.bm_list.itemAt(pos)
        if not item:
            return
        url = item.data(Qt.ItemDataRole.UserRole)
        if not url:
            return
        m = QMenu(self)
        a_open = m.addAction("Abrir aquí")
        a_new = m.addAction("Abrir en pestaña nueva")
        a_bg = m.addAction("Abrir en segundo plano")
        a_copy = m.addAction("Copiar enlace")
        a_ren = m.addAction("Renombrar…")
        m.addSeparator()
        a_del = m.addAction("Eliminar marcador")
        a_clear = m.addAction("Borrar todos los marcadores")
        chosen = m.exec(self.bm_list.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is a_open:
            self.navigate(url)
        elif chosen is a_new:
            self.new_tab(url)
        elif chosen is a_bg:
            self.new_tab(url, background=True)
        elif chosen is a_copy:
            QGuiApplication.clipboard().setText(url)
            self.statusBar().showMessage("Enlace copiado", 2500)
        elif chosen is a_ren:
            for b in self.store.bookmarks:
                if b["url"] == url:
                    name, ok = QInputDialog.getText(self, "Renombrar marcador", "Nombre:", text=b["title"])
                    if ok and name.strip():
                        b["title"] = name.strip()
                        self.store.flush()
                        self._fill_bookmarks()
                    break
        elif chosen is a_del:
            self.store.remove_bookmark(url)
            self.store.flush()
            self._fill_bookmarks()
        elif chosen is a_clear:
            r = QMessageBox.question(self, APP_NAME, "¿Borrar todos los marcadores?")
            if r == QMessageBox.StandardButton.Yes:
                self.store.bookmarks.clear()
                self.store.flush()
                self._fill_bookmarks()
                self.omnibox.set_bookmarked(False)

    def _dl_menu(self, pos) -> None:
        from PyQt6.QtGui import QGuiApplication
        item = self.dl_list.itemAt(pos)
        if not item:
            return
        row = self.dl_list.itemWidget(item)
        dl = None
        if row is not None:
            dl = next((v for v in vars(row).values() if hasattr(v, "downloadFileName")), None)
        m = QMenu(self)
        if dl is None:
            m.addAction("No se pudo leer la descarga").setEnabled(False)
        else:
            folder = dl.downloadDirectory()
            path = str(Path(folder) / dl.downloadFileName())
            St = dl.state().__class__
            done = dl.state() == St.DownloadCompleted
            running = dl.state() == St.DownloadInProgress
            a_open = m.addAction("Abrir archivo")
            a_open.setEnabled(done)
            a_dir = m.addAction("Mostrar en la carpeta")
            a_copy = m.addAction("Copiar enlace de descarga")
            m.addSeparator()
            a_pause = a_resume = a_cancel = None
            if running:
                a_pause = m.addAction("Pausar")
                a_cancel = m.addAction("Cancelar descarga")
            elif not done and dl.isPaused():
                a_resume = m.addAction("Reanudar")
                a_cancel = m.addAction("Cancelar descarga")
            a_rm = m.addAction("Quitar de la lista")
            a_clear = m.addAction("Limpiar lista")
        chosen = m.exec(self.dl_list.mapToGlobal(pos))
        if chosen is None or dl is None:
            return
        if chosen is a_open:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif chosen is a_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        elif chosen is a_copy:
            QGuiApplication.clipboard().setText(dl.url().toString())
            self.statusBar().showMessage("Enlace copiado", 2500)
        elif a_pause is not None and chosen is a_pause:
            dl.pause()
        elif a_resume is not None and chosen is a_resume:
            dl.resume()
        elif a_cancel is not None and chosen is a_cancel:
            dl.cancel()
        elif chosen is a_rm:
            self.dl_list.takeItem(self.dl_list.row(item))
        elif chosen is a_clear:
            self.dl_list.clear()

    def _bm_menu(self, pos) -> None:
        it = self.bm_list.itemAt(pos)
        if not it:
            return
        m = QMenu(self)
        m.addAction("Abrir en pestaña nueva").triggered.connect(lambda: self.new_tab(it.data(Qt.ItemDataRole.UserRole)))
        m.addAction("Eliminar").triggered.connect(lambda: (self.store.remove_bookmark(it.data(Qt.ItemDataRole.UserRole)), self.store.flush(), self._fill_bookmarks()))
        m.exec(self.bm_list.mapToGlobal(pos))

    def add_download(self, dl) -> None:
        row = DownloadRow(dl)
        item = QListWidgetItem()
        item.setSizeHint(row.sizeHint())
        self.dl_list.insertItem(0, item)
        self.dl_list.setItemWidget(item, row)
        self.toggle_sidebar(2)

    # ================================================================ menus
    def _build_actions(self) -> None:
        def act(shortcut: str, slot, text: str = "") -> QAction:
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.triggered.connect(lambda _=False: slot())
            self.addAction(a)
            return a

        self.a_newtab = act("Ctrl+T", lambda: self.new_tab("newtab"), "Nueva pestaña")
        self.a_closetab = act("Ctrl+W", lambda: self.close_tab(self.tabbar.currentIndex()))
        self.a_reopen = act("Ctrl+Shift+T", self.reopen_closed_tab, "Reabrir pestaña cerrada")
        self.a_newwin = act("Ctrl+N", lambda: self.ctx_new_window(False), "Nueva ventana")
        self.a_private = act("Ctrl+Shift+N", lambda: self.ctx_new_window(True), "Nueva ventana privada")
        act("Ctrl+Shift+A", self.open_apk_downloader, "Descargador de APKs")
        self.a_focus = act("Ctrl+L", self.omnibox.focus_and_select)
        act("F6", self.omnibox.focus_and_select)
        act("Alt+D", self.omnibox.focus_and_select)
        act("F5", lambda: self.current_view() and self.current_view().reload())
        act("Ctrl+Shift+G", self.open_vector)
        act("Ctrl+Shift+X", lambda: self.open_local_page("tools", "archivos.html"))
        act("Ctrl+Shift+Y", lambda: self.open_local_page("tools", "editor.html"))
        act("Ctrl+Shift+M", self.open_vm)
        act("Ctrl+Alt+M", self.toggle_hiddenchat)
        act("Ctrl+Space", self.open_palette)
        act("Ctrl+Shift+F", self.open_iptv_suite)
        act("Ctrl+Shift+Q", lambda: self.open_local_page("tools", "recorder.html"), "Grabador OBS")
        act("Ctrl+Shift+C", lambda: self.open_local_page("tools", "calculadora.html"))
        act("Ctrl+Shift+K", self.toggle_vkeyboard)
        act("Ctrl+B", self.open_wordcraft)
        act("Ctrl+Shift+R", lambda: self.current_view() and self.current_view().triggerPageAction(QWebEnginePage.WebAction.ReloadAndBypassCache))
        act("Escape", self._escape)
        act("Alt+Left", lambda: self._cur_do("back"))
        act("Alt+Right", lambda: self._cur_do("forward"))
        act("Alt+Home", self.go_home)
        act("Ctrl+D", self.toggle_bookmark)
        act("Ctrl+F", self.findbar.open_bar)
        act("F12", self.toggle_devtools)
        act("Ctrl+`", self.toggle_terminal)
        act("Ctrl+O", self.open_terminal)
        act("Ctrl+Shift+I", self.toggle_devtools)
        act("Ctrl+U", self.view_source)
        act("Ctrl+Shift+D", self.download_video)
        act("Ctrl+Shift+E", self.translate_page)
        act("Ctrl+H", lambda: self.toggle_sidebar(1))
        act("Ctrl+Shift+O", lambda: self.toggle_sidebar(0))
        act("Ctrl+J", lambda: self.toggle_sidebar(2))
        act("Ctrl+Shift+L", self.kpxc_ui.fill)
        act("Ctrl+Shift+P", self.play_external)
        act("Ctrl++", lambda: self.zoom(+0.1))
        act("Ctrl+=", lambda: self.zoom(+0.1))
        act("Ctrl+-", lambda: self.zoom(-0.1))
        act("Ctrl+0", lambda: self.zoom(0))
        act("F11", self.toggle_fullscreen)
        act("Ctrl+,", lambda: self.open_settings(0))
        act("Ctrl+Tab", lambda: self._cycle(+1))
        act("Ctrl+Shift+Tab", lambda: self._cycle(-1))
        act("Ctrl+PgDown", lambda: self._cycle(+1))
        act("Ctrl+PgUp", lambda: self._cycle(-1))
        for n in range(1, 10):
            act(f"Ctrl+{n}", lambda n=n: self._goto_tab(n))

    def _escape(self) -> None:
        # chat oculto: Esc lo cierra y borra
        d = getattr(self, "_hchat", None)
        if d is not None and d.isVisible():
            self.toggle_hiddenchat()
            return
        if self.findbar.isVisible():
            self.findbar.close_bar()
        elif self.current_view():
            self.current_view().stop()

    def _cycle(self, step: int) -> None:
        n = self.tabbar.count()
        if n:
            self.tabbar.setCurrentIndex((self.tabbar.currentIndex() + step) % n)

    def _goto_tab(self, n: int) -> None:
        idx = self.tabbar.count() - 1 if n == 9 else n - 1
        if 0 <= idx < self.tabbar.count():
            self.tabbar.setCurrentIndex(idx)

    def ctx_new_window(self, private: bool) -> None:
        w = BrowserWindow(self.ctx, private=private)
        w.new_tab("newtab")
        w.show()

    def open_apk_downloader(self) -> None:
        window = self._apk_downloader_window
        if window is not None:
            try:
                window.showNormal()
                window.raise_()
                window.activateWindow()
                return
            except RuntimeError:
                self._apk_downloader_window = None

        try:
            import apk_downloader
        except ImportError as error:
            QMessageBox.critical(
                self,
                "Descargador no disponible",
                f"No se pudo cargar el descargador de APKs:\n{error}",
            )
            return

        window = apk_downloader.EagleFoxAPKDownloader()
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        window.destroyed.connect(self._apk_downloader_destroyed)
        self._apk_downloader_window = window
        window.show()

    def _apk_downloader_destroyed(self, *_args) -> None:
        self._apk_downloader_window = None
        if self._apk_downloader_close_pending:
            self._apk_downloader_close_pending = False
            QTimer.singleShot(0, self.close)

    def _close_apk_downloader(self) -> bool:
        window = self._apk_downloader_window
        if window is None:
            return True
        try:
            if window.close():
                return True
        except RuntimeError:
            self._apk_downloader_window = None
            return True
        self._apk_downloader_close_pending = True
        return False

    def open_radio(self) -> None:
        window = getattr(self, "_radio_player_window", None)
        if window is not None:
            try:
                window.showNormal()
                window.raise_()
                window.activateWindow()
                return
            except RuntimeError:
                self._radio_player_window = None

        try:
            import radio_player
        except ImportError as error:
            QMessageBox.critical(
                self,
                "Radio no disponible",
                f"No se pudo cargar el reproductor de radio:\n{error}",
            )
            return

        window = radio_player.RadioPlayerWindow(self)
        window.destroyed.connect(
            lambda *_args: setattr(self, "_radio_player_window", None)
        )
        self._radio_player_window = window
        window.show()

    def open_music(self) -> None:
        window = getattr(self, "_music_player_window", None)
        if window is not None:
            try:
                window.showNormal()
                window.raise_()
                window.activateWindow()
                return
            except RuntimeError:
                self._music_player_window = None

        try:
            import music_player
        except ImportError as error:
            QMessageBox.critical(
                self,
                "Música no disponible",
                f"No se pudo cargar el reproductor de música:\n{error}",
            )
            return

        window = music_player.MusicPlayerWindow(self)
        window.destroyed.connect(
            lambda *_args: setattr(self, "_music_player_window", None)
        )
        self._music_player_window = window
        window.show()

    def play_external(self) -> None:
        v = self.current_view()
        if not v or not extplayer.play(v.url().toString()):
            self.statusBar().showMessage("Instala mpv y yt-dlp, y abre la página de un video de TikTok.", 6000)

    def set_skin(self, tema: str) -> None:
        import theme
        cfg = Path.home() / ".config" / "eaglefox" / "tema.txt"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(tema.strip().lower(), encoding="utf-8")
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.stylesheet(data_dir() / "assets"))
        for w in self.ctx.windows:
            for v in w.views():
                if v.url().scheme() == "eaglefox" and v.url().host() == "newtab":
                    w.show_newtab(v)
        for attr in ("_skins_float_window", "_control_center_window"):
            w_fl = getattr(self, attr, None)
            if w_fl is not None:
                try:
                    w_fl.style().unpolish(w_fl)
                    w_fl.style().polish(w_fl)
                    w_fl.update()
                except RuntimeError:
                    pass
        self.statusBar().showMessage(f"Skin aplicado: {tema.capitalize()}", 4000)

    def open_skin_selector(self) -> None:
        import skins
        actual = skins.obtener_tema_actual()
        temas = [t.capitalize() for t in skins.TEMAS_DISPONIBLES]
        idx = skins.TEMAS_DISPONIBLES.index(actual) if actual in skins.TEMAS_DISPONIBLES else 0
        elegido, ok = QInputDialog.getItem(self, "Skins de EAGLE FOX", "Selecciona un tema:", temas, idx, False)
        if ok and elegido:
            self.set_skin(elegido.lower())

    def open_skins_window(self) -> None:
        win = getattr(self, "_skins_float_window", None)
        if win is not None:
            try:
                win.showNormal(); win.raise_(); win.activateWindow()
                if hasattr(win, "_refrescar_lista"): win._refrescar_lista()
                return
            except RuntimeError:
                self._skins_float_window = None

        import skins
        dlg = QDialog(self)
        dlg.setWindowTitle("EAGLE FOX — Selector de Skins")
        dlg.resize(350, 480)
        dlg.setModal(False)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        titulo = QLabel("🎨 TEMAS VISUALES DE EAGLE FOX")
        titulo.setStyleSheet("font-weight: 700; font-size: 13px;")
        lay.addWidget(titulo)
        filtro = QLineEdit()
        filtro.setPlaceholderText("Filtrar skin...")
        lay.addWidget(filtro)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        cont = QWidget()
        cont.setStyleSheet("background: transparent;")
        grid = QGridLayout(cont)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setSpacing(6)
        scroll.setWidget(cont)
        lay.addWidget(scroll)

        def refrescar_lista(texto: str = "") -> None:
            while grid.count():
                item = grid.takeAt(0)
                if item.widget(): item.widget().deleteLater()
            actual = skins.obtener_tema_actual()
            q = texto.strip().lower()
            filtrados = [t for t in skins.TEMAS_DISPONIBLES if q in t.lower()]
            for idx, t in enumerate(filtrados):
                es_activo = (t == actual)
                btn = QPushButton(("✓ " if es_activo else "   ") + t.replace("_", " ").title())
                btn.setProperty("activo", "true" if es_activo else "false")
                btn.clicked.connect(lambda _=False, tm=t: (self.set_skin(tm), refrescar_lista(filtro.text())))
                grid.addWidget(btn, idx // 2, idx % 2)
            grid.setRowStretch((len(filtrados) // 2) + 1, 1)

        dlg._refrescar_lista = refrescar_lista
        filtro.textChanged.connect(refrescar_lista)
        refrescar_lista()
        self._skins_float_window = dlg
        dlg.show()

    def _main_menu(self) -> None:
        win = getattr(self, "_control_center_window", None)
        if win is not None:
            try:
                win.showNormal(); win.raise_(); win.activateWindow()
                return
            except RuntimeError:
                self._control_center_window = None

        dlg = QDialog(self)
        dlg.setWindowTitle("EAGLE FOX — Centro de Control")
        dlg.resize(390, 560)
        dlg.setModal(False)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        top_bar = QHBoxLayout()
        btn_skins = QPushButton("🎨 Skins / Temas (Flotante)")
        btn_skins.setObjectName("btnDestacado")
        btn_skins.clicked.connect(self.open_skins_window)
        top_bar.addWidget(btn_skins)
        btn_cfg = QPushButton("⚙ Configuración")
        btn_cfg.clicked.connect(lambda: self.open_settings(0))
        top_bar.addWidget(btn_cfg)
        lay.addLayout(top_bar)

        zoom_bar = QHBoxLayout()
        lbl_z = QLabel(f"Zoom: {int((self.current_view().zoomFactor() if self.current_view() else 1) * 100)}%")
        b_menos, b_reset, b_mas = QPushButton("−"), QPushButton("100%"), QPushButton("+")
        for b in (b_menos, b_reset, b_mas): b.setFixedWidth(48)
        b_menos.clicked.connect(lambda: (self.zoom(-0.1), lbl_z.setText(f"Zoom: {int(self.current_view().zoomFactor()*100)}%")))
        b_reset.clicked.connect(lambda: (self.zoom(0), lbl_z.setText("Zoom: 100%")))
        b_mas.clicked.connect(lambda: (self.zoom(+0.1), lbl_z.setText(f"Zoom: {int(self.current_view().zoomFactor()*100)}%")))
        zoom_bar.addWidget(lbl_z); zoom_bar.addStretch()
        zoom_bar.addWidget(b_menos); zoom_bar.addWidget(b_reset); zoom_bar.addWidget(b_mas)
        lay.addLayout(zoom_bar)

        filtro = QLineEdit()
        filtro.setPlaceholderText("Buscar herramienta...")
        lay.addWidget(filtro)

        acciones = [
            ("Nueva pestaña", lambda: self.new_tab("newtab")),
            ("Nueva ventana", lambda: self.ctx_new_window(False)),
            ("Ventana privada", lambda: self.ctx_new_window(True)),
            ("Marcadores", lambda: self.toggle_sidebar(0)),
            ("Historial", lambda: self.toggle_sidebar(1)),
            ("Descargas", lambda: self.toggle_sidebar(2)),
            ("APK Downloader", self.open_apk_downloader),
            ("Radio en vivo", self.open_radio),
            ("Música Desk", self.open_music),
            ("IPTV (M3U)", self.open_iptv_suite),
            ("Grabador OBS", lambda: self.open_local_page_float("tools", "recorder.html", "Grabador OBS", (900, 650))),
            ("WordCraft", lambda: self.open_local_page_float("office", "index.html", "WordCraft", (1200, 800))),
            ("Editor de texto", lambda: self.open_local_page_float("tools", "editor.html", "Editor de texto", (1000, 700))),
            ("Editor SVG", lambda: self.open_local_page_float("svgedit", "index.html", "Editor SVG", (1100, 750))),
            ("Descompresor 7-Zip", lambda: self.open_local_page_float("tools", "archivos.html", "Descompresor 7-Zip", (900, 650))),
            ("Calculadora", lambda: self.open_local_page_float("tools", "calculadora.html", "Calculadora", (380, 600))),
            ("Teclado virtual", self.toggle_vkeyboard_float),
            ("Terminal", self.toggle_terminal_float),
            ("Sniffer de red", lambda: self.sniffer_btn.click()),
            ("Games", lambda: self.retro_btn.abrir()),
            ("DevTools (F12)", self.toggle_devtools),
            ("Descargar video…", lambda: self.download_video()),
            ("Guardar como PDF…", self.save_pdf),
            ("Buscar en página", self.findbar.open_bar),
            ("Traducir al español", self.translate_page),
            ("Ver original", self.untranslate_page),
            ("Código fuente", self.view_source),
            ("Complementos", lambda: self.open_settings(3)),
            ("Paleta de comandos", self.open_palette),
            ("Pantalla completa", self.toggle_fullscreen),
        ]
        if sys.platform.startswith("linux"):
            acciones.insert(11, ("Máquina virtual QEMU", self.open_vm))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        cont = QWidget()
        cont.setStyleSheet("background: transparent;")
        grid = QGridLayout(cont)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setSpacing(6)
        scroll.setWidget(cont)
        lay.addWidget(scroll)

        def poblar(texto: str = "") -> None:
            while grid.count():
                item = grid.takeAt(0)
                if item.widget(): item.widget().deleteLater()
            q = texto.strip().lower()
            visibles = [(n, f) for n, f in acciones if q in n.lower()]
            for idx, (nom, fn) in enumerate(visibles):
                btn = QPushButton(nom)
                btn.clicked.connect(fn)
                grid.addWidget(btn, idx // 2, idx % 2)
            grid.setRowStretch((len(visibles) // 2) + 1, 1)

        filtro.textChanged.connect(poblar)
        poblar()
        self._control_center_window = dlg
        dlg.show()

    def _extensions_menu(self) -> None:
        m = QMenu(self)
        hub = self.ctx.hub
        entries = hub.entries() if not self.private else []
        if not hub.supported:
            m.addAction("Extensiones no disponibles (se necesita PyQt6 6.10+)").setEnabled(False)
        elif self.private:
            m.addAction("Las extensiones no están en ventanas privadas").setEnabled(False)
        elif not entries:
            m.addAction("No hay extensiones instaladas").setEnabled(False)
        for e in entries:
            a = m.addAction(("✓ " if e["enabled"] else "   ") + e["name"])
            popup = e["popup"]
            if popup is not None and e["enabled"]:
                a.triggered.connect(lambda _=False, url=popup: self._show_extension_popup(url))
            else:
                a.triggered.connect(lambda _=False, en=e: hub.set_enabled(en, not en["enabled"]))
        m.addSeparator()
        m.addAction("Tienda de complementos…").triggered.connect(self.open_store)
        m.addAction("Administrar complementos…").triggered.connect(lambda: self.open_settings(3))
        m.exec(self.btn_ext.mapToGlobal(self.btn_ext.rect().bottomLeft()))

    def open_store(self) -> None:
        from addon_store_dialog import AddonStoreDialog
        AddonStoreDialog(self.ctx, self).exec()

    def _show_extension_popup(self, url) -> None:
        dlg = QDialog(self, Qt.WindowType.Popup)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        view = QWebEngineView(dlg)
        view.setPage(QWebEnginePage(self.ctx.profile, view))
        view.load(url if isinstance(url, QUrl) else QUrl(str(url)))
        lay.addWidget(view)
        dlg.resize(380, 520)
        dlg.move(self.btn_ext.mapToGlobal(self.btn_ext.rect().bottomLeft()))
        dlg.show()

    def open_settings(self, page: int = 0) -> None:
        dlg = SettingsDialog(self.ctx, self)
        dlg.nav.setCurrentRow(page)
        dlg.exec()
        self.update_badges()
        self.update_shield()

    # ================================================================ herramientas
    def zoom(self, delta: float) -> None:
        v = self.current_view()
        if not v:
            return
        z = int(self.store.get("default_zoom", 100)) / 100 if delta == 0 else v.zoomFactor() + delta
        v.setZoomFactor(max(0.25, min(5.0, z)))
        self.statusBar().showMessage(f"Zoom {int(v.zoomFactor() * 100)} %", 1500)

    def _find(self, text: str, backwards: bool) -> None:
        v = self.current_view()
        if not v:
            return
        flags = QWebEnginePage.FindFlag.FindBackward if backwards else QWebEnginePage.FindFlag(0)
        v.findText(text, flags)

    _TR_COLLECT_JS = r"""
(function(){
  if (window.__efNodes) {
    for (var k = 0; k < window.__efNodes.length; k++) {
      try { window.__efNodes[k].nodeValue = window.__efOrig[k]; } catch (e) {}
    }
  }
  var skip = {SCRIPT:1,STYLE:1,NOSCRIPT:1,CODE:1,PRE:1,TEXTAREA:1,IFRAME:1,SVG:1,MATH:1};
  var w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
  var nodes = [], orig = [], n;
  while ((n = w.nextNode())) {
    var p = n.parentElement;
    if (!p || skip[p.tagName] || p.isContentEditable || p.closest('[translate=no],.notranslate')) continue;
    var t = n.nodeValue;
    if (!t || t.trim().length < 2 || !/[A-Za-z\u00C0-\u024F]/.test(t)) continue;
    nodes.push(n); orig.push(t);
    if (nodes.length >= 2500) break;
  }
  window.__efNodes = nodes; window.__efOrig = orig;
  return orig;
})()
"""

    def translate_page(self) -> None:
        v = self.current_view()
        if not v or v.url().scheme() not in ("http", "https"):
            self.statusBar().showMessage("Abre una página web para traducirla.", 4000)
            return
        v._translated = True
        self.statusBar().showMessage("Traduciendo al español…", 4000)
        v.page().runJavaScript(self._TR_COLLECT_JS, lambda res, vv=v: self._tr_start(vv, res or []))

    def _tr_start(self, view, texts) -> None:
        from PyQt6.QtNetwork import QNetworkAccessManager
        if not texts:
            self.statusBar().showMessage("No encontré texto para traducir.", 4000)
            return
        if getattr(self, "_nam", None) is None:
            self._nam = QNetworkAccessManager(self)
        uniq: dict = {}
        for i, t in enumerate(texts):
            uniq.setdefault(t.strip(), []).append(i)
        state = {"view": view, "q": list(uniq.items()), "active": 0, "done": 0,
                 "total": len(uniq), "fail": 0, "pending": []}
        self._tr_state = state
        for _ in range(5):
            self._tr_next(state)

    def _tr_next(self, state) -> None:
        from PyQt6.QtCore import QByteArray
        from PyQt6.QtNetwork import QNetworkRequest
        if state is not getattr(self, "_tr_state", None):
            return
        if not state["q"]:
            if state["active"] == 0:
                self._tr_flush(state)
                msg = f"Traducción lista ({state['total']} textos)"
                if state["fail"]:
                    msg += f", {state['fail']} fallaron"
                self.statusBar().showMessage(msg, 6000)
            return
        text, idxs = state["q"].pop(0)
        state["active"] += 1
        req = QNetworkRequest(QUrl("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=es&dt=t"))
        req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/x-www-form-urlencoded")
        body = QByteArray(b"q=")
        body.append(QUrl.toPercentEncoding(text[:4500]))
        reply = self._nam.post(req, body)
        reply.finished.connect(lambda r=reply, ix=idxs: self._tr_done(state, r, ix))

    def _tr_done(self, state, reply, idxs) -> None:
        import json
        from PyQt6.QtNetwork import QNetworkReply
        state["active"] -= 1
        state["done"] += 1
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                data = json.loads(bytes(reply.readAll()).decode("utf-8"))
                tr = "".join(seg[0] for seg in data[0] if seg and seg[0])
                for i in idxs:
                    state["pending"].append((i, tr))
            else:
                state["fail"] += 1
        except Exception:
            state["fail"] += 1
        finally:
            reply.deleteLater()
        if len(state["pending"]) >= 30:
            self._tr_flush(state)
        if state["done"] % 10 == 0:
            self.statusBar().showMessage(f"Traduciendo… {state['done']}/{state['total']}", 2000)
        self._tr_next(state)

    def _tr_flush(self, state) -> None:
        import json
        items, state["pending"] = state["pending"], []
        view = state["view"]
        if not items:
            return
        js = (r"(function(a){var N=window.__efNodes,O=window.__efOrig;if(!N)return;"
              r"a.forEach(function(x){var n=N[x[0]];if(!n)return;var o=O[x[0]];"
              r"var l=o.match(/^\s*/)[0],t=o.match(/\s*$/)[0];n.nodeValue=l+x[1]+t;});})("
              + json.dumps(items) + ")")
        try:
            view.page().runJavaScript(js)
        except RuntimeError:
            pass

    def untranslate_page(self) -> None:
        self._tr_state = None
        v = self.current_view()
        if not v:
            return
        v._translated = False
        v.page().runJavaScript(
            "(function(){var N=window.__efNodes,O=window.__efOrig;if(!N)return false;"
            "for(var i=0;i<N.length;i++){try{N[i].nodeValue=O[i];}catch(e){}}return true;})()",
            lambda ok: self.statusBar().showMessage("Texto original restaurado." if ok else "Esta página no está traducida.", 3000),
        )

    def download_video(self, url: str = "") -> None:
        from ytdl import YtDlpDialog
        if not url:
            v = self.current_view()
            url = v.url().toString() if v and v.url().scheme() in ("http", "https") else ""
        dlg = YtDlpDialog(self.ctx, url, self)
        dlg.show()

    def view_source(self) -> None:
        v = self.current_view()
        if v and v.url().scheme() in ("http", "https"):
            self.new_tab("view-source:" + v.url().toString())

    def save_pdf(self) -> None:
        v = self.current_view()
        if not v:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Guardar como PDF", str(self.ctx.default_download_dir() / "pagina.pdf"), "PDF (*.pdf)")
        if path:
            v.page().printToPdf(path)
            self.statusBar().showMessage("PDF guardado", 3000)

    def toggle_devtools(self) -> None:
        if self._devtools_dock is None:
            self._devtools_view = QWebEngineView()
            self._devtools_dock = QDockWidget("Herramientas de desarrollo", self)
            self._devtools_dock.setWidget(self._devtools_view)
            self._devtools_dock.setMinimumHeight(260)
            self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self._devtools_dock)
            self._devtools_dock.hide()
        if self._devtools_dock.isVisible():
            self._devtools_dock.hide()
        else:
            self._devtools_dock.show()
            self._bind_devtools()

    def _bind_devtools(self) -> None:
        v = self.current_view()
        if v is None or self._devtools_view is None:
            return
        dev = QWebEnginePage(v.page().profile(), self._devtools_view)
        v.page().setDevToolsPage(dev)
        old = self._devtools_view.page()
        self._devtools_view.setPage(dev)
        from PyQt6 import sip
        if old is not None and old is not dev and not sip.isdeleted(old):
            old.deleteLater()

    def open_wordcraft(self) -> None:
        folder = app_dir() / "office"
        if not (folder / "index.html").exists():
            self.statusBar().showMessage("Falta la carpeta office (index.html).", 6000)
            return
        port = localsite.serve(folder)
        for i, v in enumerate(self.views()):
            if v.url().host() == "127.0.0.1" and v.url().port() == port:
                self.tabbar.setCurrentIndex(i)
                return
        self.new_tab(f"http://127.0.0.1:{port}/index.html")

    def _is_obs_recorder_page(self, page) -> bool:
        url = page.url()
        port = localsite._servers.get(str(app_dir() / "tools"))
        return bool(
            port
            and url.scheme() == "http"
            and url.host() == "127.0.0.1"
            and url.port() == port
            and url.path() == "/recorder.html"
        )

    def handle_obs_recorder_message(self, page, payload_text: str) -> None:
        if not self._is_obs_recorder_page(page) or len(payload_text) > 8192:
            return
        import json

        try:
            request = json.loads(payload_text)
        except (TypeError, ValueError):
            return
        if not isinstance(request, dict):
            return
        request_id = request.get("id")
        if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
            return
        if len(str(request_id)) > 80:
            return
        action = request.get("action")
        if not isinstance(action, str):
            return
        if action not in {"connect", "disconnect", "start", "stop", "pause", "resume", "status"}:
            self._deliver_obs_result(
                page, request_id, {"ok": False, "error": "Acción de OBS no reconocida."}
            )
            return
        password = request.get("password", "") if action == "connect" else ""
        if not isinstance(password, str) or len(password) > 512:
            self._deliver_obs_result(
                page, request_id, {"ok": False, "error": "La contraseña de OBS no es válida."}
            )
            return
        try:
            future = self._obs_executor.submit(self._obs_bridge.execute, action, password)
        except RuntimeError:
            self._deliver_obs_result(
                page, request_id, {"ok": False, "error": "El control de OBS ya está cerrado."}
            )
            return
        future.add_done_callback(
            lambda result, target=page, rid=request_id: self._emit_obs_result(target, rid, result)
        )

    def _emit_obs_result(self, page, request_id, future) -> None:
        try:
            result = future.result()
        except Exception:
            result = {
                "ok": False,
                "connected": False,
                "error": "Error interno al comunicarse con OBS.",
            }
        try:
            self.obs_result.emit(page, request_id, result)
        except RuntimeError:
            pass

    def _deliver_obs_result(self, page, request_id, result) -> None:
        if not self._is_obs_recorder_page(page):
            return
        import json

        script = "window.efObsResponse&&window.efObsResponse(%s,%s);" % (
            json.dumps(str(request_id)),
            json.dumps(result, ensure_ascii=False),
        )
        try:
            page.runJavaScript(script)
        except RuntimeError:
            pass

    def open_local_page(self, folder: str, page: str) -> None:
        base = app_dir() / folder
        if not (base / page).exists():
            self.statusBar().showMessage(f"Falta {folder}/{page}.", 6000)
            return
        port = localsite.serve(base)
        for i, v in enumerate(self.views()):
            u = v.url()
            if u.host() == "127.0.0.1" and u.port() == port and u.path().endswith(page):
                self.tabbar.setCurrentIndex(i)
                return
        self.new_tab(f"http://127.0.0.1:{port}/{page}")

    def open_local_page_float(self, folder: str, page: str, title: str, size=(900, 650)) -> None:
        from PyQt6.QtCore import QUrl
        from PyQt6.QtWebEngineCore import QWebEnginePage
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWidgets import QVBoxLayout, QWidget

        base = app_dir() / folder
        if not (base / page).exists():
            self.statusBar().showMessage(f"Falta {folder}/{page}.", 6000)
            return
        wins = self.__dict__.setdefault("_float_pages", {})
        key = f"{folder}/{page}"
        win = wins.get(key)
        if win is not None:
            try:
                win.showNormal()
                win.raise_()
                win.activateWindow()
                return
            except RuntimeError:
                wins.pop(key, None)

        port = localsite.serve(base)
        win = QWidget(None)
        win.setWindowTitle(f"{title} — EAGLE FOX 2")
        win.resize(*size)
        win.setStyleSheet("background:#0b0f17; color:#e5e7eb;")
        lay = QVBoxLayout(win)
        lay.setContentsMargins(0, 0, 0, 0)
        view = QWebEngineView(win)
        cur = self.current_view()
        if cur is not None:
            # mismo perfil que las pestañas (descargas, bloqueador, etc.)
            view.setPage(QWebEnginePage(cur.page().profile(), view))
        lay.addWidget(view)
        view.load(QUrl(f"http://127.0.0.1:{port}/{page}"))
        win.destroyed.connect(lambda *_a, k=key: wins.pop(k, None))
        wins[key] = win
        win.show()

    def _show_dock_floating(self, d, size) -> None:
        from PyQt6.QtWidgets import QDockWidget
        if not d.isFloating():
            d.setFeatures(d.features() | QDockWidget.DockWidgetFeature.DockWidgetFloatable)
            d.setFloating(True)
            d.resize(*size)
            g = self.geometry()
            d.move(g.center().x() - size[0] // 2, g.center().y() - size[1] // 2)
        d.show()
        d.raise_()
        d.activateWindow()

    def toggle_terminal_float(self) -> None:
        d = self.terminal_dock
        if d is None:
            return
        if d.isVisible():
            d.hide()
            return
        self._show_dock_floating(d, (900, 520))
        try:
            d._view.setFocus()
        except Exception:
            pass

    def toggle_vkeyboard_float(self) -> None:
        d = self.vkeyboard
        if d.isVisible():
            d.hide()
            return
        self._show_dock_floating(d, (900, 300))

    def _retroarch_native_cmd(self):
        import os
        import shutil
        import subprocess
        import sys

        found = shutil.which("retroarch")
        if found:
            return [found]
        if sys.platform.startswith("win"):
            roots = [os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.environ.get("LOCALAPPDATA", ""), "C:\\"]
            for root in roots:
                for sub in ("RetroArch-Win64", "RetroArch", "RetroArch-Win32"):
                    exe = os.path.join(root, sub, "retroarch.exe")
                    if root and os.path.isfile(exe):
                        return [exe]
            return None
        flatpak = shutil.which("flatpak")
        if flatpak:
            try:
                r = subprocess.run([flatpak, "info", "org.libretro.RetroArch"],
                                   capture_output=True, timeout=8)
                if r.returncode == 0:
                    return [flatpak, "run", "org.libretro.RetroArch"]
            except Exception:
                pass
        return None

    def open_retroarch_native(self) -> None:
        import os
        import subprocess

        cmd = self._retroarch_native_cmd()
        if cmd is None:
            self.statusBar().showMessage("RetroArch de PC no encontrado.", 6000)
            return
        env = dict(os.environ)
        for k in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH",
                  "QT_QPA_PLATFORM_PLUGIN_PATH", "PYTHONPATH"):
            env.pop(k, None)
        try:
            subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            self.statusBar().showMessage("Abriendo RetroArch…", 4000)
        except Exception as e:
            self.statusBar().showMessage(f"No se pudo abrir RetroArch: {e}", 8000)

    def toggle_vkeyboard(self) -> None:
        d = self.vkeyboard
        if d.isVisible():
            d.hide()
        else:
            d.show()
            self.resizeDocks([d], [260], Qt.Orientation.Vertical)

    def _palette_entries(self) -> list:
        E = []

        def add(name, cat, fn):
            if fn is not None:
                E.append((name, cat, fn))

        def tool(page):
            return lambda: self.open_local_page("tools", page)

        add("Nueva pestaña", "Navegador", lambda: self.new_tab("newtab"))
        add("Marcadores", "Navegador", lambda: self.toggle_sidebar(0))
        add("Historial", "Navegador", lambda: self.toggle_sidebar(1))
        add("Descargas", "Navegador", lambda: self.toggle_sidebar(2))
        add("Configuración", "Navegador", lambda: self.open_settings(0))
        add("Cambiar Skin / Tema…", "Apariencia", self.open_skin_selector)
        import skins
        for t in skins.TEMAS_DISPONIBLES:
            add(f"Skin: {t.capitalize()}", "Apariencia", lambda tm=t: self.set_skin(tm))
        add("Radio", "Multimedia", self.open_radio)
        add("Música (YTM / Spotify / SoundCloud)", "Multimedia", self.open_music)
        add("WordCraft (texto)", "Ofimática", self.open_wordcraft)
        add("OnlyOffice web", "Ofimática", getattr(self, "open_office", None))
        add("Editor de texto", "Utilidad", tool("editor.html"))
        add("Calculadora", "Utilidad", tool("calculadora.html"))
        add("Descompresor 7-Zip", "Archivos", tool("archivos.html"))
        add("SVG-edit (vectorial)", "Diseño", self.open_vector)
        if getattr(self, "terminal_dock", None) is not None:
            add("Terminal", "Sistema", self.toggle_terminal)
        add("Teclado virtual", "Sistema", getattr(self, "toggle_vkeyboard", None))
        if sys.platform.startswith("linux"):
            add("Máquina virtual (QEMU)", "Virtualización", self.open_vm)
        return E

    def open_palette(self) -> None:
        if getattr(self, "_palette", None) is None:
            self._palette = command_palette.CommandPalette(self, self._palette_entries)
        self._palette.show_centered()


    def open_iptv_suite(self) -> None:
        from PyQt6.QtCore import Qt, QUrl
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget
        import iptv_suite

        win = getattr(self, "_iptv_float_win", None)
        if win is not None and win.isVisible():
            win.raise_()
            win.activateWindow()
            return

        win = QWidget(None)
        win.setWindowTitle("IPTV Merge + Simple Client — EAGLE FOX 2")
        win.resize(1060, 650)
        win.setStyleSheet("background:#0b0f17; color:#e5e7eb;")

        lay = QVBoxLayout(win)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Barra mini para fijar "Siempre encima"
        bar = QWidget(win)
        bar.setStyleSheet("background:#090d16; border-bottom:1px solid #1f2937;")
        blay = QHBoxLayout(bar)
        blay.setContentsMargins(8, 4, 8, 4)
        blay.addStretch()

        btn_top = QPushButton("📌 Siempre encima: OFF", bar)
        btn_top.setCheckable(True)
        btn_top.setStyleSheet("background:#1f2937; color:#e5e7eb; border:1px solid #374151; border-radius:5px; padding:3px 10px; font-size:12px;")

        def _toggle_top(checked: bool):
            win.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
            win.show()
            btn_top.setText("📌 Siempre encima: ON" if checked else "📌 Siempre encima: OFF")
            btn_top.setStyleSheet(
                "background:#0284c7; color:#fff; border:1px solid #0369a1; border-radius:5px; padding:3px 10px; font-size:12px; font-weight:bold;"
                if checked else
                "background:#1f2937; color:#e5e7eb; border:1px solid #374151; border-radius:5px; padding:3px 10px; font-size:12px;"
            )

        btn_top.toggled.connect(_toggle_top)
        blay.addWidget(btn_top)
        lay.addWidget(bar)

        view = QWebEngineView(win)
        view.setUrl(QUrl(iptv_suite.get_ui_url()))
        lay.addWidget(view, 1)

        def _on_close(ev):
            view.setUrl(QUrl("about:blank"))
            view.deleteLater()
            self._iptv_float_win = None
            ev.accept()

        win.closeEvent = _on_close
        self._iptv_float_win = win
        win.show()

    def toggle_hiddenchat(self) -> None:
        from PyQt6.QtCore import Qt, QTimer, QUrl
        from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWidgets import QDockWidget, QWidget

        d = getattr(self, "_hchat", None)
        if d is not None and d.isVisible():
            d.hide()
            d.widget().setUrl(QUrl("about:blank"))
            return
        base = app_dir() / "tools"
        if not (base / "chat_oculto.html").exists():
            self.statusBar().showMessage("Falta tools/chat_oculto.html.", 6000)
            return
        port = localsite.serve(base)
        if d is None:
            d = QDockWidget(self)
            d.setTitleBarWidget(QWidget())
            d.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea)
            view = QWebEngineView(d)
            self._hchat_profile = QWebEngineProfile(self)
            owner = self

            class _HPage(QWebEnginePage):
                def javaScriptConsoleMessage(self, level, message, line, source):
                    if message == "EFCHAT:hide":
                        QTimer.singleShot(0, owner.toggle_hiddenchat)

            view.setPage(_HPage(self._hchat_profile, view))
            d.setWidget(view)
            d.setMinimumWidth(300)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, d)
            self._hchat = d
        d.widget().setUrl(QUrl(f"http://127.0.0.1:{port}/chat_oculto.html"))
        d.show()
        d.widget().setFocus()

    def open_vm(self) -> None:
        vmlauncher.start(self)

    def open_vector(self) -> None:
        folder = app_dir() / "svgedit"
        if not (folder / "index.html").exists():
            self.statusBar().showMessage("Falta la carpeta svgedit (index.html).", 6000)
            return
        port = localsite.serve(folder)
        url = f"http://127.0.0.1:{port}/index.html"
        for i, v in enumerate(self.views()):
            if v.url().host() == "127.0.0.1" and v.url().port() == port:
                self.tabbar.setCurrentIndex(i)
                return
        self.new_tab(url)

    def open_terminal(self) -> None:
        d = self.terminal_dock
        if d is None:
            return
        d.show()
        d.raise_()
        d._view.setFocus()
        QTimer.singleShot(150, lambda: d._run("focusT()"))

    def toggle_terminal(self) -> None:
        d = self.terminal_dock
        if d is None:
            return
        d.hide() if d.isVisible() else d.show()

    def toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def set_html_fullscreen(self, on: bool) -> None:
        self._html_fs = on
        for w in (self.tabstrip, self.toolbar, self.statusBar()):
            w.setVisible(not on)
        if on:
            self.dock.hide()
            self.showFullScreen()
        else:
            self.showNormal()

    # ================================================================ cierre
    def closeEvent(self, ev) -> None:
        if not self._close_apk_downloader():
            ev.ignore()
            return
        vmlauncher.stop(self)
        self.sniffer_btn.shutdown()
        self.retro_btn.shutdown()
        if self.terminal_dock:
            self.terminal_dock.shutdown()
        self._obs_executor.submit(self._obs_bridge.disconnect)
        self._obs_executor.shutdown(wait=False)
        if not self.private and len(self.ctx.windows) == 1:
            urls = [v.url().toString() for v in self.views() if v.url().scheme() in ("http", "https")]
            self.store.set("session_urls", urls)
        self.ctx.window_closed(self)
        super().closeEvent(ev)
