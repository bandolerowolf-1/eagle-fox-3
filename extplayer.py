"""Reproductor externo (mpv + yt-dlp) para videos que el motor web no puede decodificar."""
from __future__ import annotations

import shutil
import subprocess
from urllib.parse import urlparse

_TIKTOK_HOSTS = ("tiktok.com", "vm.tiktok.com", "vt.tiktok.com")


def is_tiktok_video(url: str) -> bool:
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https"):
        return False
    if not any(host == h or host.endswith("." + h) for h in _TIKTOK_HOSTS):
        return False
    return "/video/" in u.path or host.startswith(("vm.", "vt."))


def available() -> bool:
    return shutil.which("mpv") is not None and shutil.which("yt-dlp") is not None


def play(url: str) -> bool:
    if not is_tiktok_video(url) or not available():
        return False
    try:
        subprocess.Popen(
            ["mpv", "--force-window=immediate", "--ytdl=yes",
             "--ytdl-format=bestvideo[height<=1080]+bestaudio/best", "--", url],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return True
    except OSError:
        return False
