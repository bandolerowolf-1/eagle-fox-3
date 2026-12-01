import json, random, subprocess, sys
from pathlib import Path
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication, QInputDialog, QMainWindow, QMessageBox, QWidget,
)
from retro_lite.es_theme_bridge import (
    ES_THEMES_DIR, FEATURED_BATOCERA_THEMES, BatoceraThemePack,
    discover_es_themes, install_from_zip_or_url,
)
from retro_lite.gamepad import GamepadReader, save_bindings
from retro_lite.scanner import DEFAULT_CORES, DEFAULT_ROMS, RomEntry, scan_library

THEMES_DIR = Path(__file__).parent / "themes"
MEDIA_DIR = Path.home() / ".eaglefox/media"

SYSTEM_PALETTE = {
    "ARCADE": ("ARCADE / NEO GEO", "#ff9f1c", "#ff2a85"),
    "SNES":   ("SUPER NINTENDO",   "#7b2cbf", "#00bbf9"),
    "NES":    ("NINTENDO NES",     "#e63946", "#ffb703"),
    "PS1":    ("PLAYSTATION 1",    "#3a86ff", "#00f5d4"),
    "PSP":    ("PLAYSTATION PSP",  "#4361ee", "#7209b7"),
    "SEGA":   ("SEGA GENESIS",     "#0077b6", "#00b4d8"),
    "ALL":    ("TODOS LOS JUEGOS", "#107c10", "#2ee62e"),
}


def find_artwork(rom: RomEntry) -> QPixmap | None:
    stem = rom.path.stem.lower()
    clean = rom.title.lower()
    for folder in (MEDIA_DIR / "covers", DEFAULT_ROMS):
        if not folder.is_dir():
            continue
        for ext in (".png", ".jpg", ".jpeg"):
            for cand in (stem + ext, clean + ext):
                p = folder / cand
                if p.is_file():
                    pm = QPixmap(str(p))
                    if not pm.isNull():
                        return pm
    return None


