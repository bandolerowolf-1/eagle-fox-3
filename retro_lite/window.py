"""Ventana independiente del frontend libretro (PyQt6, sin navegador).

Uso desde la raiz del proyecto:
    python -m retro_lite.window RUTA/core_libretro.so RUTA/juego.rom

Teclas:  flechas = cruz   Z = B   X = A   A = Y   S = X   Q = L   W = R
         Enter = Start   Shift derecho / Backspace = Select
         F5 guarda estado   F7 carga estado   F1 reinicia   F11 pantalla completa
         Esc sale de pantalla completa (o cierra)
"""
from __future__ import annotations
from retro_lite.gamepad import GamepadReader
from retro_lite.bezel import EmulatorBezel

import argparse
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget

from .audio import AudioOutput
from .libretro import BTN, PIXEL_0RGB1555, PIXEL_RGB565, PIXEL_XRGB8888, Core, CoreError

DEFAULT_DATA = Path.home() / ".eaglefox" / "retro"

KEYMAP = {
    Qt.Key.Key_Up: "UP", Qt.Key.Key_Down: "DOWN", Qt.Key.Key_Left: "LEFT", Qt.Key.Key_Right: "RIGHT",
    Qt.Key.Key_Z: "B", Qt.Key.Key_X: "A", Qt.Key.Key_A: "Y", Qt.Key.Key_S: "X",
    Qt.Key.Key_Q: "L", Qt.Key.Key_W: "R", Qt.Key.Key_Return: "START", Qt.Key.Key_Enter: "START",
    Qt.Key.Key_Backspace: "SELECT", Qt.Key.Key_Shift: "SELECT",
}


KEYMAP2 = {  # teclado del jugador 2 (mano derecha); cambialo a tu gusto
    Qt.Key.Key_I: "UP", Qt.Key.Key_K: "DOWN", Qt.Key.Key_J: "LEFT", Qt.Key.Key_L: "RIGHT",
    Qt.Key.Key_N: "B", Qt.Key.Key_M: "A", Qt.Key.Key_H: "Y", Qt.Key.Key_U: "X",
    Qt.Key.Key_O: "L", Qt.Key.Key_P: "R", Qt.Key.Key_Period: "START", Qt.Key.Key_Comma: "SELECT",
}


