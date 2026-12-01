"""Boton de KeePassXC en la barra de EAGLE FOX: rellenar y guardar contrasenas.

Las contrasenas se piden a KeePassXC en el momento y se escriben en la pagina; EAGLE FOX no las guarda.
"""
from __future__ import annotations

import json
import secrets
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, QPointF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWebEngineCore import QWebEngineScript
from PyQt6.QtWidgets import QMenu, QMessageBox, QToolButton

from kpxc_js import fill_script, read_script, submit_hook_script
from keepassxc import KeePassXCClient, KeePassXCError
from theme import C

_HELP = (
    "Para que EAGLE FOX hable con KeePassXC:\n\n"
    "1. Abre KeePassXC y desbloquea tu base de datos.\n"
    "2. Ve a Herramientas → Configuración → Integración con el navegador.\n"
    "3. Marca «Activar integración con el navegador».\n"
    "4. Vuelve aquí y elige «Conectar con KeePassXC…». KeePassXC te pedirá un nombre para la "
    "conexión: escribe «EAGLE FOX» y acepta.\n\n"
    "Después, en cada sitio, usa el botón de la llave (o Ctrl+Shift+L) para rellenar."
)


def key_icon(color: str, size: int = 20) -> QIcon:
    """Llave dibujada a mano: no depende de icons.py."""
    scale = 2
    px = QPixmap(size * scale, size * scale)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(size * scale * 0.095)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    k = size * scale / 24.0
    p.drawEllipse(QPointF(8 * k, 8 * k), 4.6 * k, 4.6 * k)
    p.drawLine(QPointF(11.4 * k, 11.4 * k), QPointF(21 * k, 21 * k))
    p.drawLine(QPointF(17 * k, 17 * k), QPointF(14.9 * k, 19.1 * k))
    p.drawLine(QPointF(20 * k, 20 * k), QPointF(17.9 * k, 22.1 * k))
    p.end()
    px.setDevicePixelRatio(scale)
    return QIcon(px)


def _world() -> int:
    w = QWebEngineScript.ScriptWorldId.ApplicationWorld
    return int(getattr(w, "value", w))


class KeePassXCController(QObject):
    """Una instancia por aplicacion. Ejecuta las operaciones en un hilo para no congelar la ventana."""

    _done = pyqtSignal(int, bool, object)

    def __init__(self, state_dir: Path, parent=None, store=None) -> None:
        super().__init__(parent)
        self.client = KeePassXCClient(state_dir)
        self.store = store
        # Prefijo secreto de esta sesion: solo lo conoce el mundo aislado de la aplicacion.
        self.prefix = f"__eaglefox_kpxc_{secrets.token_hex(16)}:"
        self._jobs: dict[int, tuple] = {}
        self._next = 0
        self._done.connect(self._finish, Qt.ConnectionType.QueuedConnection)

    # -- preferencias (en el Store de la aplicacion)
    def autosave_enabled(self) -> bool:
        return bool(self.store.get("kpxc_autosave", True)) if self.store is not None else False

    def set_autosave(self, on: bool) -> None:
        if self.store is not None:
            self.store.set("kpxc_autosave", bool(on))
            self.store.flush()

    def never_origins(self) -> set[str]:
        return set(self.store.get("kpxc_never", [])) if self.store is not None else set()

    def add_never(self, origin: str) -> None:
        if self.store is not None:
            self.store.set("kpxc_never", sorted(self.never_origins() | {origin}))
            self.store.flush()

    def clear_never(self) -> None:
        if self.store is not None:
            self.store.set("kpxc_never", [])
            self.store.flush()

    def install_into(self, page) -> None:
        """Pone el vigilante de envios en una pagina de navegacion (no en perfiles: asi solo
        llega a paginas que saben interceptar el aviso)."""
        sc = QWebEngineScript()
        sc.setName("eaglefox-kpxc-hook")
        sc.setSourceCode(submit_hook_script(self.prefix))
        sc.setWorldId(_world())
        sc.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        sc.setRunsOnSubFrames(False)
        page.scripts().insert(sc)

    def run(self, fn, ok, err) -> bool:
        """Devuelve False si ya hay una operacion en curso."""
        if self._jobs:
            return False
        self._next += 1
        jid = self._next
        self._jobs[jid] = (ok, err)

        def work() -> None:
            try:
                self._done.emit(jid, True, fn())
            except KeePassXCError as exc:
                self._done.emit(jid, False, str(exc))
            except Exception as exc:  # noqa: BLE001 - nunca dejar un hilo sin avisar
                self._done.emit(jid, False, f"Error inesperado: {exc}")

        threading.Thread(target=work, daemon=True).start()
        return True

    def _finish(self, jid: int, success: bool, payload) -> None:
        ok, err = self._jobs.pop(jid, (None, None))
        cb = ok if success else err
        if cb is not None:
            cb(payload)


