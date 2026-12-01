"""Maquinas virtuales ligeras (QEMU/KVM + noVNC) para EAGLE FOX. Solo Linux."""
from __future__ import annotations

import os
import secrets
import shutil
import socket
import string
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess
from PyQt6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

import localsite
from util import app_dir


def available() -> str:
    """Devuelve '' si se puede usar, o el motivo si no."""
    if not sys.platform.startswith("linux"):
        return "Las máquinas virtuales con QEMU solo están disponibles en Linux."
    if not shutil.which("qemu-system-x86_64"):
        return "Falta QEMU. Instálalo con:\n\nsudo apt install qemu-system-x86"
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        return ("No hay acceso a /dev/kvm. Activa la virtualización en la BIOS y añade tu usuario al grupo kvm:\n\n"
                "sudo usermod -aG kvm $USER\n\n(y vuelve a iniciar sesión).")
    return ""


def _free_display() -> int:
    for n in range(20, 80):
        free = True
        for p in (5900 + n, 5700 + n):
            with socket.socket() as s:
                try:
                    s.bind(("127.0.0.1", p))
                except OSError:
                    free = False
                    break
        if free:
            return n
    return 0


def stop(win) -> None:
    proc = getattr(win, "_vm", None)
    if proc is None:
        return
    proc._stopping = True
    if proc.state() != QProcess.ProcessState.NotRunning:
        proc.terminate()
        if not proc.waitForFinished(1500):
            proc.kill()
            proc.waitForFinished(1000)
    win._vm = None


def start(win) -> None:
    why = available()
    if why:
        QMessageBox.information(win, "Máquina virtual", why)
        return
    base = app_dir() / "vm"
    if not (base / "vm.html").exists():
        win.statusBar().showMessage("Falta la carpeta vm (vm.html).", 6000)
        return
    old = getattr(win, "_vm", None)
    if old is not None and old.state() != QProcess.ProcessState.NotRunning:
        r = QMessageBox.question(win, "Máquina virtual", "Ya hay una máquina virtual en marcha.\n¿Apagarla y abrir otra?")
        if r != QMessageBox.StandardButton.Yes:
            return
        stop(win)

    path, _ = QFileDialog.getOpenFileName(
        win, "Elige una imagen (ISO o disco)", str(Path.home()),
        "Imágenes (*.iso *.img *.qcow2 *.raw *.vdi *.vmdk);;Todos los archivos (*)")
    if not path:
        return
    mb, ok = QInputDialog.getInt(win, "Máquina virtual", "Memoria de la VM (MB):", 1024, 256, 16384, 256)
    if not ok:
        return
    n = _free_display()
    if not n:
        QMessageBox.warning(win, "Máquina virtual", "No encontré puertos libres.")
        return

    pw = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(8))
    safe = path.replace(",", ",,")
    args = ["-enable-kvm", "-cpu", "host", "-smp", "2", "-m", str(mb),
            "-object", f"secret,id=vncpw,data={pw}",
            "-vnc", f"127.0.0.1:{n},websocket=on,password-secret=vncpw",
            "-display", "none", "-device", "qemu-xhci", "-device", "usb-tablet",
            "-name", "eagle-fox-vm"]
    if path.lower().endswith(".iso"):
        args += ["-cdrom", safe, "-boot", "d"]
    else:
        args += ["-drive", f"file={safe},snapshot=on"]  # snapshot: no modifica tu imagen

    proc = QProcess(win)
    proc._stopping = False
    proc.setProgram("qemu-system-x86_64")
    proc.setArguments(args)

    def finished(code, _status) -> None:
        if proc._stopping:
            return
        err = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
        if code != 0 and err:
            QMessageBox.warning(win, "Máquina virtual", "QEMU se detuvo:\n\n" + err[-800:])
        else:
            win.statusBar().showMessage("La máquina virtual se apagó.", 6000)

    proc.finished.connect(finished)
    proc.start()
    win._vm = proc
    port = localsite.serve(base)
    _open_vm_window(win, proc, f"http://127.0.0.1:{port}/vm.html?ws={5700 + n}&pw={pw}")


def _open_vm_window(win, proc, url: str) -> None:
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QVBoxLayout, QWidget

    class _VMWindow(QWidget):
        def closeEvent(self, ev) -> None:
            if getattr(win, "_vm", None) is proc:
                stop(win)
            win._vm_win = None
            super().closeEvent(ev)

    old_win = getattr(win, "_vm_win", None)
    if old_win is not None:
        try:
            old_win.close()
        except RuntimeError:
            pass

    w = _VMWindow(None)
    w.setWindowTitle("Máquina virtual QEMU — EAGLE FOX 2")
    w.resize(1100, 760)
    w.setStyleSheet("background:#0b0f17; color:#e5e7eb;")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    view = QWebEngineView(w)
    cur = win.current_view() if hasattr(win, "current_view") else None
    if cur is not None:
        view.setPage(QWebEnginePage(cur.page().profile(), view))
    lay.addWidget(view)
    view.load(QUrl(url))
    win._vm_win = w
    w.show()

