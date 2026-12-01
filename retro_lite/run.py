"""Lanzador de juegos: extrae la ROM, aplica el parche si hay uno y abre la ventana correcta.

Uso (lo llama el explorador):
    python -m retro_lite.run CORE ROM --system SISTEMA [--theme X] [--patch ARCHIVO] [--no-patch]

Parches: si junto a la ROM hay un .ips/.bps/.ups con su mismo nombre (o en
~/.eaglefox/patches/) se aplica solo, sobre una COPIA. La ROM original no se toca.
La extraccion y el parcheo se hacen aqui, en el proceso del juego, para que el
explorador no se congele. Los cores 3D (PSP) usan la ventana OpenGL (gl_window).
"""
import runpy
import sys
from pathlib import Path

from retro_lite.extractor import CACHE_DIR, prepare_rom
from retro_lite.patcher import PatchError, apply_file, find_patch

GL_CORES = ("ppsspp", "mednafen_psx_hw", "pcsx2")
NO_PATCH_EXTS = (".cue", ".m3u", ".chd", ".gdi")  # discos: varios archivos, no se parchean


def _take(args: list, flag: str, has_value: bool):
    if flag not in args:
        return None
    i = args.index(flag)
    if has_value:
        val = args[i + 1]
        del args[i:i + 2]
        return val
    del args[i]
    return True


def main() -> None:
    args = sys.argv[1:]
    system = _take(args, "--system", True) or "ARCADE"
    patch_arg = _take(args, "--patch", True)
    no_patch = bool(_take(args, "--no-patch", False))
    if len(args) < 2:
        sys.exit("uso: python -m retro_lite.run CORE ROM --system SISTEMA")
    core, rom_arg, rest = args[0], args[1], args[2:]
    original = Path(rom_arg)
    if not Path(core).exists():
        sys.exit(f"retro_lite.run: no existe el core: {core}")
    if not original.exists():
        sys.exit(f"retro_lite.run: no existe la ROM: {original}")

    print(f"retro_lite.run: preparando {original.name} ({system})...", file=sys.stderr, flush=True)
    rom = prepare_rom(original, system)

    patch = None if no_patch else (Path(patch_arg) if patch_arg else find_patch(original))
    if patch is not None:
        if system == "ARCADE":
            print("retro_lite.run: los sets de arcade no se parchean; sigo sin parche", file=sys.stderr)
        elif rom.suffix.lower() in NO_PATCH_EXTS:
            print("retro_lite.run: los discos (.cue/.chd) no se parchean; sigo sin parche", file=sys.stderr)
        else:
            tag = "parcheado" if patch.stem == original.stem else patch.stem
            out = CACHE_DIR / "patched" / f"{original.stem} [{tag}]{rom.suffix}"
            try:
                rom = apply_file(rom, patch, out)
                print(f"retro_lite.run: parche aplicado: {patch.name}", file=sys.stderr, flush=True)
            except (PatchError, OSError) as e:
                print(f"retro_lite.run: no se pudo aplicar {patch.name}: {e}. Abro la ROM sin parche.",
                      file=sys.stderr, flush=True)

    print(f"retro_lite.run: lanzando {Path(rom).name}", file=sys.stderr, flush=True)
    core_id = Path(core).name.split("_libretro")[0]
    mod = "retro_lite.gl_window" if (system == "PSP" or core_id in GL_CORES) else "retro_lite.window"
    sys.argv = [mod, core, str(rom)] + rest
    runpy.run_module(mod, run_name="__main__")


main()
