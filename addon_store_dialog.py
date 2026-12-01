"""Ventana "Tienda de complementos" de EAGLE FOX."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

import addon_store
from addon_store import AddonError, CatalogItem
from theme import C


class _Worker(QThread):
    """Descarga fuera del hilo de la interfaz para que la ventana no se congele."""
    done = pyqtSignal(object, str)  # (resultado, error)

    def __init__(self, fn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn(), "")
        except AddonError as exc:
            self.done.emit(None, str(exc))
        except Exception as exc:  # noqa: BLE001
            self.done.emit(None, f"Error inesperado: {exc}")


_LOCAL_KINDS = ("userscript", "local")  # funcionan sin extensiones de Chromium


class AddonStoreDialog(QDialog):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._workers: list[_Worker] = []
        self.setWindowTitle("Tienda de complementos · EAGLE FOX")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)

        title = QLabel("Tienda de complementos")
        title.setObjectName("h1")
        lay.addWidget(title)
        hub = ctx.hub
        sub = QLabel(
            "Se descargan de su fuente oficial, se comprueban (Manifest V3, sin rutas peligrosas) y se activan solos."
            if hub.supported else
            "Esta versión de Qt no instala extensiones de Chromium (necesitas PyQt6 6.10+). Los addons .js/.css sí funcionan."
        )
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(8)
        for item in addon_store.catalog():
            # Sin soporte de extensiones de Chromium (PyQt6 < 6.10) solo tienen sentido
            # los addons propios (userscript/local). Ocultar el resto para evitar fallos.
            if item.kind not in _LOCAL_KINDS and not hub.supported:
                continue
            col.addWidget(self._card(item))
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        lay.addWidget(scroll, 1)

        if hub.supported:
            lay.addWidget(QLabel("Instalar desde la Chrome Web Store"))
            row = QHBoxLayout()
            self.ws_edit = QLineEdit()
            self.ws_edit.setPlaceholderText("Pega el enlace o el ID de la extensión")
            self.ws_btn = QPushButton("Instalar")
            self.ws_btn.clicked.connect(self._install_webstore)
            self.ws_edit.returnPressed.connect(self._install_webstore)
            row.addWidget(self.ws_edit, 1)
            row.addWidget(self.ws_btn)
            lay.addLayout(row)
            warn = QLabel("Solo funcionan las extensiones Manifest V3, y Qt implementa una parte de la API chrome.*: "
                          "algunas no harán todo lo que hacen en Chrome.")
            warn.setObjectName("muted")
            warn.setWordWrap(True)
            lay.addWidget(warn)

            lay.addWidget(QLabel("O instala desde un archivo .zip / .crx o una carpeta con manifest.json"))
            frow = QHBoxLayout()
            self.file_edit = QLineEdit()
            self.file_edit.setPlaceholderText("Ruta del archivo o de la carpeta de la extensión")
            self.file_edit.returnPressed.connect(self._install_file)
            b_file = QPushButton("Archivo…")
            b_file.clicked.connect(self._browse_file)
            b_dir = QPushButton("Carpeta…")
            b_dir.clicked.connect(self._browse_dir)
            self.file_btn = QPushButton("Instalar")
            self.file_btn.clicked.connect(self._install_file)
            frow.addWidget(self.file_edit, 1)
            for b in (b_file, b_dir, self.file_btn):
                frow.addWidget(b)
            lay.addLayout(frow)
        else:
            note = QLabel("Con esta versión de Qt solo se instalan addons .user.js / .css del catálogo de arriba. "
                          "Para otros, usa Configuración → Complementos → Abrir carpeta de addons.")
            note.setObjectName("muted")
            note.setWordWrap(True)
            lay.addWidget(note)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        end = QHBoxLayout()
        end.addStretch(1)
        end.addWidget(close)
        lay.addLayout(end)

        hub.message.connect(self._say)

    # ---------------------------------------------------------------- interfaz
    def _card(self, item: CatalogItem) -> QWidget:
        f = QFrame()
        f.setStyleSheet(f"QFrame {{ background: {C['surface']}; border: 1px solid {C['border']}; border-radius: 12px; }}"
                        "QLabel { border: none; background: transparent; }")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 12, 14, 12)
        text = QVBoxLayout()
        name = QLabel(f"<b>{item.name}</b>")
        desc = QLabel(item.description or "")
        desc.setObjectName("muted")
        desc.setWordWrap(True)
        text.addWidget(name)
        text.addWidget(desc)
        btn = QPushButton("Instalar")
        btn.setObjectName("primary")
        btn.setFixedWidth(110)
        btn.clicked.connect(lambda _=False, it=item, b=btn: self._install(it, b))
        h.addLayout(text, 1)
        h.addWidget(btn, 0, Qt.AlignmentFlag.AlignTop)
        return f

    def _say(self, msg: str) -> None:
        self.status.setText(msg)

    # ---------------------------------------------------------------- desde disco
    def _browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Elegir extensión", "", "Extensiones (*.zip *.crx)")
        if path:
            self.file_edit.setText(path)

    def _browse_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Elegir carpeta de la extensión")
        if path:
            self.file_edit.setText(path)

    def _install_file(self) -> None:
        text = self.file_edit.text().strip()
        if not text:
            self._say("Escribe o elige la ruta de un .zip, un .crx o una carpeta con manifest.json.")
            return
        if not self.ctx.hub.supported:
            self._say("Esta versión de Qt no instala extensiones de Chromium (necesitas PyQt6 6.10+).")
            return
        try:
            path, name = addon_store.prepare_from_path(text)
        except AddonError as exc:
            self._say(str(exc))
            return
        self._say(f"Instalando {name}…")
        self.ctx.hub.install(path)  # el aviso final llega por hub.message

    # ---------------------------------------------------------------- instalacion
    def _install_webstore(self) -> None:
        text = self.ws_edit.text().strip()
        if not text:
            return
        try:
            ext_id = addon_store.webstore_id(text)
        except AddonError as exc:
            self._say(str(exc))
            return
        item = CatalogItem(id=f"webstore-{ext_id}", name=f"Extensión {ext_id[:8]}…", kind="webstore", webstore_id=ext_id)
        self._install(item, self.ws_btn)

    def _install(self, item: CatalogItem, btn: QPushButton) -> None:
        if item.kind not in _LOCAL_KINDS and not self.ctx.hub.supported:
            self._say("Esta versión de Qt no instala extensiones de Chromium (necesitas PyQt6 6.10+).")
            return
        label = btn.text()
        btn.setEnabled(False)
        btn.setText("Descargando…")
        self._say(f"Descargando {item.name}…")
        worker = _Worker(lambda: addon_store.prepare(item), self)
        self._workers.append(worker)
        worker.done.connect(lambda res, err, it=item, b=btn, t=label: self._finished(it, res, err, b, t))
        worker.finished.connect(lambda w=worker: self._workers.remove(w) if w in self._workers else None)
        worker.start()

    def _finished(self, item: CatalogItem, result, err: str, btn: QPushButton, label: str) -> None:
        btn.setEnabled(True)
        btn.setText(label)
        if err:
            self._say(err)
            return
        kind, path, name = result
        if kind in _LOCAL_KINDS:
            self.ctx.reload_addons()
            self._say(f"Addon '{name}' instalado.")
        else:
            self._say(f"Instalando {name}…")
            self.ctx.hub.install(str(path))  # el aviso final llega por hub.message
