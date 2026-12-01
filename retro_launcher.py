"""Boton "Retro" del navegador: abre la consola retro_lite en una ventana flotante
(proceso aparte: si un juego falla, el navegador no se cae)."""
import os
import sys

from PyQt6.QtCore import QProcess
from PyQt6.QtWidgets import QPushButton


class RetroButton(QPushButton):
    def __init__(self, parent=None) -> None:
        super().__init__("Games", parent)
        self.setToolTip("Abrir la consola de juegos en una ventana flotante")
        self._proc = None
        self.clicked.connect(self.abrir)

    def _corriendo(self) -> bool:
        return self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning

    def abrir(self) -> None:
        if self._corriendo():
            return  # ya esta abierta
        p = QProcess(self)
        if getattr(sys, "frozen", False):
            # programa empaquetado (.deb): se re-invoca a si mismo (requiere el gancho --retro en main.py)
            prog, args = sys.executable, ["--retro", "--ventana"]
        else:
            base = os.path.dirname(os.path.abspath(__file__))
            p.setWorkingDirectory(base)
            prog, args = sys.executable, ["-m", "retro_lite", "--ventana"]
        p.start(prog, args)
        self._proc = p

    def shutdown(self) -> None:
        if self._corriendo():
            self._proc.terminate()
            if not self._proc.waitForFinished(1500):
                self._proc.kill()
