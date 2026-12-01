"""Descargador de videos de EAGLE FOX (usa yt-dlp, y ffmpeg si esta instalado)."""
from __future__ import annotations

import importlib.util
import re
import shutil
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QVBoxLayout,
)

VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "tiktok.com", "facebook.com",
               "instagram.com", "x.com", "twitter.com", "dailymotion.com")

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_PROGRESS = re.compile(r"EFOX\s+([\d.]+)%\|([^|]*)\|(.*)")

# (texto del menu, clave)
FORMATS = (
    ("Video MP4 · mejor calidad", "mp4"),
    ("Video MP4 · hasta 720p", "mp4_720"),
    ("Solo audio · MP3", "mp3"),
    ("Solo audio · M4A (sin convertir)", "m4a"),
)


def is_video_url(url: str) -> bool:
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS)


def find_ytdlp() -> list[str] | None:
    """Devuelve el comando para ejecutar yt-dlp: como modulo de este Python o como programa del sistema."""
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    exe = shutil.which("yt-dlp")
    return [exe] if exe else None


def build_args(fmt: str, folder: str, url: str, have_ffmpeg: bool) -> list[str]:
    args = ["--newline", "--no-playlist", "--no-colors", "--ignore-config",
            "--progress-template", "download:EFOX %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
            "-o", str(Path(folder) / "%(title).120s [%(id)s].%(ext)s")]
    if fmt == "mp4":
        args += (["-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b", "--merge-output-format", "mp4"]
                 if have_ffmpeg else ["-f", "b[ext=mp4]/b"])
    elif fmt == "mp4_720":
        args += (["-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/b[height<=720]/b",
                  "--merge-output-format", "mp4"]
                 if have_ffmpeg else ["-f", "b[height<=720][ext=mp4]/b[height<=720]/b"])
    elif fmt == "mp3" and have_ffmpeg:
        args += ["-f", "bestaudio/best", "-x", "--audio-format", "mp3"]
    else:  # m4a, o mp3 sin ffmpeg (no se puede convertir)
        args += ["-f", "bestaudio[ext=m4a]/bestaudio"]
    return args + [url]


class YtDlpDialog(QDialog):
    def __init__(self, ctx, url: str = "", parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Descargar video")
        self.setMinimumWidth(520)
        self._proc: QProcess | None = None
        self._buf = ""
        self._tail: list[str] = []

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Enlace del video:"))
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://www.youtube.com/watch?v=…")
        lay.addWidget(self.url)

        lay.addWidget(QLabel("Formato:"))
        self.fmt = QComboBox()
        for text, key in FORMATS:
            self.fmt.addItem(text, key)
        lay.addWidget(self.fmt)

        lay.addWidget(QLabel("Guardar en:"))
        row = QHBoxLayout()
        default = ctx.store.get("download_dir") or str(ctx.default_download_dir())
        self.folder = QLineEdit(str(default))
        pick = QPushButton("Elegir…")
        pick.clicked.connect(self._pick_folder)
        row.addWidget(self.folder, 1)
        row.addWidget(pick)
        lay.addLayout(row)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        lay.addWidget(self.bar)
        self.status = QLabel("Listo para descargar.")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        btns = QHBoxLayout()
        self.btn_go = QPushButton("Descargar")
        self.btn_go.clicked.connect(self.start)
        self.btn_cancel = QPushButton("Cancelar descarga")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_open = QPushButton("Abrir carpeta")
        self.btn_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder.text())))
        for b in (self.btn_go, self.btn_cancel, self.btn_open):
            btns.addWidget(b)
        lay.addLayout(btns)

    # ------------------------------------------------------------------
    def _pick_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta de descarga", self.folder.text())
        if d:
            self.folder.setText(d)

    def start(self) -> None:
        url = self.url.text().strip()
        if not url.startswith(("http://", "https://")):
            self.status.setText("Escribe un enlace que empiece con http:// o https://")
            return
        cmd = find_ytdlp()
        if cmd is None:
            QMessageBox.warning(
                self, "Falta yt-dlp",
                "Para descargar videos necesitas yt-dlp. Instálalo una vez en la terminal, "
                "dentro de tu entorno virtual:\n\n    pip install -U yt-dlp\n\n"
                "y vuelve a abrir EAGLE FOX.")
            return
        folder = Path(self.folder.text().strip() or ".").expanduser()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.status.setText(f"No se pudo usar la carpeta: {exc}")
            return

        have_ffmpeg = shutil.which("ffmpeg") is not None
        fmt = self.fmt.currentData()
        args = build_args(fmt, str(folder), url, have_ffmpeg)
        try:
            if self.ctx.store.get("proxy_mode") == "tor":
                args = ["--proxy", f"socks5://127.0.0.1:{int(self.ctx.store.get('tor_port'))}"] + args
        except (TypeError, ValueError):
            pass

        self._buf, self._tail = "", []
        self.bar.setValue(0)
        note = ""
        if fmt == "mp3" and not have_ffmpeg:
            note = " (sin ffmpeg no se puede convertir a MP3: se guardará como M4A)"
        elif not have_ffmpeg and fmt in ("mp4", "mp4_720"):
            note = " (sin ffmpeg la calidad máxima puede ser menor)"
        self.status.setText("Iniciando descarga…" + note)

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(self._on_output)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._proc = proc
        self.btn_go.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        proc.start(cmd[0], cmd[1:] + args)

    def cancel(self) -> None:
        if self._proc is not None:
            self._proc.kill()
            self.status.setText("Descarga cancelada.")

    def _on_output(self) -> None:
        if self._proc is None:
            return
        self._buf += bytes(self._proc.readAllStandardOutput()).decode("utf-8", "replace")
        *lines, self._buf = self._buf.replace("\r", "\n").split("\n")
        for raw in lines:
            line = _ANSI.sub("", raw).strip()
            if not line:
                continue
            m = _PROGRESS.search(line)
            if m:
                try:
                    self.bar.setValue(int(float(m.group(1))))
                except ValueError:
                    pass
                self.status.setText(f"Descargando… {m.group(1)}%  ·  {m.group(2).strip()}  ·  falta {m.group(3).strip()}")
                continue
            self._tail = (self._tail + [line])[-6:]
            if line.startswith("[Merger]") or line.startswith("[ExtractAudio]"):
                self.status.setText("Procesando el archivo final…")
            elif line.startswith("[download] Destination"):
                self.status.setText(line.replace("[download] ", ""))

    def _on_error(self, err) -> None:
        if err == QProcess.ProcessError.FailedToStart:
            self.status.setText("No se pudo iniciar yt-dlp.")
            self.btn_go.setEnabled(True)
            self.btn_cancel.setEnabled(False)

    def _on_finished(self, code: int, _status) -> None:
        self.btn_go.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        if code == 0:
            self.bar.setValue(100)
            self.status.setText("Descarga completa. Usa «Abrir carpeta» para verla.")
        elif self.status.text() != "Descarga cancelada.":
            detail = "\n".join(self._tail[-3:]) or "sin detalles"
            self.status.setText(f"La descarga falló.\n{detail}\n(Si el error menciona al sitio, actualiza yt-dlp: pip install -U yt-dlp)")

    def closeEvent(self, ev) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(1000)
        super().closeEvent(ev)