class BatoceraCanvas(QWidget):
    _dialog = None  # cuadro Yes/No abierto (para manejarlo con el mando)
    _bar_focus = -1  # -1 = foco en la lista; 0..3 = SALIR, APAGAR, MAPEAR, ACTUALIZAR
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.roms: list[RomEntry] = []
        self.systems: list[tuple[str, str, list[RomEntry]]] = []
        self.mode = "SYSTEMS"
        self.sys_idx = 0
        self.game_idx = 0
        self.wheel_offset = 0.0

        self.theme_entries: list[tuple[str, str | BatoceraThemePack]] = []
        self.theme_idx = 0
        self.theme_cfg: dict = {}
        self.es_pack: BatoceraThemePack | None = None
        self.bg_pix: QPixmap | None = None
        self.render_pix: QPixmap | None = None
        self._pix_cache: dict[str, QPixmap | None] = {}
        self._last_visual_key = ""

        self._proc: subprocess.Popen | None = None
        self.pad_connected = False
        self._btn_exit_rect = QRectF()
        self._btn_off_rect = QRectF()
        self._btn_map_rect = QRectF()
        self._wiz_steps = [
            ("UP", "Cruceta / Stick ARRIBA"),
            ("DOWN", "Cruceta / Stick ABAJO"),
            ("LEFT", "Cruceta / Stick IZQUIERDA"),
            ("RIGHT", "Cruceta / Stick DERECHA"),
            ("B", "Boton B (Abajo / Aceptar)"),
            ("A", "Boton A (Derecha / Volver)"),
            ("Y", "Boton Y (Izquierda)"),
            ("X", "Boton X (Arriba)"),
            ("L", "Boton L1 (Hombro Izquierdo)"),
            ("R", "Boton R1 (Hombro Derecho)"),
            ("SELECT", "Boton SELECT (Creditos)"),
            ("START", "Boton START (Iniciar / Pausa)"),
            ("R2", "Boton TURBO / ACELERAR (R2 o L2)"),
        ]
        self._wiz_idx = -1
        self._wiz_data: dict[str, str] = {}
        self._last_nav_ms = 0
        self._btn_exit_rect = QRectF()
        self._btn_off_rect = QRectF()

        self._anim = QTimer(self)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._tick_anim)
        self._anim.start()

        self._proc_timer = QTimer(self)
        self._proc_timer.setInterval(400)
        self._proc_timer.timeout.connect(self._check_proc)
        self._proc_timer.start()

        self.pad = GamepadReader(self)
        self.pad.button_changed.connect(self._on_pad)
        self.pad.raw_input.connect(self._on_raw_pad)
        self.reload_all()

    def _cached_pix(self, path: Path | None) -> QPixmap | None:
        if not path:
            return None
        k = str(path)
        if k not in self._pix_cache:
            pm = QPixmap(k)
            self._pix_cache[k] = None if pm.isNull() else pm
        return self._pix_cache[k]

    def reload_all(self) -> None:
        self._load_themes()
        self.roms, _ = scan_library(DEFAULT_ROMS, DEFAULT_CORES)
        grouped: dict[str, list[RomEntry]] = {}
        for r in self.roms:
            grouped.setdefault(r.system, []).append(r)

        self.systems = []
        if self.roms:
            self.systems.append(("ALL", "TODOS LOS JUEGOS", self.roms))
        for sid in sorted(grouped.keys()):
            label = SYSTEM_PALETTE.get(sid, (sid, "#107c10", "#2ee62e"))[0]
            self.systems.append((sid, label, grouped[sid]))

        self.sys_idx = min(self.sys_idx, max(0, len(self.systems) - 1))
        self.game_idx = 0
        self.wheel_offset = float(self.sys_idx)
        self._last_visual_key = ""
        self.update()

    def _load_themes(self) -> None:
        THEMES_DIR.mkdir(parents=True, exist_ok=True)
        entries: list[tuple[str, str | BatoceraThemePack]] = []
        for p in sorted(THEMES_DIR.glob("*.json")):
            entries.append((p.stem, str(p)))
        for pack in discover_es_themes(ES_THEMES_DIR):
            entries.append((f"[ES] {pack.name}", pack))
        if not entries:
            entries.append(("batocera_hyper", ""))
        self.theme_entries = entries
        self.theme_idx %= len(self.theme_entries)
        self._apply_theme_index(self.theme_idx)

    def _apply_theme_index(self, idx: int) -> None:
        label, payload = self.theme_entries[idx]
        self._last_visual_key = ""
        if isinstance(payload, BatoceraThemePack):
            self.es_pack = payload
            self.theme_cfg = {"name": label}
        else:
            self.es_pack = None
            p = Path(payload) if payload else None
            if p and p.is_file():
                self.theme_cfg = json.loads(p.read_text(encoding="utf-8"))
            else:
                self.theme_cfg = {"name": label}
        self.update()

    def _sync_system_visuals(self, sys_id: str) -> None:
        key = f"{self.theme_idx}:{sys_id}"
        if key == self._last_visual_key:
            return
        self._last_visual_key = key
        if self.es_pack:
            assets = self.es_pack.systems.get(sys_id) or self.es_pack.systems.get("ALL")
            self.bg_pix = self._cached_pix(assets.bg if assets else None)
            self.render_pix = self._cached_pix(assets.render if assets else None)
        else:
            bg = self.theme_cfg.get("background", "")
            self.bg_pix = self._cached_pix(THEMES_DIR / bg) if bg else None
            rnd = self.theme_cfg.get("render", "")
            self.render_pix = self._cached_pix(THEMES_DIR / rnd) if rnd else None

    def _tick_anim(self) -> None:
        self.pad_connected = len(self.pad.connected_devices) > 0
        target = float(self.sys_idx if self.mode == "SYSTEMS" else self.game_idx)
        diff = target - self.wheel_offset
        if abs(diff) > 0.005:
            self.wheel_offset += diff * 0.22
            self.update()

    def _check_proc(self) -> None:
        if self._proc is not None and self._proc.poll() is not None:
            self._proc = None
            win = self.window()
            if win:
                win.showFullScreen()
                win.raise_()
                win.activateWindow()

    def _current_games(self) -> list[RomEntry]:
        return self.systems[self.sys_idx][2] if self.systems else []

    def _get_art(self, rom: RomEntry) -> QPixmap | None:
        key = f"rom:{rom.path}"
        if key not in self._pix_cache:
            self._pix_cache[key] = find_artwork(rom)
        return self._pix_cache[key]

    def _move(self, delta: int) -> None:
        if self.mode == "SYSTEMS" and self.systems:
            self.sys_idx = (self.sys_idx + delta) % len(self.systems)
        elif self.mode == "GAMES":
            games = self._current_games()
            if games:
                self.game_idx = (self.game_idx + delta) % len(games)
        self.update()

    def _select(self) -> None:
        if not self.systems:
            return
        if self.mode == "SYSTEMS":
            self.mode = "GAMES"
            self.game_idx = 0
            self.wheel_offset = 0.0
            self.update()
        else:
            self._launch_current()

    def _back(self) -> None:
        if self.mode == "GAMES":
            self.mode = "SYSTEMS"
            self.wheel_offset = float(self.sys_idx)
            self.update()

    def _random_pick(self) -> None:
        if self.mode == "SYSTEMS" and self.systems:
            self.sys_idx = random.randrange(len(self.systems))
        elif self.mode == "GAMES":
            games = self._current_games()
            if games:
                self.game_idx = random.randrange(len(games))
        self.update()

    def _quick_search(self) -> None:
        txt, ok = QInputDialog.getText(self, "Busqueda rapida", "Nombre del juego:")
        if not ok or not txt.strip():
            return
        q = txt.strip().lower()
        for i, r in enumerate(self.roms):
            if q in r.title.lower():
                self.sys_idx = 0
                self.mode = "GAMES"
                self.game_idx = i
                self.wheel_offset = float(i)
                self.update()
                return

    def _install_batocera_theme_dialog(self) -> None:
        opts = list(FEATURED_BATOCERA_THEMES.keys())
        choice, ok = QInputDialog.getItem(
            self,
            "Instalar tema de batocera.org/themes",
            "Elige un tema (o pega URL de GitHub abajo):",
            opts, 0, True,
        )
        if not ok or not choice.strip():
            return
        try:
            install_from_zip_or_url(choice.strip())
            self._load_themes()
            self.theme_idx = len(self.theme_entries) - 1
            self._apply_theme_index(self.theme_idx)
        except Exception as exc:
            QMessageBox.warning(self, "No se pudo descargar", str(exc))

    def _cycle_theme(self) -> None:
        if self.theme_entries:
            self.theme_idx = (self.theme_idx + 1) % len(self.theme_entries)
            self._apply_theme_index(self.theme_idx)

    def _launch_current(self) -> None:
        games = self._current_games()
        if not games or self._proc is not None:
            return
        rom = games[self.game_idx]
        if not rom.default_core:
            QMessageBox.warning(self, "Sin core", f"No hay core compatible para {rom.title}")
            return
        self._proc = subprocess.Popen(
            [sys.executable, *(["--retro-run"] if getattr(sys, "frozen", False) else ["-m", "retro_lite.run"]), str(rom.default_core.path), str(rom.path), "--system", rom.system, "--theme", self.theme_entries[self.theme_idx][0]]
        )
        win = self.window()
        if win:
            win.hide()

    def _start_wizard(self) -> None:
        if not self.pad.connected_devices:
            QMessageBox.warning(self, "Sin mando", "Conecta primero tu control USB.")
            return
        self._wiz_idx = 0
        self._wiz_data = {}
        self.update()

    def _on_raw_pad(self, code: str) -> None:
        if self._wiz_idx < 0:
            return
        if code in self._wiz_data:
            return  # evita doble lectura del mismo eje/boton
        target_btn, _ = self._wiz_steps[self._wiz_idx]
        self._wiz_data[code] = target_btn
        self._wiz_idx += 1
        if self._wiz_idx >= len(self._wiz_steps):
            save_bindings(self._wiz_data)
            self.pad.reload_bindings()
            self._wiz_idx = -1
        self.update()

    def _on_pad(self, btn: str, pressed: bool) -> None:
        if not pressed or self._proc is not None or self._wiz_idx >= 0:
            return
        if self._dialog is not None:
            self._dialog_pad(btn)
            return
        import time
        now_ms = int(time.monotonic() * 1000)
        if btn in ("UP", "DOWN", "LEFT", "RIGHT"):
            if now_ms - self._last_nav_ms < 140:
                return
            self._last_nav_ms = now_ms
        if not pressed or self._proc is not None:
            return
        if self._bar_focus >= 0:
            self._bar_nav(btn)
            return
        if btn == "L" or (btn == "UP" and self._at_top()):
            self._bar_focus = 0
            self.update()
            return
        if btn == "DOWN":
            self._move(1)
        elif btn == "UP":
            self._move(-1)
        elif btn == "RIGHT":
            self._move(3)
        elif btn == "LEFT":
            self._move(-3)
        elif btn == "A":
            self._select()
        elif btn == "B":
            self._back()
        elif btn == "X":
            self._random_pick()
        elif btn == "Y":
            self._cycle_theme()
        elif btn == "START":
            self._install_batocera_theme_dialog()
        elif btn == "SELECT":
            self._confirm_exit()

    def _bar_actions(self):
        return [self._confirm_exit, self._confirm_poweroff, self._start_wizard]

    def _at_top(self) -> bool:
        idx = self.game_idx if self.mode == "GAMES" else self.sys_idx
        return idx <= 0

    def _bar_nav(self, name: str) -> None:
        """Barra superior: izquierda/derecha mueven, A activa, B o abajo vuelven a la lista."""
        if name == "LEFT":
            self._bar_focus = max(0, self._bar_focus - 1)
        elif name == "RIGHT":
            self._bar_focus = min(2, self._bar_focus + 1)
        elif name == "A":
            act = self._bar_actions()[self._bar_focus]
            self._bar_focus = -1
            self.update()
            act()
            return
        elif name in ("B", "DOWN", "L"):
            self._bar_focus = -1
        self.update()

    def _bar_key(self, k) -> None:
        m = {Qt.Key.Key_Left: "LEFT", Qt.Key.Key_Right: "RIGHT", Qt.Key.Key_Return: "A",
             Qt.Key.Key_Enter: "A", Qt.Key.Key_Z: "A", Qt.Key.Key_Down: "B",
             Qt.Key.Key_Escape: "B", Qt.Key.Key_Backspace: "B", Qt.Key.Key_X: "B"}
        if k in m:
            self._bar_nav(m[k])

    def _refresh_roms(self) -> None:
        """Vuelve a escanear ~/ROMS sin cerrar el emulador; conserva el sistema abierto."""
        old = self.systems[self.sys_idx][0] if self.systems and 0 <= self.sys_idx < len(self.systems) else None
        try:
            self.reload_all()
        except Exception as e:
            QMessageBox.warning(self, "Actualizar ROMs", f"No se pudo escanear: {e}")
            return
        if old is not None:
            for i, sysrow in enumerate(self.systems):
                if sysrow[0] == old:
                    self.sys_idx = i
                    self.wheel_offset = float(i)
                    break
        self.update()

    def _ask(self, title: str, text: str):
        """Pregunta Yes/No. Empieza en No; se maneja con el mando (ver _dialog_pad)."""
        from PyQt6.QtCore import QTimer
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        box.setIcon(QMessageBox.Icon.Question)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setStyleSheet("QPushButton:focus { border: 3px solid #ff9800; font-weight: bold; }")
        self._dialog = box
        # el cuadro se abre desde dentro del timer del mando: este timer propio
        # sigue leyendo el mando mientras el cuadro esta abierto
        tm = QTimer(box)
        tm.timeout.connect(self.pad._poll)
        tm.start(16)
        try:
            return QMessageBox.StandardButton(box.exec())
        finally:
            tm.stop()
            self._dialog = None

    def _dialog_pad(self, btn: str) -> None:
        from PyQt6.QtCore import QEvent
        from PyQt6.QtGui import QKeyEvent
        from PyQt6.QtWidgets import QPushButton
        box = self._dialog
        atras = ("LEFT", "UP", "L", "L2")
        adelante = ("RIGHT", "DOWN", "R", "R2")
        if btn in atras or btn in adelante:
            if btn in atras:
                tecla, mod = Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier
            else:
                tecla, mod = Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier
            for tipo in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QApplication.sendEvent(box, QKeyEvent(tipo, tecla, mod))
        elif btn == "A":
            w = box.focusWidget()
            if isinstance(w, QPushButton):
                w.click()
            else:
                box.button(QMessageBox.StandardButton.No).click()
        elif btn == "B":
            box.button(QMessageBox.StandardButton.No).click()

    def _confirm_exit(self) -> None:
        r = self._ask("Salir", "¿Cerrar EAGLE FOX 2 y volver al escritorio?")
        if r == QMessageBox.StandardButton.Yes:
            self.window().close()

    def _confirm_poweroff(self) -> None:
        r = self._ask("Apagar equipo", "¿Seguro que deseas apagar la PC ahora?")
        if r == QMessageBox.StandardButton.Yes:
            subprocess.Popen(["systemctl", "poweroff"])

    def mousePressEvent(self, ev) -> None:
        pos = ev.position()
        if self._btn_exit_rect.contains(pos):
            self._confirm_exit()
        elif self._btn_off_rect.contains(pos):
            self._confirm_poweroff()
        elif self._btn_map_rect.contains(pos):
            self._start_wizard()
        elif btn == "SELECT":
            self._confirm_exit()

    def _refresh_roms(self) -> None:
        """Vuelve a escanear ~/ROMS sin cerrar el emulador; conserva el sistema abierto."""
        old = self.systems[self.sys_idx][0] if self.systems and 0 <= self.sys_idx < len(self.systems) else None
        try:
            self.reload_all()
        except Exception as e:
            QMessageBox.warning(self, "Actualizar ROMs", f"No se pudo escanear: {e}")
            return
        if old is not None:
            for i, sysrow in enumerate(self.systems):
                if sysrow[0] == old:
                    self.sys_idx = i
                    self.wheel_offset = float(i)
                    break
        self.update()

    def _confirm_exit(self) -> None:
        r = self._ask("Salir", "¿Cerrar EAGLE FOX 2 y volver al escritorio?")
        if r == QMessageBox.StandardButton.Yes:
            self.window().close()

    def _confirm_poweroff(self) -> None:
        r = self._ask("Apagar equipo", "¿Seguro que deseas apagar la PC ahora?")
        if r == QMessageBox.StandardButton.Yes:
            subprocess.Popen(["systemctl", "poweroff"])

    def mousePressEvent(self, ev) -> None:
        pos = ev.position()
        if self._btn_exit_rect.contains(pos):
            self._confirm_exit()
        elif self._btn_off_rect.contains(pos):
            self._confirm_poweroff()

    def keyPressEvent(self, ev) -> None:
        k = ev.key()
        if self._wiz_idx >= 0:
            if k == Qt.Key.Key_Escape:
                self._wiz_idx = -1
                self.update()
            return
        if self._bar_focus >= 0:
            self._bar_key(k)
            return
        if k == Qt.Key.Key_Up and self._at_top():
            self._bar_focus = 0
            self.update()
            return
        if k == Qt.Key.Key_F5:
            self._refresh_roms()
            return
        if k == Qt.Key.Key_M:
            self._start_wizard()
            return
        if k == Qt.Key.Key_Down:
            self._move(1)
        elif k == Qt.Key.Key_Up:
            self._move(-1)
        elif k == Qt.Key.Key_Right:
            self._move(5)
        elif k == Qt.Key.Key_Left:
            self._move(-5)
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Z):
            self._select()
        elif k in (Qt.Key.Key_Escape, Qt.Key.Key_Backspace, Qt.Key.Key_X):
            self._back() if self.mode == "GAMES" else self.window().close()
        elif k == Qt.Key.Key_R:
            self._random_pick()
        elif k == Qt.Key.Key_F:
            self._quick_search()
        elif k == Qt.Key.Key_T:
            self._cycle_theme()
        elif k == Qt.Key.Key_I:
            self._install_batocera_theme_dialog()
        elif k == Qt.Key.Key_F11:
            w = self.window()
            w.showNormal() if w.isFullScreen() else w.showFullScreen()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        W, H = self.width(), self.height()

        sys_id = self.systems[self.sys_idx][0] if self.systems else "ALL"
        self._sync_system_visuals(sys_id)
        _, c1, c2 = SYSTEM_PALETTE.get(sys_id, ("EAGLE FOX 2", "#ff9f1c", "#00f5d4"))
        es_accent = self.es_pack.systems.get(sys_id).accent if (self.es_pack and sys_id in self.es_pack.systems) else None
        accent = QColor(self.theme_cfg.get("accent") or es_accent or c1)
        accent2 = QColor(self.theme_cfg.get("accent2") or c2)

        # 1. Fondo con profundidad y rejilla retro sutil
        if self.bg_pix:
            p.drawPixmap(self.rect(), self.bg_pix)
            p.fillRect(self.rect(), QColor(5, 8, 16, 130))
        else:
            grad = QLinearGradient(0, 0, W, H)
            grad.setColorAt(0.0, QColor(self.theme_cfg.get("bg_top", "#090e1c")))
            grad.setColorAt(0.5, QColor(self.theme_cfg.get("bg_bottom", "#141d33")))
            grad.setColorAt(1.0, accent.darker(360))
            p.fillRect(self.rect(), grad)

            # Rejilla estilo piso retro en el tercio inferior
            horizon = H * 0.68
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 38), 1))
            for i in range(1, 8):
                gy = horizon + (H - horizon) * (i / 7.0) ** 1.4
                p.drawLine(0, int(gy), W, int(gy))
            for gx in range(-6, 14):
                x_top = W * 0.38 + gx * 55
                x_bot = W * 0.38 + gx * 165
                p.drawLine(int(x_top), int(horizon), int(x_bot), H)

        # Halo de luz ambiental
        glow = QLinearGradient(W * 0.12, H * 0.1, W * 0.62, H * 0.85)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 65))
        glow.setColorAt(0.6, QColor(accent2.red(), accent2.green(), accent2.blue(), 25))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), glow)

        # 2. Marco de pantalla arcade con sombra, doble bisel y reflejo de cristal
        scr = QRectF(W * 0.13, H * 0.16, W * 0.49, H * 0.60)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 140))
        p.drawRoundedRect(scr.translated(8, 10), 22, 22)

        bezel = QLinearGradient(scr.topLeft(), scr.bottomRight())
        bezel.setColorAt(0.0, QColor(36, 44, 64, 245))
        bezel.setColorAt(1.0, QColor(12, 16, 26, 245))
        p.setPen(QPen(accent, 3.5))
        p.setBrush(bezel)
        p.drawRoundedRect(scr, 20, 20)

        inner = scr.adjusted(14, 14, -14, -14)
        p.setPen(QPen(QColor(accent2.red(), accent2.green(), accent2.blue(), 130), 1.5))
        p.setBrush(QColor(7, 10, 18, 240))
        p.drawRoundedRect(inner, 12, 12)

        games = self._current_games()
        cur_rom = games[max(0, min(self.game_idx, len(games) - 1))] if games else None
        art = self._get_art(cur_rom) if cur_rom else None
        if art:
            scaled = art.scaled(int(inner.width() - 12), int(inner.height() - 12),
                                Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
            ax = inner.x() + (inner.width() - scaled.width()) / 2
            ay = inner.y() + (inner.height() - scaled.height()) / 2
            p.drawPixmap(QPointF(ax, ay), scaled)
        else:
            p.setPen(accent2)
            p.setFont(QFont("Ubuntu", 26, QFont.Weight.Black))
            big_txt = self.systems[self.sys_idx][1] if (self.mode == "SYSTEMS" and self.systems) else (cur_rom.title if cur_rom else "SIN ROMS")
            p.drawText(inner.adjusted(20, 0, -20, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, big_txt)

        # Reflejo diagonal de cristal
        shine = QPainterPath()
        shine.moveTo(inner.left() + 12, inner.top())
        shine.lineTo(inner.left() + inner.width() * 0.42, inner.top())
        shine.lineTo(inner.left() + inner.width() * 0.14, inner.bottom())
        shine.lineTo(inner.left(), inner.bottom())
        shine.closeSubpath()
        p.fillPath(shine, QColor(255, 255, 255, 14))

        # 3. Banner superior con doble linea y subtitulo de sistema
        banner = QRectF(W * 0.15, H * 0.045, W * 0.45, H * 0.095)
        bgrad = QLinearGradient(banner.topLeft(), banner.bottomLeft())
        bgrad.setColorAt(0.0, QColor(22, 28, 46, 235))
        bgrad.setColorAt(1.0, QColor(10, 14, 24, 235))
        p.setPen(QPen(accent2, 2.5))
        p.setBrush(bgrad)
        p.drawRoundedRect(banner, 14, 14)

        p.setPen(accent)
        p.setFont(QFont("Ubuntu", 9, QFont.Weight.Bold))
        sub_lbl = "COLECCION" if self.mode == "SYSTEMS" else (cur_rom.system_label.upper() if cur_rom else "EAGLE FOX 2")
        p.drawText(banner.adjusted(14, 5, -14, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter, sub_lbl)

        p.setPen(QColor("#ffffff"))
        p.setFont(QFont("Ubuntu", 17, QFont.Weight.Black))
        top_title = self.systems[self.sys_idx][1] if (self.mode == "SYSTEMS" and self.systems) else (cur_rom.title if cur_rom else "EAGLE FOX 2")
        p.drawText(banner.adjusted(16, 16, -16, -4), Qt.AlignmentFlag.AlignCenter, top_title)

        # 4. Pastilla inferior de informacion (juegos / core / peso)
        pill = QRectF(W * 0.21, H * 0.78, W * 0.33, H * 0.062)
        p.setPen(QPen(accent, 2))
        p.setBrush(QColor(12, 16, 28, 240))
        p.drawRoundedRect(pill, 14, 14)
        p.setPen(QColor("#f0f6ff"))
        p.setFont(QFont("Ubuntu", 12, QFont.Weight.Bold))
        if self.mode == "SYSTEMS":
            pill_txt = f"★  {len(games)} JUEGOS DISPONIBLES"
        else:
            core_name = cur_rom.default_core.id.upper() if (cur_rom and cur_rom.default_core) else "AUTO"
            sz = f"{cur_rom.size_mb:.1f} MB" if cur_rom else ""
            pill_txt = f"{self.game_idx + 1}/{len(games)}   •   CORE: {core_name}   •   {sz}"
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, pill_txt)

        # Render de personaje opcional
        if self.render_pix:
            rh = int(H * 0.80)
            rscaled = self.render_pix.scaledToHeight(rh, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(QPointF(W * 0.005, H - rh - 40), rscaled)

        # 5. Ruleta curva derecha con escala dinamica y badges por consola
        wheel_x = W * 0.65
        wheel_w = W * 0.35
        wheel_bg = QPainterPath()
        wheel_bg.moveTo(W, 0)
        wheel_bg.lineTo(wheel_x + wheel_w * 0.36, 0)
        wheel_bg.quadTo(wheel_x - 36, H * 0.5, wheel_x + wheel_w * 0.36, H)
        wheel_bg.lineTo(W, H)
        wheel_bg.closeSubpath()
        p.fillPath(wheel_bg, QColor(8, 12, 22, 225))
        p.setPen(QPen(accent, 3.5))
        p.drawPath(wheel_bg)

        total = len(self.systems) if self.mode == "SYSTEMS" else len(games)
        if total > 0:
            center_y = H * 0.49
            for slot in range(-4, 5):
                idx = (int(round(self.wheel_offset)) + slot) % total
                frac = slot - (self.wheel_offset - round(self.wheel_offset))
                dist = abs(frac)
                y = center_y + frac * (H * 0.095)
                curve_x = wheel_x + 22 + (frac * frac) * 15
                is_sel = (slot == 0)
                scale = max(0.78, 1.06 - dist * 0.07)
                cap_w = wheel_w * 0.84 * scale
                cap_h = H * 0.078 * scale
                rect = QRectF(curve_x, y - cap_h / 2, cap_w, cap_h)

                alpha = int(max(115, 250 - dist * 34))
                if is_sel:
                    cgrad = QLinearGradient(rect.topLeft(), rect.bottomRight())
                    cgrad.setColorAt(0.0, accent)
                    cgrad.setColorAt(1.0, accent2.darker(130))
                    p.setBrush(cgrad)
                    p.setPen(QPen(QColor("#ffffff"), 2.5))
                else:
                    p.setBrush(QColor(20, 26, 44, alpha))
                    p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), alpha), 1.5))
                p.drawRoundedRect(rect, cap_h / 2, cap_h / 2)

                logo_pm = None
                if self.mode == "SYSTEMS" and self.es_pack:
                    s_id = self.systems[idx][0]
                    s_assets = self.es_pack.systems.get(s_id)
                    logo_pm = self._cached_pix(s_assets.logo if s_assets else None)

                if logo_pm:
                    lscaled = logo_pm.scaled(int(cap_w * 0.78), int(cap_h * 0.78),
                                             Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
                    lx = rect.x() + (rect.width() - lscaled.width()) / 2
                    ly = rect.y() + (rect.height() - lscaled.height()) / 2
                    p.drawPixmap(QPointF(lx, ly), lscaled)
                else:
                    # Badge izquierdo con siglas de consola
                    tag = self.systems[idx][0] if self.mode == "SYSTEMS" else games[idx].system
                    _, sc1, _ = SYSTEM_PALETTE.get(tag, ("", "#107c10", "#2ee62e"))
                    badge = QRectF(rect.x() + 10, rect.y() + cap_h * 0.18, 66, cap_h * 0.64)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(10, 14, 24, 210) if is_sel else QColor(sc1))
                    p.drawRoundedRect(badge, badge.height() / 2, badge.height() / 2)
                    p.setPen(QColor("#ffffff"))
                    p.setFont(QFont("Ubuntu", 9, QFont.Weight.Black))
                    p.drawText(badge, Qt.AlignmentFlag.AlignCenter, tag)

                    label_txt = self.systems[idx][1] if self.mode == "SYSTEMS" else games[idx].title
                    p.setPen(QColor("#ffffff") if is_sel else QColor(225, 235, 255, alpha))
                    p.setFont(QFont("Ubuntu", 13 if is_sel else 11, QFont.Weight.Bold))
                    p.drawText(rect.adjusted(84, 0, -14, 0),
                               Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                               label_txt)

        # 6. Botones superiores izquierdos: SALIR y APAGAR
        self._btn_exit_rect = QRectF(16, 12, 108, 32)
        p.setPen(QPen(QColor("#ffb703"), 2))
        p.setBrush(QColor(25, 22, 15, 235))
        p.drawRoundedRect(self._btn_exit_rect, 10, 10)
        p.setPen(QColor("#ffd166"))
        p.setFont(QFont("Ubuntu", 10, QFont.Weight.Bold))
        p.drawText(self._btn_exit_rect, Qt.AlignmentFlag.AlignCenter, "⏻ SALIR")

        self._btn_off_rect = QRectF(132, 12, 118, 32)
        p.setPen(QPen(QColor("#ff2a55"), 2))
        p.setBrush(QColor(35, 12, 18, 235))
        p.drawRoundedRect(self._btn_off_rect, 10, 10)
        p.setPen(QColor("#ff758f"))
        p.drawText(self._btn_off_rect, Qt.AlignmentFlag.AlignCenter, "⏻ APAGAR")

        self._btn_map_rect = QRectF(258, 12, 165, 32)
        p.setPen(QPen(QColor("#00f5d4"), 2))
        p.setBrush(QColor(12, 26, 36, 235))
        p.drawRoundedRect(self._btn_map_rect, 10, 10)
        p.setPen(QColor("#80ffea"))
        p.drawText(self._btn_map_rect, Qt.AlignmentFlag.AlignCenter, "🎮 MAPEAR (M)")

        if self._bar_focus >= 0:  # resalta el boton elegido con el mando o el teclado
            rects = [self._btn_exit_rect, self._btn_off_rect, self._btn_map_rect]
            p.setPen(QPen(QColor("#ffffff"), 4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rects[self._bar_focus].adjusted(-3, -3, 3, 3), 12, 12)

        # Pastilla HUD superior derecha
        hud = QRectF(W - 390, 12, 376, 32)
        p.setPen(QPen(QColor(accent2.red(), accent2.green(), accent2.blue(), 140), 1.5))
        p.setBrush(QColor(10, 14, 24, 220))
        p.drawRoundedRect(hud, 10, 10)
        p.setPen(QColor("#e2eeff"))
        p.setFont(QFont("Ubuntu", 10, QFont.Weight.Bold))
        pad_txt = "🎮 MANDO USB" if self.pad_connected else "⌨ TECLADO"
        skin_txt = self.theme_cfg.get("name", self.theme_entries[self.theme_idx][0])
        p.drawText(hud, Qt.AlignmentFlag.AlignCenter, f"{pad_txt}   |   SKIN: {skin_txt}")

        # 7. Barra inferior con botones de color estilo Xbox / Batocera
        bar_h = 42
        bar = QRectF(0, H - bar_h, W, bar_h)
        p.fillRect(bar, QColor(self.theme_cfg.get("bar_bg", "#070a10")))
        p.setPen(QPen(accent, 2))
        p.drawLine(0, int(H - bar_h), W, int(H - bar_h))

        hints = [
            ("A", "#2ec4b6", "ENTRAR"),
            ("B", "#e71d36", "VOLVER"),
            ("X", "#3a86ff", "ALEATORIO (R)"),
            ("Y", "#ffbe0b", "SKIN (T)"),
            ("START", "#8338ec", "TEMAS BATOCERA (I)"),
            ("F", "#00bbf9", "BUSCAR"),
            ("SEL+START", "#ff2a85", "SALIR JUEGO"),
        ]
        bx = 22.0
        for key_lbl, col_hex, desc in hints:
            bw = max(24.0, len(key_lbl) * 9.5 + 14)
            brect = QRectF(bx, H - bar_h + 9, bw, 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col_hex))
            p.drawRoundedRect(brect, 12, 12)
            p.setPen(QColor("#ffffff"))
            p.setFont(QFont("Ubuntu", 9, QFont.Weight.Black))
            p.drawText(brect, Qt.AlignmentFlag.AlignCenter, key_lbl)
            bx += bw + 7

            p.setPen(QColor("#dce6f7"))
            p.setFont(QFont("Ubuntu", 10, QFont.Weight.Bold))
            tw = len(desc) * 8 + 18
            p.drawText(QRectF(bx, H - bar_h, tw, bar_h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, desc)
            bx += tw


        # Overlay asistente de calibracion de control USB
        if self._wiz_idx >= 0:
            p.fillRect(0, 0, W, H, QColor(0, 0, 0, 205))
            box = QRectF(W * 0.24, H * 0.30, W * 0.52, H * 0.36)
            p.setPen(QPen(QColor("#00f5d4"), 3))
            p.setBrush(QColor(14, 20, 34, 248))
            p.drawRoundedRect(box, 18, 18)

            _, label = self._wiz_steps[self._wiz_idx]
            p.setPen(QColor("#ffbe0b"))
            p.setFont(QFont("Ubuntu", 12, QFont.Weight.Bold))
            p.drawText(box.adjusted(20, 24, -20, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter,
                       f"CONFIGURAR CONTROL USB  ({self._wiz_idx + 1}/{len(self._wiz_steps)})")

            p.setPen(QColor("#ffffff"))
            p.setFont(QFont("Ubuntu", 22, QFont.Weight.Black))
            p.drawText(box.adjusted(20, 70, -20, -50), Qt.AlignmentFlag.AlignCenter,
                       f"Presiona:\n{label}")

            p.setPen(QColor("#9eb3d6"))
            p.setFont(QFont("Ubuntu", 10))
            p.drawText(box.adjusted(20, 0, -20, -18), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
                       "Presiona ESC en el teclado para cancelar")


class BatoceraWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("EAGLE FOX 2 — Batocera Mode")
        self.canvas = BatoceraCanvas(self)
        self.setCentralWidget(self.canvas)


def main() -> None:
    app = QApplication(sys.argv)
    w = BatoceraWindow()
    if "--ventana" in sys.argv:
        w.resize(1100, 650)
        w.show()
    else:
        w.showFullScreen()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
