"""Terminal Linux integrada (xterm.js + pty) para EAGLE FOX."""
from __future__ import annotations

import base64
import fcntl
import os
import pty
import signal
import struct
import subprocess
import termios
from pathlib import Path

from PyQt6.QtCore import QEvent, QSocketNotifier, Qt, QTimer, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QDockWidget

_DIR = Path(__file__).resolve().parent

_HTML = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="xterm/xterm.css">
<style>html,body{margin:0;height:100%;background:#0a0c14;overflow:hidden}#t{height:100%;padding:4px 6px}</style>
</head><body><div id="t"></div>
<script src="xterm/xterm.js"></script>
<script src="xterm/addon-fit.js"></script>
<script>
var term = new Terminal({fontFamily:'monospace', fontSize:14, cursorBlink:true,
  theme:{background:'#0a0c14', foreground:'#d7dae0', cursor:'#22d3ee'}});
var fit = new FitAddon.FitAddon();
term.loadAddon(fit);
term.open(document.getElementById('t'));
function send(k, v){ console.log('EFTERM:' + k + ':' + v); }
term.onData(function(d){ send('i', btoa(unescape(encodeURIComponent(d)))); });
function rs(){ try { fit.fit(); send('r', term.cols + ',' + term.rows); } catch(e){} }
window.addEventListener('resize', rs);
setTimeout(rs, 50);
function w(b){
  var s = atob(b), u = new Uint8Array(s.length);
  for (var i = 0; i < s.length; i++) u[i] = s.charCodeAt(i);
  term.write(u);
}
function focusT(){ term.focus(); }
</script></body></html>"""


class _TermPage(QWebEnginePage):
    def __init__(self, profile, parent) -> None:
        super().__init__(profile, parent)
        self.owner = None

    def javaScriptConsoleMessage(self, level, message, line, source) -> None:
        if message.startswith("EFTERM:") and self.owner is not None:
            self.owner.on_js(message[7:])


class TerminalDock(QDockWidget):
    """Panel inferior con un shell real. Solo carga contenido local."""

    def __init__(self, win) -> None:
        super().__init__("Terminal", win)
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.setMinimumHeight(120)
        self._ready = False
        self._buf: list[str] = []
        self._proc = None
        self._master = -1
        self._notifier = None
        self._size = (80, 24)

        self._view = QWebEngineView()
        self._profile = QWebEngineProfile(self._view)  # perfil aislado
        self._page = _TermPage(self._profile, self._view)
        self._page.owner = self
        self._view.setPage(self._page)
        self.setWidget(self._view)
        win.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self)
        self.hide()

        self._page.loadFinished.connect(self._loaded)
        self._page.setHtml(_HTML, QUrl.fromLocalFile(str(_DIR) + "/"))
        self.visibilityChanged.connect(self._vis)

    def _loaded(self, ok: bool) -> None:
        self._ready = ok
        fp = self._view.focusProxy()
        if fp is not None:
            fp.installEventFilter(self)
        for js in self._buf:
            self._page.runJavaScript(js)
        self._buf.clear()

    def eventFilter(self, obj, ev) -> bool:
        # Ctrl+W, Ctrl+T, etc. van a la terminal; solo Ctrl+` sigue como atajo del navegador
        if (ev.type() == QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_X
                and ev.modifiers() == Qt.KeyboardModifier.ControlModifier):
            self.hide()
            return True
        if ev.type() == QEvent.Type.ShortcutOverride:
            ctrl = bool(ev.modifiers() & Qt.KeyboardModifier.ControlModifier)
            if not (ctrl and ev.key() == Qt.Key.Key_QuoteLeft):
                ev.accept()
                return True
        return super().eventFilter(obj, ev)

    def _vis(self, visible: bool) -> None:
        if not visible:
            return
        if self._proc is None:
            self._start()
            self.parent().resizeDocks([self], [260], Qt.Orientation.Vertical)
        QTimer.singleShot(120, lambda: self._run("rs();focusT()"))
        self._view.setFocus()

    def _run(self, js: str) -> None:
        if self._ready:
            self._page.runJavaScript(js)
        else:
            self._buf.append(js)

    def _start(self) -> None:
        shell = os.environ.get("SHELL") or "/bin/bash"
        master, slave = pty.openpty()
        env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor")
        for k in ("QTWEBENGINE_CHROMIUM_FLAGS", "LD_LIBRARY_PATH", "VIRTUAL_ENV", "PYTHONHOME"):
            env.pop(k, None)

        def child() -> None:
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        self._proc = subprocess.Popen(
            [shell, "-i"], stdin=slave, stdout=slave, stderr=slave,
            cwd=str(Path.home()), env=env, preexec_fn=child, close_fds=True,
        )
        os.close(slave)
        self._master = master
        self._set_winsize()
        self._notifier = QSocketNotifier(master, QSocketNotifier.Type.Read, self)
        self._notifier.activated.connect(self._read)
        self._run("term.reset()")

    def _set_winsize(self) -> None:
        if self._master >= 0:
            cols, rows = self._size
            fcntl.ioctl(self._master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def _read(self) -> None:
        try:
            data = os.read(self._master, 65536)
        except OSError:
            data = b""
        if not data:
            self._ended()
            return
        self._emit(data)

    def _emit(self, data: bytes) -> None:
        self._run("w('%s')" % base64.b64encode(data).decode())

    def _ended(self) -> None:
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
            self._notifier = None
        if self._master >= 0:
            os.close(self._master)
            self._master = -1
        if self._proc is not None:
            try:
                self._proc.wait(timeout=0.5)
            except Exception:
                pass
            self._proc = None
        self._emit("\r\n[proceso terminado - cierra y abre el panel con Ctrl+` para reiniciar]\r\n".encode())

    def on_js(self, msg: str) -> None:
        kind, _, payload = msg.partition(":")
        if kind == "i" and self._master >= 0:
            try:
                os.write(self._master, base64.b64decode(payload))
            except OSError:
                pass
        elif kind == "r":
            try:
                cols, rows = (int(x) for x in payload.split(","))
            except ValueError:
                return
            self._size = (cols, rows)
            self._set_winsize()

    def shutdown(self) -> None:
        if self._proc is not None:
            try:
                os.killpg(self._proc.pid, signal.SIGHUP)
            except Exception:
                pass
        if self._master >= 0:
            try:
                os.close(self._master)
            except OSError:
                pass
            self._master = -1
