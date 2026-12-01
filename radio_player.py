"""Ventana independiente para escuchar emisoras de radio en vivo."""
from __future__ import annotations

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QMainWindow

import localsite
from util import app_dir


class RadioPlayerWindow(QMainWindow):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Eagle Fox — Radio en vivo")
        self.resize(460, 680)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)

        tools_dir = app_dir() / "tools"
        port = localsite.serve(tools_dir)
        self.view.setUrl(QUrl(f"http://127.0.0.1:{port}/radio.html"))

    def closeEvent(self, event) -> None:
        self.view.page().runJavaScript("window.stopPlayback && window.stopPlayback();")
        self.view.setUrl(QUrl("about:blank"))
        super().closeEvent(event)
