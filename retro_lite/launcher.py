import sys
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)
from retro_lite.gamepad import GamepadReader
from retro_lite.scanner import DEFAULT_CORES, DEFAULT_ROMS, RomEntry, scan_library
from retro_lite.window import RetroWindow

THEMES_DIR = Path(__file__).parent / "themes"


class LauncherWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("EAGLE FOX 2 — Explorador")
        self.resize(1120, 680)
        self._roms: list[RomEntry] = []
        self._filtered: list[RomEntry] = []
        self._emu: RetroWindow | None = None

        root = QWidget(objectName="Root")
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)

        top = QFrame(objectName="TopBar")
        top_l = QHBoxLayout(top)
        top_l.setContentsMargins(16, 10, 16, 10)
        top_l.addWidget(QLabel("EAGLE FOX 2", objectName="BrandTitle"))

        self.search = QLineEdit(objectName="SearchBox")
        self.search.setPlaceholderText("Buscar juego...")
        self.search.textChanged.connect(self._apply_filters)
        top_l.addWidget(self.search, 1)

        self.pad_pill = QLabel("Mando: buscando...", objectName="StatusPill")
        top_l.addWidget(self.pad_pill)

        top_l.addWidget(QLabel("Skin:"))
        self.theme_box = QComboBox()
        self.theme_box.currentTextChanged.connect(self._apply_theme)
        top_l.addWidget(self.theme_box)

        btn_rescan = QPushButton("Reescanear", objectName="SecondaryButton")
        btn_rescan.clicked.connect(self.reload_all)
        top_l.addWidget(btn_rescan)
        main.addWidget(top)

        body = QHBoxLayout()
        body.setContentsMargins(14, 14, 14, 14)
        body.setSpacing(12)

        self.sys_list = QListWidget(objectName="SystemList")
        self.sys_list.setFixedWidth(230)
        self.sys_list.currentRowChanged.connect(self._apply_filters)
        body.addWidget(self.sys_list)

        self.rom_list = QListWidget(objectName="RomList")
        self.rom_list.currentRowChanged.connect(self._update_details)
        self.rom_list.itemActivated.connect(lambda _: self._launch_selected())
        body.addWidget(self.rom_list, 2)

        card = QFrame(objectName="DetailCard")
        card.setFixedWidth(330)
        card_l = QVBoxLayout(card)
        card_l.setContentsMargins(18, 18, 18, 18)
        card_l.setSpacing(12)

        self.lbl_title = QLabel("Selecciona un juego", objectName="GameTitle")
        self.lbl_title.setWordWrap(True)
        card_l.addWidget(self.lbl_title)

        self.lbl_meta = QLabel("", objectName="MetaText")
        self.lbl_meta.setWordWrap(True)
        card_l.addWidget(self.lbl_meta)

        card_l.addWidget(QLabel("Core asignado en automatico:", objectName="MetaText"))
        self.core_box = QComboBox()
        card_l.addWidget(self.core_box)
        card_l.addStretch(1)

        hint = QLabel("Mando USB:\n• Cruceta/Stick: Navegar\n• A / Enter: Jugar\n• Y: Cambiar Skin\n• Select + Start: Salir del juego", objectName="MetaText")
        hint.setWordWrap(True)
        card_l.addWidget(hint)

        self.btn_play = QPushButton("▶  JUGAR AHORA", objectName="PlayButton")
        self.btn_play.clicked.connect(self._launch_selected)
        card_l.addWidget(self.btn_play)

        body.addWidget(card)
        main.addLayout(body, 1)

        self.pad = GamepadReader(self)
        self.pad.button_changed.connect(self._on_pad)
        self._pad_status_timer = QTimer(self)
        self._pad_status_timer.setInterval(1000)
        self._pad_status_timer.timeout.connect(self._refresh_pad_pill)
        self._pad_status_timer.start()

        self.reload_all()

    def reload_all(self) -> None:
        self._load_themes()
        self._roms, _ = scan_library(DEFAULT_ROMS, DEFAULT_CORES)
        counts: dict[str, int] = {}
        labels: dict[str, str] = {}
        for r in self._roms:
            counts[r.system] = counts.get(r.system, 0) + 1
            labels[r.system] = r.system_label

        self.sys_list.blockSignals(True)
        self.sys_list.clear()
        all_item = QListWidgetItem(f"Todos ({len(self._roms)})")
        all_item.setData(Qt.ItemDataRole.UserRole, "ALL")
        self.sys_list.addItem(all_item)
        for sys_id in sorted(counts.keys()):
            it = QListWidgetItem(f"{labels[sys_id]} ({counts[sys_id]})")
            it.setData(Qt.ItemDataRole.UserRole, sys_id)
            self.sys_list.addItem(it)
        self.sys_list.setCurrentRow(0)
        self.sys_list.blockSignals(False)
        self._apply_filters()
        self._refresh_pad_pill()

    def _load_themes(self) -> None:
        cur = self.theme_box.currentText()
        self.theme_box.blockSignals(True)
        self.theme_box.clear()
        for f in sorted(THEMES_DIR.glob("*.qss")):
            self.theme_box.addItem(f.stem)
        idx = self.theme_box.findText(cur if cur else "xbox")
        self.theme_box.setCurrentIndex(max(0, idx))
        self.theme_box.blockSignals(False)
        if self.theme_box.count():
            self._apply_theme(self.theme_box.currentText())

    def _apply_theme(self, name: str) -> None:
        qss = THEMES_DIR / f"{name}.qss"
        if qss.is_file():
            self.setStyleSheet(qss.read_text(encoding="utf-8"))

    def _refresh_pad_pill(self) -> None:
        devs = self.pad.connected_devices
        self.pad_pill.setText(f"Mando USB listo ({len(devs)})" if devs else "Sin mando USB (usa teclado)")

    def _apply_filters(self) -> None:
        sys_item = self.sys_list.currentItem()
        sys_id = sys_item.data(Qt.ItemDataRole.UserRole) if sys_item else "ALL"
        q = self.search.text().strip().lower()
        self._filtered = [
            r for r in self._roms
            if (sys_id == "ALL" or r.system == sys_id) and (not q or q in r.title.lower())
        ]
        self.rom_list.blockSignals(True)
        self.rom_list.clear()
        for r in self._filtered:
            core_tag = r.default_core.id if r.default_core else "sin core"
            self.rom_list.addItem(f"{r.title}   [{r.system} • {core_tag}]")
        self.rom_list.blockSignals(False)
        if self._filtered:
            self.rom_list.setCurrentRow(0)
        self._update_details(self.rom_list.currentRow())

    def _update_details(self, row: int) -> None:
        self.core_box.clear()
        if row < 0 or row >= len(self._filtered):
            self.lbl_title.setText("Sin juegos encontrados")
            self.lbl_meta.setText(f"Revisa la carpeta {DEFAULT_ROMS}")
            self.btn_play.setEnabled(False)
            return
        r = self._filtered[row]
        self.lbl_title.setText(r.title)
        self.lbl_meta.setText(f"Consola: {r.system_label}\nArchivo: {r.path.name}\nTamano: {r.size_mb:.1f} MB")
        for c in r.compatible_cores:
            self.core_box.addItem(f"{c.name} ({c.id})", str(c.path))
        self.btn_play.setEnabled(self.core_box.count() > 0)

    def _on_pad(self, btn: str, pressed: bool) -> None:
        if not pressed or self._emu is not None or not self.isActiveWindow():
            return
        if btn == "DOWN":
            self.rom_list.setCurrentRow(min(self.rom_list.count() - 1, self.rom_list.currentRow() + 1))
        elif btn == "UP":
            self.rom_list.setCurrentRow(max(0, self.rom_list.currentRow() - 1))
        elif btn == "RIGHT":
            self.sys_list.setCurrentRow((self.sys_list.currentRow() + 1) % max(1, self.sys_list.count()))
        elif btn == "LEFT":
            self.sys_list.setCurrentRow((self.sys_list.currentRow() - 1) % max(1, self.sys_list.count()))
        elif btn in ("A", "START"):
            self._launch_selected()
        elif btn == "Y":
            nxt = (self.theme_box.currentIndex() + 1) % max(1, self.theme_box.count())
            self.theme_box.setCurrentIndex(nxt)

    def _launch_selected(self) -> None:
        row = self.rom_list.currentRow()
        if row < 0 or row >= len(self._filtered):
            return
        rom = self._filtered[row]
        core_path = self.core_box.currentData()
        if not core_path:
            QMessageBox.warning(self, "Sin core", "No hay un core compatible instalado para este juego.")
            return
        self.pad.close()
        try:
            self._emu = RetroWindow(core_path, str(rom.path))
            self._emu.destroyed.connect(self._on_emu_closed)
            self._emu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            self._emu.show()
        except Exception as exc:
            QMessageBox.critical(self, "Error al abrir juego", str(exc))
            self._on_emu_closed()

    def _on_emu_closed(self) -> None:
        self._emu = None
        self.pad = GamepadReader(self)
        self.pad.button_changed.connect(self._on_pad)
        self._refresh_pad_pill()


def main() -> None:
    app = QApplication(sys.argv)
    win = LauncherWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
