"""Escaner automatico de cores y ROMs.

- Busca cores (*_libretro.so/.dll/.dylib) en varias carpetas conocidas.
- Busca ROMs de forma recursiva (hasta 3 niveles) y decide la consola mirando
  el CONTENIDO (extension, cabecera de CHD, ISO de PSP, EBOOT), no solo el nombre.
- Descarta lo que no sirve: descargas rotas (HTML guardado como .7z/.zip),
  BIOS, imagenes de portada y CHD de arcade que no se lanzan solos.
"""
import os
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_ROMS = Path.home() / "ROMS"
DEFAULT_CORES = Path.home() / ".var/app/org.libretro.RetroArch/config/retroarch/cores"

def _pkg_cores() -> Path:
    """Cores incluidos en el paquete (carpeta retro_cores junto al programa)."""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parent.parent
    return root / "retro_cores"


# Carpetas donde se buscan cores (la primera que tenga un core gana).
CORE_DIRS = [
    Path.home() / ".eaglefox/retro/cores",
    DEFAULT_CORES,
    Path.home() / ".config/retroarch/cores",
    Path("/usr/lib/x86_64-linux-gnu/libretro"),
    Path("/usr/lib/libretro"),
    _pkg_cores(),  # cores incluidos en el paquete (.deb)
]
CORE_SUFFIXES = ("_libretro.so", "_libretro.dll", "_libretro.dylib")

SYSTEMS = {
    "NES": {"label": "Nintendo NES", "exts": {".nes", ".fds", ".unf", ".unif"},
            "cores": ["fceumm", "nestopia", "quicknes"]},
    "SNES": {"label": "Super Nintendo", "exts": {".sfc", ".smc", ".fig", ".swc"},
             "cores": ["snes9x2010", "bsnes", "mednafen_supafaust", "snes9x2002"]},
    "SEGA": {"label": "Sega Genesis / SMS", "exts": {".md", ".gen", ".smd", ".sms", ".gg", ".32x"},
             "cores": ["genesis_plus_gx_wide", "genesis_plus_gx", "picodrive", "smsplus"]},
    "GB": {"label": "Game Boy / Color", "exts": {".gb", ".gbc"},
           "cores": ["gambatte", "sameboy", "mgba"]},
    "GBA": {"label": "Game Boy Advance", "exts": {".gba"},
            "cores": ["mgba", "gpsp", "vba_next"]},
    "PCE": {"label": "PC Engine", "exts": {".pce"},
            "cores": ["pcee2", "mednafen_pce_fast", "mednafen_pce"]},
    "PS1": {"label": "PlayStation 1", "exts": {".cue", ".m3u"},
            "cores": ["mednafen_psx", "mednafen_psx_hw", "pcsx_rearmed"]},
    "PSP": {"label": "PlayStation Portable", "exts": {".cso"},
            "cores": ["ppsspp"]},
    "ARCADE": {"label": "Arcade / Neo Geo", "exts": set(),
               "cores": ["fbneo", "mame2003_plus", "mame2003", "mame2003_midway", "mame2000", "mame2010", "mame2015", "mame2016",
                         "mame", "geolith", "fbalpha2012"]},
}

# BIOS y paquetes que no son juegos
SKIP_NAMES = {"neogeo.zip", "pgm.zip", "skns.zip", "qsound.zip", "decocass.zip",
              "cvs.zip", "nmk004.zip", "ym2608.zip", "isgsm.zip", "midssio.zip"}
IGNORE_EXTS = {".bps", ".ips", ".ups", ".cht", ".srm", ".state", ".txt", ".png",
               ".jpg", ".jpeg", ".xml", ".bin", ".sav", ".ini", ".cfg", ".nfo", ".dat"}
SKIP_DIRS = {"imgs", "images", "media", "snaps", "snap", "covers", "manuals", "cache", "bios"}
MAX_DEPTH = 3
PSP_MIN_ISO = 737_280_000  # un CD de PS1 no pasa de ~700 MB

MAGIC_7Z = b"7z\xbc\xaf\x27\x1c"


@dataclass
class CoreInfo:
    id: str
    name: str
    path: Path


@dataclass
class RomEntry:
    title: str
    path: Path
    system: str
    system_label: str
    size_mb: float
    default_core: "CoreInfo | None"
    compatible_cores: "list[CoreInfo]"


