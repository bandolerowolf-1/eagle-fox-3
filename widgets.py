"""Widgets propios: omnibox (barra de direcciones), buscador en pagina y fila de descarga."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, QSize, QStringListModel, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
    QToolButton, QVBoxLayout, QWidget,
)

import icons
from theme import C


def tool_button(name: str, tip: str, size: int = 20, color: str = C["text"]) -> QToolButton:
    b = QToolButton()
    b.setIcon(icons.icon(name, color, size))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class Omnibox(QFrame):
    submitted = pyqtSignal(str)
    shield_clicked = pyqtSignal()
    star_clicked = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("omnibox")
        self.setProperty("focused", False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(2)

        self.lock = QLabel()
        self.lock.setPixmap(icons.pixmap("lock", C["muted"], 14))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Busca o escribe una dirección")
        self.edit.setClearButtonEnabled(False)
        self.edit.installEventFilter(self)
        self.edit.returnPressed.connect(lambda: self.submitted.emit(self.edit.text()))

        self.count = QLabel("")
        self.count.setObjectName("shieldcount")
        self.shield = tool_button("shield-check", "Eagle Claw: protección activa", 18, C["cyan"])
        self.shield.clicked.connect(self.shield_clicked)
        self.star = tool_button("star", "Añadir a marcadores (Ctrl+D)", 18, C["muted"])
        self.star.clicked.connect(self.star_clicked)

        lay.addWidget(self.lock)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.count)
        lay.addWidget(self.shield)
        lay.addWidget(self.star)
        self.setFixedHeight(36)

        self._model = QStringListModel(self)
        comp = QCompleter(self._model, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.activated.connect(lambda t: self.submitted.emit(t if isinstance(t, str) else self.edit.text()))
        self.edit.setCompleter(comp)
        self._comp = comp
        self._pending_suggestions = None

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.edit:
            if ev.type() == QEvent.Type.FocusIn:
                self._set_focused(True)
                if ev.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                   Qt.FocusReason.ShortcutFocusReason):
                    self.edit.selectAll()
            elif ev.type() == QEvent.Type.FocusOut:
                self._set_focused(False)
                self._flush_suggestions()
        return super().eventFilter(obj, ev)

    def _set_focused(self, on: bool) -> None:
        self.setProperty("focused", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def _typing(self) -> bool:
        comp = getattr(self, "_comp", None)
        return self.edit.hasFocus() or (comp is not None and comp.popup().isVisible())

    def set_suggestions(self, items: list[str]) -> None:
        if self._typing():
            self._pending_suggestions = items  # no reiniciar el modelo mientras se escribe
            return
        self._model.setStringList(items)

    def _flush_suggestions(self) -> None:
        pending = getattr(self, "_pending_suggestions", None)
        comp = getattr(self, "_comp", None)
        if pending is not None and not (comp is not None and comp.popup().isVisible()):
            self._model.setStringList(pending)
            self._pending_suggestions = None

    def set_url(self, url: str, secure: bool) -> None:
        if not self._typing():
            self.edit.setText(url)
            self.edit.setCursorPosition(0)
        self.lock.setPixmap(icons.pixmap("lock" if secure else "unlock", C["muted"] if secure else C["red"], 14))

    def set_bookmarked(self, on: bool) -> None:
        self.star.setIcon(icons.icon("star", C["red"] if on else C["muted"], 18, filled=on))

    def set_shield(self, count: int, enabled: bool, service: str = "ok") -> None:
        """Tres estados: cian (protegido), ambar (el servicio Eagle Claw no responde) y gris (desactivado)."""
        self.count.setText(str(count) if count else "")
        degraded = enabled and service == "down"
        if not enabled:
            name, color = "shield", C["muted"]
            tip = "Eagle Claw desactivado"
        elif degraded:
            name, color = "warning", C.get("warn", "#FFB020")
            tip = f"Eagle Claw: el servicio local no responde. Solo se usa la lista de dominios ({count} bloqueados aquí)"
        else:
            name, color = "shield-check", C["cyan"]
            tip = f"Eagle Claw: {count} elementos bloqueados en esta página"
        self.shield.setIcon(icons.icon(name, color, 18))
        self.shield.setToolTip(tip)

    def focus_and_select(self) -> None:
        self.edit.setFocus()
        self.edit.selectAll()


class FindBar(QWidget):
    find_requested = pyqtSignal(str, bool)  # texto, hacia_atras
    closed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Buscar en la página")
        self.edit.textChanged.connect(lambda t: self.find_requested.emit(t, False))
        self.edit.returnPressed.connect(lambda: self.find_requested.emit(self.edit.text(), False))
        prev_b, next_b, close_b = tool_button("up", "Anterior", 16), tool_button("down", "Siguiente", 16), tool_button("close", "Cerrar", 16)
        prev_b.clicked.connect(lambda: self.find_requested.emit(self.edit.text(), True))
        next_b.clicked.connect(lambda: self.find_requested.emit(self.edit.text(), False))
        close_b.clicked.connect(self.close_bar)
        lay.addWidget(self.edit, 1)
        for b in (prev_b, next_b, close_b):
            lay.addWidget(b)
        self.setMaximumWidth(460)
        self.hide()

    def open_bar(self) -> None:
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()

    def close_bar(self) -> None:
        self.hide()
        self.find_requested.emit("", False)
        self.closed.emit()

    def keyPressEvent(self, ev) -> None:
        if ev.key() == Qt.Key.Key_Escape:
            self.close_bar()
        else:
            super().keyPressEvent(ev)


class DownloadRow(QWidget):
    """Una fila de la lista de descargas, enlazada a un QWebEngineDownloadRequest."""

    def __init__(self, dl, parent=None) -> None:
        super().__init__(parent)
        self.dl = dl
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 4, 6, 4)
        top = QHBoxLayout()
        self.name = QLabel(dl.downloadFileName())
        self.status = QLabel("")
        self.status.setObjectName("muted")
        top.addWidget(self.name, 1)
        top.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        row = QHBoxLayout()
        self.cancel = QPushButton("Cancelar")
        self.cancel.clicked.connect(self._cancel)
        row.addStretch(1)
        row.addWidget(self.cancel)
        v.addLayout(top)
        v.addWidget(self.bar)
        v.addLayout(row)
        dl.receivedBytesChanged.connect(self.refresh)
        dl.isFinishedChanged.connect(self.refresh)
        self.refresh()

    def _cancel(self) -> None:
        self.dl.cancel()
        self.refresh()

    def path(self) -> Path:
        return Path(self.dl.downloadDirectory()) / self.dl.downloadFileName()

    def refresh(self) -> None:
        dl = self.dl
        total, got = dl.totalBytes(), dl.receivedBytes()
        if total > 0:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(got * 100 / total))
        else:
            self.bar.setRange(0, 0)
        state = dl.state()
        S = type(dl).DownloadState
        if state == S.DownloadCompleted:
            self.status.setText("Completada")
            self.bar.setRange(0, 100)
            self.bar.setValue(100)
            self.cancel.hide()
        elif state in (S.DownloadCancelled, S.DownloadInterrupted):
            self.status.setText("Cancelada" if state == S.DownloadCancelled else "Interrumpida")
            self.bar.setRange(0, 100)
            self.bar.setValue(0)
            self.cancel.hide()
        else:
            self.status.setText(f"{got / 1_048_576:.1f} MB" + (f" de {total / 1_048_576:.1f} MB" if total > 0 else ""))
