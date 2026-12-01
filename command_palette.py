"""Paleta de comandos neon (Ctrl+Espacio) para EAGLE FOX."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, Qt, QTimer
from PyQt6.QtWidgets import QDialog, QFrame, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout


class CommandPalette(QDialog):
    def __init__(self, parent, get_entries) -> None:
        super().__init__(parent)
        self._get = get_entries
        self._entries: list = []
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(540, 380)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        box = QFrame()
        box.setObjectName("box")
        outer.addWidget(box)
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Escribe una herramienta o comando…")
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._run)
        self.search.installEventFilter(self)
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda _i: self._run())
        col.addWidget(self.search)
        col.addWidget(self.list)

        self.setStyleSheet("""
            #box { background:#07090f; border:2px solid #22e6ff; border-radius:12px; }
            QLineEdit { background:#0d111c; color:#e8ecf5; font-size:16px; padding:12px 15px;
                        border:none; border-bottom:1px solid #1b2236;
                        border-top-left-radius:10px; border-top-right-radius:10px; }
            QListWidget { background:#07090f; color:#c9d1d9; font-size:14px; border:none; padding:6px;
                          border-bottom-left-radius:10px; border-bottom-right-radius:10px; }
            QListWidget::item { padding:9px 12px; border-radius:6px; }
            QListWidget::item:selected { background:#ff2e63; color:#ffffff; font-weight:bold; }
        """)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.search and ev.type() == QEvent.Type.KeyPress:
            k = ev.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                step = 1 if k == Qt.Key.Key_Down else -1
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
                return True
            if k == Qt.Key.Key_Escape:
                self.close()
                return True
        return super().eventFilter(obj, ev)

    def _filter(self, text: str) -> None:
        f = text.lower().strip()
        self.list.clear()
        for i, (name, cat, _cb) in enumerate(self._entries):
            if f in name.lower() or f in cat.lower():
                it = QListWidgetItem(f"{name}   —   {cat}")
                it.setData(Qt.ItemDataRole.UserRole, i)
                self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _run(self) -> None:
        it = self.list.currentItem()
        if it is None:
            return
        cb = self._entries[it.data(Qt.ItemDataRole.UserRole)][2]
        self.close()
        QTimer.singleShot(0, cb)

    def show_centered(self) -> None:
        self._entries = list(self._get())
        p = self.parent()
        if p is not None:
            top = p.mapToGlobal(QPoint(0, 0))
            self.move(top.x() + (p.width() - self.width()) // 2, top.y() + int(p.height() * 0.18))
        self.search.clear()
        self._filter("")
        self.show()
        self.search.setFocus()