class RetroWindow(QWidget):
    def __init__(self, core_path: str, rom_path: str, data_dir: Path = DEFAULT_DATA, theme: str = "batocera_hyper") -> None:
        super().__init__(None)
        self.setStyleSheet("background:#000;")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._closed = False
        self._audio: AudioOutput | None = None

        self.core = Core(core_path, data_dir / "system", data_dir / "saves")
        self.core.load_game(rom_path)

        self.setWindowTitle(f"{self.core.name} — {Path(rom_path).name} — EAGLE FOX 2")
        base_h = max(1, self.core.av.geometry.base_height)
        self.resize(int(base_h * 3 * self.core.aspect), base_h * 3)

        self._bezel = EmulatorBezel(theme, self.core.name)
        self._setup_audio()
        self._pad = GamepadReader(self)
        self._pad.player_button.connect(self._on_pad_player)
        self._pad.combo_quit.connect(self.close)
        self._acc = 0.0
        self._last = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(4)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ---------------------------------------------------------------- audio
    def _setup_audio(self) -> None:
        self._audio = AudioOutput(self.core.sample_rate)
        if self._audio.backend:
            print(f"retro_lite: audio por {self._audio.backend}", file=sys.stderr)
        else:
            print("retro_lite: SIN AUDIO ->", "; ".join(self._audio.errors), file=sys.stderr)
            print("retro_lite: para tener sonido instala:  pip install miniaudio", file=sys.stderr)

    def _push_audio(self) -> None:
        pcm = self.core.pop_audio()
        if pcm and self._audio is not None:
            self._audio.write(pcm)

    # ---------------------------------------------------------------- bucle
    def _tick_audio(self) -> None:
        """El audio manda: se emiten cuadros solo si el buffer esta bajo."""
        self._last = time.perf_counter()
        self._acc = 0.0
        a = self._audio
        target = a.rate * a.FRAME * 100 // 1000  # 100 ms
        ran = 0
        while a.buffered() < target and ran < 4:
            self.core.run()
            self._push_audio()
            ran += 1
        if ran:
            self.update()

    def _tick(self) -> None:
        if self._closed:
            return
        if self._audio is not None and self._audio.backend:
            self._tick_audio()
            return
        now = time.perf_counter()
        self._acc += now - self._last
        self._last = now
        step = 1.0 / self.core.fps
        ran = 0
        while self._acc >= step and ran < 4:
            self.core.run()
            self._acc -= step
            ran += 1
        if ran == 4:
            self._acc = 0.0  # nos quedamos atras: no intentes recuperar
        if ran:
            self._push_audio()
            self.update()

    # ---------------------------------------------------------------- video
    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        W, H = self.width(), self.height()
        pad_y = 18 if self._bezel.mode != 2 else 0
        avail_w = max(1, W - (36 if self._bezel.mode != 2 else 0))
        avail_h = max(1, H - pad_y * 2)
        ar = self.core.aspect or (4.0 / 3.0)
        tw, th = avail_w, int(avail_w / ar)
        if th > avail_h:
            th, tw = avail_h, int(avail_h * ar)
        game_rect = QRectF((W - tw) / 2, (H - th) / 2, tw, th)

        self._bezel.paint_background(p, W, H, game_rect)
        fr = self.core.frame
        if fr:
            data, w, h, pitch = fr
            fmt = {PIXEL_XRGB8888: QImage.Format.Format_RGB32,
                   PIXEL_RGB565: QImage.Format.Format_RGB16,
                   PIXEL_0RGB1555: QImage.Format.Format_RGB555}[self.core.pixel_format]
            img = QImage(data, w, h, pitch, fmt)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(game_rect, img)
        self._bezel.paint_overlay(p, W, H)


    # -------------------------------------------------------------- teclado
    def keyPressEvent(self, ev) -> None:
        if ev.isAutoRepeat():
            return
        k = ev.key()
        if k in KEYMAP:
            self.core.buttons.add(BTN[KEYMAP[k]])
        elif k in KEYMAP2:
            self.core.buttons2.add(BTN[KEYMAP2[k]])
        elif k == Qt.Key.Key_F5:
            self.core.save_state(0)
        elif k == Qt.Key.Key_F7:
            self.core.load_state(0)
        elif k == Qt.Key.Key_F1:
            self.core.reset()
        elif k == Qt.Key.Key_Tab:
            self._bezel.cycle_mode()
            self.update()
        elif k == Qt.Key.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif k == Qt.Key.Key_Escape:
            self.showNormal() if self.isFullScreen() else self.close()

    def keyReleaseEvent(self, ev) -> None:
        if ev.isAutoRepeat():
            return
        k = ev.key()
        if k in KEYMAP:
            self.core.buttons.discard(BTN[KEYMAP[k]])
        elif k in KEYMAP2:
            self.core.buttons2.discard(BTN[KEYMAP2[k]])

    def _enable_ff_from_start(self) -> None:
        self._fast_forward = True
        self.core.buttons.discard(BTN["START"])

    def _on_pad_player(self, player: int, name: str, pressed: bool) -> None:
        """Jugador 1 usa la logica de siempre; el jugador 2 va a core.buttons2."""
        if player == 0:
            self._on_pad_btn(name, pressed)
        elif player == 1 and name in BTN:
            if pressed:
                self.core.buttons2.add(BTN[name])
            else:
                self.core.buttons2.discard(BTN[name])

    def _on_pad_btn(self, name: str, pressed: bool) -> None:
        if name == "R2":
            self._fast_forward = pressed
            return
        if name in BTN:
            if pressed:
                self.core.buttons.add(BTN[name])
            else:
                self.core.buttons.discard(BTN[name])

    def focusOutEvent(self, ev) -> None:
        self.core.buttons.clear()  # evita botones "pegados" al cambiar de ventana
        self.core.buttons2.clear()
        super().focusOutEvent(ev)

    # --------------------------------------------------------------- cierre
    def closeEvent(self, ev) -> None:
        if hasattr(self, "_pad"):
            self._pad.close()
        if not self._closed:
            self._closed = True
            self._timer.stop()
            if self._audio is not None:
                self._audio.close()
            self.core.close()
        super().closeEvent(ev)


def main() -> int:
    ap = argparse.ArgumentParser(description="Frontend libretro de Eagle Fox")
    ap.add_argument("core", nargs="?", help="core libretro (.so/.dll)")
    ap.add_argument("rom", nargs="?", help="juego")
    ap.add_argument("--theme", default="batocera_hyper")
    ap.add_argument("--data", default=str(DEFAULT_DATA), help="carpeta de system/ y saves/")
    a = ap.parse_known_args()[0]

    app = QApplication(sys.argv)
    core, rom = a.core, a.rom
    if not core:
        core, _ = QFileDialog.getOpenFileName(None, "Elige un core libretro", str(Path.home()),
                                              "Cores (*.so *.dll *.dylib)")
    if not core:
        return 1
    if not rom:
        rom, _ = QFileDialog.getOpenFileName(None, "Elige un juego", str(Path.home()))
    if not rom:
        return 1
    try:
        win = RetroWindow(core, rom, Path(a.data), a.theme)
    except CoreError as e:
        QMessageBox.critical(None, "Retro", str(e))
        return 1
    win.show()
    win.setFocus()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
