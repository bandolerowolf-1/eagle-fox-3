"""Iconos vectoriales propios (SVG de trazo) renderizados con QtSvg.

Mejoras: nitidez en pantallas HiDPI, trazo configurable (mas fino, estilo Chromium),
mas iconos y cache que no se rompe si cambia la escala de la pantalla.
"""
from __future__ import annotations

import math
from pathlib import Path

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

DEFAULT_COLOR = "#E8EDFF"
DEFAULT_DISABLED = "#3A4566"
STROKE = 1.8  # Chromium usa trazos finos; el original usaba 2

_PATHS = {
    "back": '<path d="M15 18l-6-6 6-6"/>',
    "forward": '<path d="M9 18l6-6-6-6"/>',
    "reload": '<path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 4v5h-5"/>',
    "stop": '<path d="M6 6l12 12M18 6L6 18"/>',
    "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
    "star": '<path d="M12 3l2.8 5.8 6.2.8-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.8z"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
    "shield-check": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "puzzle": '<path d="M10 4a2 2 0 1 1 4 0v2h4a1 1 0 0 1 1 1v4h-2a2 2 0 1 0 0 4h2v4a1 1 0 0 1-1 1h-4v-2a2 2 0 1 0-4 0v2H6a1 1 0 0 1-1-1v-4h2a2 2 0 1 0 0-4H5V7a1 1 0 0 1 1-1h4z"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "more": '<circle cx="12" cy="5" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="12" cy="19" r="1.2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "close": '<path d="M7 7l10 10M17 7L7 17"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "unlock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/>',
    "sidebar": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9 4v16"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
    "download": '<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>',
    "code": '<path d="M8 8l-4 4 4 4M16 8l4 4-4 4M14 5l-4 14"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    "onion": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5.5"/><circle cx="12" cy="12" r="2"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 8v4l3 2"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    # --- nuevos ---
    "bookmark": '<path d="M6 4h12v17l-6-4-6 4z"/>',
    "incognito": '<path d="M4 12l2-7h12l2 7"/><path d="M2 12h20"/><circle cx="8" cy="17" r="3"/><circle cx="16" cy="17" r="3"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "warning": '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
}

_cache: dict = {}


def _scale() -> int:
    """Factor de renderizado segun la pantalla (minimo 2, para que se vea nitido)."""
    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen is not None else 1.0
    return max(2, math.ceil(dpr))


def _svg(name: str, color: str, filled: bool, stroke: float) -> bytes:
    if name not in _PATHS:
        raise KeyError(f"Icono desconocido: {name!r}")
    fill = color if filled else "none"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">'
        f"{_PATHS[name]}</svg>"
    ).encode()


def pixmap(name: str, color: str = DEFAULT_COLOR, size: int = 20, filled: bool = False,
           stroke: float = STROKE) -> QPixmap:
    scale = _scale()
    key = (name, color, size, filled, stroke, scale)
    if key in _cache:
        return _cache[key]
    img = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(_svg(name, color, filled, stroke))).render(painter)
    painter.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(scale)
    _cache[key] = pm
    return pm


def icon(name: str, color: str = DEFAULT_COLOR, size: int = 20, filled: bool = False,
         disabled: str = DEFAULT_DISABLED, hover: str | None = None) -> QIcon:
    """QIcon con estados normal y deshabilitado (y activo/hover si se indica `hover`)."""
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, filled), QIcon.Mode.Normal)
    ic.addPixmap(pixmap(name, disabled, size, filled), QIcon.Mode.Disabled)
    if hover:
        ic.addPixmap(pixmap(name, hover, size, filled), QIcon.Mode.Active)
    return ic


def export_png(name: str, path: Path, color: str = "#9AA6C7", size: int = 14) -> None:
    """Guarda el icono a tamano exacto en pixeles.

    Qt no respeta el devicePixelRatio al leer PNG desde la hoja de estilos (QSS),
    asi que un PNG guardado al doble de tamano se veria el doble de grande
    (las flechas y la X de las pestanas salian enormes).
    """
    img = pixmap(name, color, size).toImage().scaled(
        size, size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    img.save(str(path), "PNG")