class KeePassXCUI:
    """Boton + menu de una ventana del navegador."""

    def __init__(self, win) -> None:
        self.win = win
        self.ctrl: KeePassXCController = win.ctx.kpxc
        b = QToolButton()
        b.setIcon(key_icon(C["text"], 20))
        b.setIconSize(QSize(20, 20))
        b.setToolTip("KeePassXC: contraseñas (Ctrl+Shift+L para rellenar)")
        b.setAutoRaise(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(self.menu)
        self.button = b
        self._prompting = False

    # ------------------------------------------------------------ utilidades
    def _say(self, text: str, ms: int = 6000) -> None:
        self.win.statusBar().showMessage(text, ms)

    def _error(self, msg: str) -> None:
        QMessageBox.warning(self.win, "KeePassXC", msg)

    def _run(self, fn, ok) -> None:
        if not self.ctrl.run(fn, ok, self._error):
            self._say("KeePassXC está ocupado con otra operación; espera un momento.")

    def _page(self):
        v = self.win.current_view()
        if v is None or v.url().scheme() not in ("http", "https") or not v.url().host():
            self._say("KeePassXC solo funciona en páginas web (http o https).")
            return None
        return v

    def _need_link(self) -> bool:
        if self.ctrl.client.is_associated():
            return True
        self._say("Primero conecta EAGLE FOX con KeePassXC.")
        self.connect_()
        return False

    # ------------------------------------------------------------ menu
    def menu(self) -> None:
        linked = self.ctrl.client.is_associated()
        m = QMenu(self.win)
        a = m.addAction("Rellenar inicio de sesión\tCtrl+Shift+L")
        a.triggered.connect(self.fill)
        a.setEnabled(linked)
        s = m.addAction("Guardar usuario y contraseña de esta página…")
        s.triggered.connect(self.save)
        s.setEnabled(linked)
        m.addSeparator()
        if linked:
            m.addAction("✓ Vinculado con KeePassXC").setEnabled(False)
            m.addAction("Desvincular").triggered.connect(self.unlink)
        else:
            m.addAction("Conectar con KeePassXC…").triggered.connect(self.connect_)
        auto = m.addAction("Ofrecer guardar al iniciar sesión")
        auto.setCheckable(True)
        auto.setChecked(self.ctrl.autosave_enabled())
        auto.toggled.connect(self.ctrl.set_autosave)
        if self.ctrl.never_origins():
            m.addAction("Volver a ofrecer en los sitios marcados «Nunca»").triggered.connect(self.ctrl.clear_never)
        m.addAction("Cómo activar la conexión en KeePassXC").triggered.connect(self.help)
        m.exec(self.button.mapToGlobal(self.button.rect().bottomLeft()))

    def help(self) -> None:
        QMessageBox.information(self.win, "KeePassXC", _HELP)

    # ------------------------------------------------------------ vincular
    def connect_(self) -> None:
        r = QMessageBox.question(
            self.win, "Conectar con KeePassXC",
            "KeePassXC debe estar abierto, con tu base de datos desbloqueada.\n\n"
            "Al continuar, KeePassXC te pedirá un nombre para esta conexión. "
            "Escribe «EAGLE FOX» y acepta.\n\n¿Continuar?",
        )
        if r != QMessageBox.StandardButton.Yes:
            return
        self._say("Esperando a KeePassXC… (mira su ventana)", 20000)
        self._run(self.ctrl.client.associate, lambda _r: self._say("Conectado con KeePassXC ✓"))

    def unlink(self) -> None:
        r = QMessageBox.question(
            self.win, "Desvincular",
            "EAGLE FOX olvidará la conexión. Para quitarla del todo, elimina también la clave "
            "«EAGLE FOX» en KeePassXC (Herramientas → Configuración → Integración con el navegador).\n\n¿Desvincular?",
        )
        if r == QMessageBox.StandardButton.Yes:
            self.ctrl.client.forget()
            self._say("Desvinculado de KeePassXC.")

    # ------------------------------------------------------------ rellenar
    def fill(self) -> None:
        v = self._page()
        if v is None or not self._need_link():
            return
        v.page().runJavaScript(
            "JSON.stringify({href:location.href,origin:location.origin})", _world(),
            lambda raw, v=v: self._fill_with_page(v, raw),
        )

    def _fill_with_page(self, view, raw) -> None:
        try:
            info = json.loads(raw)
        except (TypeError, ValueError):
            self._say("No pude leer la dirección de la página.")
            return
        if info["href"].startswith("http://"):
            r = QMessageBox.warning(
                self.win, "Página sin cifrar",
                "Esta página usa http (sin cifrar): cualquiera en tu red podría ver la contraseña.\n\n"
                "¿Rellenar de todos modos?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            )
            if r != QMessageBox.StandardButton.Yes:
                return
        self._say("Pidiendo la entrada a KeePassXC…", 20000)
        self._run(lambda: self.ctrl.client.get_logins(info["href"]),
                  lambda entries: self._choose(view, info["origin"], entries))

    def _choose(self, view, origin: str, entries: list) -> None:
        if view not in self.win.views():
            return  # la pestana se cerro mientras tanto
        if not entries:
            self._say("KeePassXC no tiene entradas para este sitio.")
            return
        if len(entries) == 1:
            self._inject(view, origin, entries[0])
            return
        m = QMenu(self.win)
        for e in entries:
            label = f"{e['name'] or e['login']}  ·  {e['login']}" + ("  (caducada)" if e["expired"] else "")
            m.addAction(label).triggered.connect(lambda _=False, e=e: self._inject(view, origin, e))
        m.exec(self.button.mapToGlobal(self.button.rect().bottomLeft()))

    def _inject(self, view, origin: str, entry: dict) -> None:
        if view not in self.win.views():
            return
        code = fill_script(origin, entry["login"], entry["password"])
        view.page().runJavaScript(code, _world(), self._filled)

    def _filled(self, raw) -> None:
        try:
            res = json.loads(raw)
        except (TypeError, ValueError):
            res = {}
        if res.get("moved"):
            self._say("La página cambió de sitio mientras tanto; no se rellenó nada.")
        elif res.get("pass"):
            self._say("Rellenado con KeePassXC ✓")
        elif res.get("user"):
            self._say("Usuario rellenado. Cuando aparezca la contraseña, vuelve a pulsar el botón.")
        else:
            self._say("No encontré un formulario de acceso en esta página.")

    # ------------------------------------------------------------ oferta automatica al iniciar sesion
    def install_into(self, page) -> None:
        self.ctrl.install_into(page)

    def handle_console(self, message: str) -> bool:
        """True si el mensaje era el aviso secreto del vigilante (y entonces no debe registrarse)."""
        prefix = self.ctrl.prefix
        if not message.startswith(prefix):
            return False
        try:
            info = json.loads(message[len(prefix):])
        except ValueError:
            return True
        QTimer.singleShot(0, lambda: self._offer(info))  # salir del manejador de consola
        return True

    def _offer(self, info) -> None:
        try:
            origin, url = str(info["origin"]), str(info["url"])
            login, password = str(info["login"]), str(info["password"])
        except (KeyError, TypeError):
            return
        if not origin.startswith(("http://", "https://")) or not login or not password:
            return
        try:
            if (self.win.private or self._prompting or not self.ctrl.autosave_enabled()
                    or origin in self.ctrl.never_origins() or not self.ctrl.client.is_associated()):
                return
            # consulta en silencio; si KeePassXC no esta disponible, solo un aviso discreto
            self.ctrl.run(
                lambda: self.ctrl.client.plan_login(url, login, password),
                lambda plan: self._after_plan(origin, url, login, password, plan),
                lambda msg: self._say(f"No se ofreció guardar: {msg}", 8000),
            )
        except RuntimeError:  # la ventana ya se cerro
            return

    def _after_plan(self, origin: str, url: str, login: str, password: str, plan: dict) -> None:
        if plan.get("state") == "unchanged":
            return  # ya esta guardada tal cual: no molestar
        updating = plan.get("state") == "update"
        host = origin.split("://", 1)[-1]
        try:
            box = QMessageBox(self.win)
            box.setWindowTitle("KeePassXC")
            box.setIcon(QMessageBox.Icon.Question)
            box.setText(
                f"¿Actualizar la contraseña de «{login}» para {host} en KeePassXC?" if updating
                else f"¿Guardar la contraseña de «{login}» para {host} en KeePassXC?"
            )
            yes = box.addButton("Actualizar" if updating else "Guardar", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Ahora no", QMessageBox.ButtonRole.RejectRole)
            never = box.addButton("Nunca para este sitio", QMessageBox.ButtonRole.DestructiveRole)
            self._prompting = True
            try:
                box.exec()
            finally:
                self._prompting = False
            clicked = box.clickedButton()
        except RuntimeError:
            return
        if clicked is never:
            self.ctrl.add_never(origin)
            self._say(f"No se volverá a ofrecer guardar en {host}.")
        elif clicked is yes:
            self._say("Guardando en KeePassXC…", 20000)
            self._run(lambda: self.ctrl.client.write_login(url, login, password, plan.get("uuid", "")), self._saved)

    # ------------------------------------------------------------ guardar
    def save(self) -> None:
        v = self._page()
        if v is None or not self._need_link():
            return
        v.page().runJavaScript(read_script(), _world(), lambda raw, v=v: self._save_with_form(v, raw))

    def _save_with_form(self, view, raw) -> None:
        try:
            form = json.loads(raw)
        except (TypeError, ValueError):
            form = None
        if not form or not form.get("password"):
            self._say("Escribe tu usuario y contraseña en el formulario y vuelve a pulsar «Guardar».", 9000)
            return
        if not form.get("login"):
            self._say("No encontré el campo de usuario. Escríbelo en el formulario e inténtalo otra vez.", 9000)
            return
        host = form["origin"].split("://", 1)[-1]
        r = QMessageBox.question(
            self.win, "Guardar en KeePassXC",
            f"¿Guardar el usuario «{form['login']}» y su contraseña para {host} en KeePassXC?",
        )
        if r != QMessageBox.StandardButton.Yes:
            return
        self._say("Guardando en KeePassXC…", 20000)
        self._run(lambda: self.ctrl.client.save_login(form["url"], form["login"], form["password"]), self._saved)

    def _saved(self, outcome: str) -> None:
        self._say({
            "created": "Guardado en KeePassXC ✓",
            "updated": "Contraseña actualizada en KeePassXC ✓",
            "unchanged": "Esa contraseña ya estaba guardada en KeePassXC.",
        }.get(outcome, "Listo."))
