"""Diagnostico de ROMs de PSP/PS1. SOLO LECTURA: no extrae, no borra, no lanza nada.

Uso, desde la raiz del proyecto:
    python retro_lite/diagnostico_psp.py [CARPETA_DE_ROMS]

Para cada archivo que podria ser de PSP o PS1 dice: como lo clasifica el escaner,
que archivo elegiria el extractor, si ya esta en cache y si hay con que extraerlo.
Marca con  !!  lo que huele a problema.
"""
import importlib.util
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retro_lite import extractor, scanner  # noqa: E402

CANDIDATES = {".zip", ".7z", ".iso", ".cso", ".pbp", ".chd", ".cue"}
HAVE_PY7ZR = importlib.util.find_spec("py7zr") is not None
HAVE_7Z = shutil.which("7z") or shutil.which("7za") or shutil.which("7zr")


def pick_by_names(names):
    """Misma regla que extractor._pick_entry_file, pero sobre una lista de nombres."""
    names = [n for n in names if not n.endswith("/")]
    for ext in extractor.PRIORITY_EXTS:
        for n in sorted(names):
            if n.lower().endswith(ext):
                return n
    return None


def inner_names(path: Path):
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as z:
                return [i.filename for i in z.infolist() if not i.filename.endswith("/")]
        if path.suffix.lower() == ".7z" and HAVE_PY7ZR:
            import py7zr
            with py7zr.SevenZipFile(path) as z:
                return [i.filename for i in z.list() if not i.is_directory]
    except Exception as e:
        return f"ERROR leyendo el archivo: {e}"
    return None


def main() -> None:
    roms = Path(sys.argv[1]) if len(sys.argv) > 1 else scanner.DEFAULT_ROMS
    cores = scanner.scan_cores()
    print(f"Carpeta de ROMs : {roms}")
    print(f"py7zr instalado : {'si' if HAVE_PY7ZR else 'NO'}")
    print(f"7z en el sistema: {HAVE_7Z or 'NO'}")
    print(f"cores encontrados: {len(cores)}  (ppsspp: {'si' if 'ppsspp' in cores else 'NO'})")
    assets = Path.home() / ".eaglefox/retro/system/PPSSPP"
    print(f"recursos PPSSPP : {assets} -> "
          f"{'existe (' + str(len(list(assets.iterdir()))) + ' elementos)' if assets.is_dir() else 'NO existe'}")
    if not HAVE_PY7ZR and not HAVE_7Z:
        print("!! No hay forma de extraer .7z: instala py7zr (pip install py7zr) o el programa 7z.")
    print("-" * 78)

    shown = skipped = 0
    for p in scanner._iter_files(roms):
        ext = p.suffix.lower()
        if ext not in CANDIDATES:
            continue
        try:
            system = scanner._detect_system(p)
        except Exception as e:
            system = f"ERROR({e})"
        if ext in (".zip", ".chd", ".cue") and system not in ("PSP", "PS1"):
            skipped += 1
            continue
        shown += 1
        mb = p.stat().st_size / 2**20
        print(f"\n{p.name}\n   {mb:,.0f} MB | clasificado como: {system or 'IGNORADO (no se mostrara en el explorador)'}")
        notes = []
        names = inner_names(p)
        if isinstance(names, str):
            notes.append("!! " + names)
        elif names:
            pick = pick_by_names(names)
            notes.append(f"dentro: {len(names)} archivos; el extractor lanzaria: {pick or '(el mas grande)'}")
            notes.append("primeros: " + ", ".join(names[:3]))
        if ext == ".7z":
            if not HAVE_PY7ZR:
                notes.append("!! sin py7zr: la consola se adivino por NOMBRE y TAMANO (poco fiable)")
            elif names and any(n.lower().endswith(".iso") for n in names if isinstance(names, list)):
                low = p.name.lower()
                if "(psp)" not in low:
                    notes.append("!! ISO dentro de .7z sin '(PSP)' en el nombre: el escaner decide por tamano "
                                 "(menos de ~700 MB -> PS1). Si es de PSP y sale PS1, es esto.")
            if not HAVE_PY7ZR and not HAVE_7Z:
                notes.append("!! NO SE PUEDE EXTRAER: el extractor devolveria el .7z tal cual al core")
            elif not HAVE_7Z and mb > 300:
                notes.append("!! archivo grande y sin 7z: py7zr es lento, la ventana puede tardar minutos en abrir")
        if system in ("PSP", "PS1") and ext in (".zip", ".7z"):
            target = extractor.CACHE_DIR / p.stem
            notes.append("cache: " + ("ya extraido OK" if (target / extractor.DONE).exists()
                                      else ("EXTRACCION A MEDIAS (se reinicia)" if target.exists()
                                            else "sin extraer (se extraera al lanzar)")))
        if system in scanner.SYSTEMS:
            wanted = scanner.SYSTEMS[system]["cores"]
            have = [c for c in wanted if c in cores]
            notes.append(f"core por defecto: {have[0] if have else '!! NINGUNO instalado (' + ', '.join(wanted) + ')'}")
        for n in notes:
            print("   " + n)
    print("\n" + "-" * 78)
    print(f"{shown} archivos revisados, {skipped} zips/chd ignorados (no son PSP ni PS1).")


if __name__ == "__main__":
    main()