# ------------------------------------------------------------------ cores
def scan_cores(cores_dir: Path = DEFAULT_CORES) -> "dict[str, CoreInfo]":
    found: dict[str, CoreInfo] = {}
    dirs, seen = [], set()
    for d in [Path(cores_dir)] + CORE_DIRS:
        d = Path(d)
        if d not in seen:
            seen.add(d)
            dirs.append(d)
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.iterdir()):
            for suf in CORE_SUFFIXES:
                if f.name.endswith(suf):
                    cid = f.name[: -len(suf)]
                    if cid not in found:  # la primera carpeta gana
                        found[cid] = CoreInfo(id=cid, name=cid.replace("_", " ").upper(), path=f)
    return found


# ------------------------------------------------------- lectura de formatos
def _chd_kind(head: bytes) -> "str | None":
    """'cd' si el CHD es un disco (PS1...), 'hd' si es de arcade, None si no es CHD."""
    if head[:8] != b"MComprHD":
        return None
    ver = int.from_bytes(head[12:16], "big")
    if ver == 5:
        comps = [head[16 + 4 * i: 20 + 4 * i] for i in range(4)]
        return "cd" if any(c.startswith(b"cd") for c in comps) else "hd"
    return "?"  # versiones viejas: se resuelve con el nombre


def _chd_kind_file(path: Path) -> "str | None":
    try:
        with open(path, "rb") as f:
            head = f.read(64)
            kind = _chd_kind(head)
            if kind != "?":
                return kind
            meta = int.from_bytes(head[36:44], "big")
            f.seek(meta)
            tag = f.read(4)
            return "cd" if tag in (b"CHT2", b"CHTR", b"CHCD", b"CHGT", b"CHGD") else "hd"
    except OSError:
        return None


def _iso_is_psp(f) -> bool:
    """Un ISO de PSP trae la carpeta PSP_GAME en la raiz. Lee en secuencia (sirve para zips)."""
    try:
        head = f.read(17 * 2048)
        pvd = head[16 * 2048: 17 * 2048]
        if pvd[1:6] != b"CD001":
            return False
        lba = int.from_bytes(pvd[158:162], "little")
        size = min(int.from_bytes(pvd[166:170], "little"), 65536)
        need = lba * 2048 + size
        if need > 32 * 1024 * 1024:
            return False
        data = head + f.read(max(0, need - len(head)))
        return b"PSP_GAME" in data[lba * 2048: lba * 2048 + size]
    except Exception:
        return False


