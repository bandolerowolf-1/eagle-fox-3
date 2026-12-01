"""Teclado virtual neon para EAGLE FOX: escribe en el campo activo de la pestana actual."""
from __future__ import annotations

import json
from urllib.parse import unquote

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QDockWidget

from util import app_dir

_INS = ("(function(t){var e=document.activeElement;"
        "while(e&&e.shadowRoot&&e.shadowRoot.activeElement)e=e.shadowRoot.activeElement;"
        "if(!e||e===document.body)return false;e.focus();"
        "return document.execCommand('insertText',false,t);})(%s)")
_DEL = ("(function(){var e=document.activeElement;if(!e||e===document.body)return false;"
        "e.focus();return document.execCommand('delete');})()")
_ENT = ("(function(){var e=document.activeElement;if(!e||e===document.body)return false;"
        "if(e.tagName==='TEXTAREA'||e.isContentEditable){return document.execCommand('insertParagraph');}"
        "function k(n){return new KeyboardEvent(n,{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true,cancelable:true});}"
        "var ok=e.dispatchEvent(k('keydown'));e.dispatchEvent(k('keypress'));e.dispatchEvent(k('keyup'));"
        "if(ok&&e.form){if(e.form.requestSubmit)e.form.requestSubmit();else e.form.submit();}return true;})()")


class _KPage(QWebEnginePage):
    def __init__(self, profile, parent) -> None:
        super().__init__(profile, parent)
        self.owner = None

    def javaScriptConsoleMessage(self, level, message, line, source) -> None:
        if message.startswith("EFKEY:") and self.owner is not None:
            self.owner.on_js(message[6:])


class VKeyboardDock(QDockWidget):
    def __init__(self, win) -> None:
        super().__init__("Teclado virtual", win)
        self._win = win
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.setMinimumHeight(180)
        self._view = QWebEngineView()
        self._view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._profile = QWebEngineProfile(self._view)  # perfil aislado
        self._page = _KPage(self._profile, self._view)
        self._page.owner = self
        self._view.setPage(self._page)
        self.setWidget(self._view)
        win.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self)
        self.hide()
        self._page.loadFinished.connect(self._loaded)
        f = app_dir() / "tools" / "teclado.html"
        if f.exists():
            self._page.load(QUrl.fromLocalFile(str(f)))

    def _loaded(self, ok: bool) -> None:
        fp = self._view.focusProxy()
        if fp is not None:
            fp.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def on_js(self, payload: str) -> None:
        try:
            d = json.loads(unquote(payload))
        except ValueError:
            return
        a = d.get("a")
        if a == "x":
            self.hide()
            return
        v = self._win.current_view()
        if v is None:
            return
        if a == "t":
            v.page().runJavaScript(_INS % json.dumps(str(d.get("t", ""))))
        elif a == "b":
            v.page().runJavaScript(_DEL)
        elif a == "e":
            v.page().runJavaScript(_ENT)
