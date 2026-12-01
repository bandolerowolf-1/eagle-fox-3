"""Prepara la ROM para el core: extrae .zip/.7z a una cache y devuelve el archivo a lanzar.

Arcade conserva su .zip (el core lo lee tal cual). PS1/PSP/consolas se extraen:
un .cue necesita sus .bin al lado, y un .iso de PSP debe estar suelto en disco.
"""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

CACHE_DIR = Path.home() / ".eaglefox/cache"
PRIORITY_EXTS = (".cue", ".m3u", ".chd", ".iso", ".cso", ".pbp", ".sfc", ".smc",
                 ".nes", ".md", ".gen", ".sms", ".gb", ".gbc", ".gba", ".pce")
DONE = ".extraccion_ok"  # marca: la extraccion termino completa


def _pick_entry_file(folder: Path) -> "Path | None":
    files = [f for f in folder.rglob("*") if f.is_file() and f.name != DONE]
    if not files:
        return None
    for ext in PRIORITY_EXTS:
        for f in sorted(files):
            if f.suffix.lower() == ext:
                return f
    return max(files, key=lambda f: f.stat().st_size)


def _extract_7z(src: Path, dst: Path) -> None:
    try:
        import py7zr
        with py7zr.SevenZipFile(src) as z:
            z.extractall(dst)
        return
    except ImportError:
        pass
    subprocess.run(["7z", "x", "-y", f"-o{dst}", str(src)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def prepare_rom(rom_path: Path, system: str) -> Path:
    rom_path = Path(rom_path)
    if system == "ARCADE":
        return rom_path
    ext = rom_path.suffix.lower()
    if ext not in (".zip", ".7z"):
        return rom_path

    target = CACHE_DIR / rom_path.stem
    if (target / DONE).exists():
        cached = _pick_entry_file(target)
        if cached is not None:
            return cached
    shutil.rmtree(target, ignore_errors=True)  # restos de una extraccion cortada
    target.mkdir(parents=True, exist_ok=True)
    try:
        if ext == ".zip":
            with zipfile.ZipFile(rom_path, "r") as zf:
                zf.extractall(target)
        else:
            _extract_7z(rom_path, target)
        (target / DONE).write_text("ok")
    except Exception as e:
        print(f"extractor: no se pudo extraer {rom_path.name}: {e}", file=sys.stderr)
        shutil.rmtree(target, ignore_errors=True)
        return rom_path
    return _pick_entry_file(target) or rom_path