def _pbp_is_ps1(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            h = f.read(40)
            if h[:4] != b"\x00PBP":
                return False
            f.seek(int.from_bytes(h[36:40], "little"))
            return f.read(16).startswith((b"PSISOIMG", b"PSTITLEIMG"))
    except OSError:
        return False


# --------------------------------------------------------- clasificacion
def _system_by_ext(ext: str) -> "str | None":
    for sys_id, meta in SYSTEMS.items():
        if ext in meta["exts"]:
            return sys_id
    return None


def _classify_names(names: "list[str]", opener, low_name: str, total_size: int) -> "str | None":
    """Decide la consola por lo que hay DENTRO de un zip/7z."""
    lows = [n.lower() for n in names if not n.endswith("/")]
    if not lows:
        return None
    exts = [os.path.splitext(n)[1] for n in lows]

    if ".cue" in exts or ".m3u" in exts:
        return "PS1"
    for n, e in zip(names, exts):
        if e == ".chd":
            kind = None
            f = opener(n)
            if f is not None:
                try:
                    kind = _chd_kind(f.read(64))
                finally:
                    f.close()
            if kind == "cd":
                return "PS1"
            if kind == "hd":
                # CHD de arcade: solo, no se puede lanzar
                return None if all(x in (".chd", "") for x in exts) else "ARCADE"
            # version vieja o ilegible: por nombre
            return None if ("/" in n or low_name.endswith("-chd.zip")) else "PS1"
    for n, e in zip(names, exts):
        if e == ".iso":
            f = opener(n)
            if f is not None:
                try:
                    return "PSP" if _iso_is_psp(f) else "PS1"
                finally:
                    f.close()
            return "PSP" if ("(psp)" in low_name or "(psn)" in low_name or total_size > PSP_MIN_ISO) else "PS1"
    if ".cso" in exts:
        return "PSP"
    if ".pbp" in exts:
        return "PS1" if any(k in low_name for k in ("(ps1)", "(psx)", "(ps one)")) else "PSP"
    for e in exts:
        s = _system_by_ext(e)
        if s:
            return s
    return "ARCADE"


def _inspect_zip(path: Path) -> "str | None":
    try:
        zf = zipfile.ZipFile(path, "r")
    except Exception:
        return None  # zip roto o falso
    with zf:
        infos = [i for i in zf.infolist() if not i.filename.endswith("/")]
        names = [i.filename for i in infos]
        total = sum(i.file_size for i in infos)

        def opener(n):
            try:
                return zf.open(n)
            except Exception:
                return None
        return _classify_names(names, opener, path.name.lower(), total)


def _inspect_7z(path: Path) -> "str | None":
    try:
        with open(path, "rb") as f:
            if f.read(6) != MAGIC_7Z:
                return None  # no es un 7z de verdad (descarga rota)
    except OSError:
        return None
    low = path.name.lower()
    try:
        import py7zr
        with py7zr.SevenZipFile(path) as z:
            infos = [i for i in z.list() if not i.is_directory]
        names = [i.filename for i in infos]
        total = sum(i.uncompressed for i in infos)
        return _classify_names(names, lambda n: None, low, total)
    except Exception:
        # sin py7zr o no se pudo leer: por nombre
        if any(k in low for k in ("(psp)", "(psn)")):
            return "PSP"
        return "PS1" if path.stat().st_size > 120 * 1024 * 1024 else "ARCADE"


def _detect_system(path: Path) -> "str | None":
    low = path.name.lower()
    ext = path.suffix.lower()
    if low in SKIP_NAMES or "bios" in low or ext in IGNORE_EXTS:
        return None
    if low.startswith(("imgs ", "imgs_", "images ")):
        return None
    try:
        if path.stat().st_size < 1024:
            return None
    except OSError:
        return None

    if ext == ".zip":
        return _inspect_zip(path)
    if ext == ".7z":
        return _inspect_7z(path)
    if ext == ".chd":
        return "PS1" if _chd_kind_file(path) == "cd" else None
    if ext == ".iso":
        try:
            with open(path, "rb") as f:
                return "PSP" if _iso_is_psp(f) else "PS1"
        except OSError:
            return None
    if ext == ".pbp":
        return "PS1" if _pbp_is_ps1(path) else "PSP"
    return _system_by_ext(ext)


_TAGS = re.compile(
    r"\((?:USA|Europe|Japan|Asia|World|Korea|Brazil|PSN|PSP|NG|Beta|Proto|Unl|En|Fr|De|Es|It|Zh|Ja|Pt)[^)]*\)",
    re.I)


def _clean_title(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"\[[^\]]*\]", "", stem)
    stem = _TAGS.sub("", stem)
    return " ".join(stem.split()).strip(" -_") or Path(filename).stem


def _iter_files(root: Path):
    root = Path(root)
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).parts) - base_depth
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and d.lower() not in SKIP_DIRS)
        if depth >= MAX_DEPTH:
            dirnames[:] = []
        for fn in sorted(filenames, key=str.lower):
            yield Path(dirpath) / fn


def scan_library(roms_dir: Path = DEFAULT_ROMS, cores_dir: Path = DEFAULT_CORES):
    cores = scan_cores(cores_dir)
    entries: "list[RomEntry]" = []
    roms_dir = Path(roms_dir)
    if not roms_dir.is_dir():
        return entries, cores
    for item in _iter_files(roms_dir):
        try:
            sys_id = _detect_system(item)
        except Exception as e:  # un archivo raro no debe tumbar el escaneo
            print(f"scanner: {item.name}: {e}", file=sys.stderr)
            continue
        if not sys_id:
            continue
        meta = SYSTEMS[sys_id]
        compat = [cores[c] for c in meta["cores"] if c in cores]
        if not compat:
            continue  # no hay core instalado para esta consola
        entries.append(RomEntry(
            title=_clean_title(item.name),
            path=item,
            system=sys_id,
            system_label=meta["label"],
            size_mb=item.stat().st_size / (1024 * 1024),
            default_core=compat[0],
            compatible_cores=compat,
        ))
    order = {k: i for i, k in enumerate(SYSTEMS)}
    entries.sort(key=lambda r: (order.get(r.system, 99), r.title.lower()))
    return entries, cores
