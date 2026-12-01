"""Elimina metadatos ocultos (EXIF, XMP, IPTC, GPS) de imagenes descargadas."""
from __future__ import annotations

import os
from pathlib import Path

_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def _strip_jpeg(data: bytes) -> bytes:
    """Quita segmentos APP1-APP15 y COM sin recomprimir (conserva APP0 y APP14/ICC)."""
    if data[:2] != b"\xff\xd8":
        return data
    out = bytearray(b"\xff\xd8")
    i = 2
    n = len(data)
    while i + 4 <= n:
        if data[i] != 0xFF:
            break
        marker = data[i + 1]
        if marker == 0xDA:  # inicio de datos de imagen: copiar el resto tal cual
            out += data[i:]
            return bytes(out)
        if marker == 0xFF:
            i += 1
            continue
        if 0xD0 <= marker <= 0xD9 or marker == 0x01:
            out += data[i:i + 2]
            i += 2
            continue
        seg_len = int.from_bytes(data[i + 2:i + 4], "big")
        seg = data[i:i + 2 + seg_len]
        drop = (0xE1 <= marker <= 0xEF and marker != 0xEE and not (marker == 0xE2 and seg[4:16] == b"ICC_PROFILE")) \
            or marker == 0xFE
        if not drop:
            out += seg
        i += 2 + seg_len
    return data  # estructura rara: no tocar


def _strip_png(data: bytes) -> bytes:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return data
    drop = {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"}
    out = bytearray(data[:8])
    i = 8
    while i + 12 <= len(data):
        ln = int.from_bytes(data[i:i + 4], "big")
        typ = data[i + 4:i + 8]
        chunk = data[i:i + 12 + ln]
        if typ not in drop:
            out += chunk
        i += 12 + ln
    return bytes(out)


def _strip_webp(data: bytes) -> bytes:
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return data
    out = bytearray(data[:12])
    i = 12
    while i + 8 <= len(data):
        typ = data[i:i + 4]
        ln = int.from_bytes(data[i + 4:i + 8], "little")
        size = 8 + ln + (ln & 1)
        if typ not in (b"EXIF", b"XMP "):
            out += data[i:i + size]
        i += size
    out[4:8] = (len(out) - 8).to_bytes(4, "little")
    return bytes(out)


def clean_file(path: str) -> bool:
    """Devuelve True si el archivo cambio. Nunca lanza excepciones."""
    try:
        p = Path(path)
        ext = p.suffix.lower()
        if ext not in _EXT or not p.is_file() or p.stat().st_size > 80 * 1024 * 1024:
            return False
        data = p.read_bytes()
        fn = {".jpg": _strip_jpeg, ".jpeg": _strip_jpeg, ".png": _strip_png, ".webp": _strip_webp}[ext]
        new = fn(data)
        if new == data or len(new) < 16:
            return False
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(new)
        os.replace(tmp, p)
        return True
    except Exception:
        return False
