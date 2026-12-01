"""Parcheador de ROMs: IPS (y IPS32), BPS y UPS.

Nunca toca la ROM original: escribe una copia parcheada en la cache.
Los parches se buscan junto a la ROM con su mismo nombre (juego.ips / .bps / .ups),
en una subcarpeta `patches/` de la ROM, o en ~/.eaglefox/patches/.
"""
import zlib
from pathlib import Path

PATCH_EXTS = (".ips", ".bps", ".ups")
PATCH_HOME = Path.home() / ".eaglefox" / "patches"


class PatchError(Exception):
    pass


def _crc(b: bytes) -> int:
    return zlib.crc32(b) & 0xFFFFFFFF


def _vlq(p: bytes, i: int):
    """Numero de longitud variable de BPS/UPS."""
    data, shift = 0, 1
    while True:
        if i >= len(p):
            raise PatchError("parche truncado")
        x = p[i]
        i += 1
        data += (x & 0x7F) * shift
        if x & 0x80:
            return data, i
        shift <<= 7
        data += shift


# ------------------------------------------------------------------------ IPS
def apply_ips(rom: bytes, patch: bytes) -> bytes:
    if patch[:5] == b"PATCH":
        offsz, eof = 3, b"EOF"
    elif patch[:5] == b"IPS32":
        offsz, eof = 4, b"EEOF"
    else:
        raise PatchError("no es un parche IPS valido")
    out = bytearray(rom)
    i = 5
    while True:
        if patch[i:i + len(eof)] == eof:
            i += len(eof)
            break
        if i + offsz + 2 > len(patch):
            raise PatchError("IPS truncado")
        off = int.from_bytes(patch[i:i + offsz], "big")
        i += offsz
        size = int.from_bytes(patch[i:i + 2], "big")
        i += 2
        if size == 0:  # bloque RLE: un byte repetido
            if i + 3 > len(patch):
                raise PatchError("IPS truncado")
            data = patch[i + 2:i + 3] * int.from_bytes(patch[i:i + 2], "big")
            i += 3
        else:
            data = patch[i:i + size]
            if len(data) != size:
                raise PatchError("IPS truncado")
            i += size
        end = off + len(data)
        if end > len(out):
            out.extend(b"\0" * (end - len(out)))
        out[off:end] = data
    if len(patch) - i == 3:  # extension "truncar a N bytes"
        n = int.from_bytes(patch[i:i + 3], "big")
        if n < len(out):
            del out[n:]
    return bytes(out)


# ------------------------------------------------------------------------ BPS
def apply_bps(rom: bytes, patch: bytes) -> bytes:
    if patch[:4] != b"BPS1" or len(patch) < 19:
        raise PatchError("no es un parche BPS valido")
    src_crc = int.from_bytes(patch[-12:-8], "little")
    tgt_crc = int.from_bytes(patch[-8:-4], "little")
    pat_crc = int.from_bytes(patch[-4:], "little")
    if _crc(patch[:-4]) != pat_crc:
        raise PatchError("el archivo del parche esta danado (CRC)")
    i = 4
    src_size, i = _vlq(patch, i)
    tgt_size, i = _vlq(patch, i)
    meta, i = _vlq(patch, i)
    i += meta
    if len(rom) != src_size or _crc(rom) != src_crc:
        raise PatchError("esta ROM no es la version que espera el parche")
    out = bytearray(tgt_size)
    pos = src_rel = tgt_rel = 0
    end = len(patch) - 12
    while i < end:
        data, i = _vlq(patch, i)
        cmd, n = data & 3, (data >> 2) + 1
        if pos + n > tgt_size:
            raise PatchError("el parche se sale del tamano final")
        if cmd == 0:      # leer del origen en la misma posicion
            out[pos:pos + n] = rom[pos:pos + n]
            pos += n
        elif cmd == 1:    # datos nuevos incluidos en el parche
            out[pos:pos + n] = patch[i:i + n]
            i += n
            pos += n
        else:
            d, i = _vlq(patch, i)
            delta = -(d >> 1) if d & 1 else d >> 1
            if cmd == 2:  # copiar del origen
                src_rel += delta
                if src_rel < 0 or src_rel + n > len(rom):
                    raise PatchError("copia fuera de la ROM")
                out[pos:pos + n] = rom[src_rel:src_rel + n]
                src_rel += n
                pos += n
            else:         # copiar de lo ya escrito (puede solaparse)
                tgt_rel += delta
                if tgt_rel < 0:
                    raise PatchError("copia invalida")
                for _ in range(n):
                    out[pos] = out[tgt_rel]
                    pos += 1
                    tgt_rel += 1
    if _crc(out) != tgt_crc:
        raise PatchError("el resultado no coincide con el esperado (CRC)")
    return bytes(out)


# ------------------------------------------------------------------------ UPS
def apply_ups(rom: bytes, patch: bytes) -> bytes:
    if patch[:4] != b"UPS1" or len(patch) < 18:
        raise PatchError("no es un parche UPS valido")
    in_crc = int.from_bytes(patch[-12:-8], "little")
    out_crc = int.from_bytes(patch[-8:-4], "little")
    if _crc(patch[:-4]) != int.from_bytes(patch[-4:], "little"):
        raise PatchError("el archivo del parche esta danado (CRC)")
    i = 4
    in_size, i = _vlq(patch, i)
    out_size, i = _vlq(patch, i)
    if _crc(rom) not in (in_crc, out_crc):
        raise PatchError("esta ROM no es la version que espera el parche")
    out = bytearray(rom[:out_size].ljust(out_size, b"\0"))
    pos = 0
    end = len(patch) - 12
    while i < end:
        skip, i = _vlq(patch, i)
        pos += skip
        while i < end and patch[i] != 0:
            if pos < out_size:
                out[pos] ^= patch[i]
            pos += 1
            i += 1
        i += 1
        pos += 1
    if _crc(out) != out_crc and _crc(out) != in_crc:
        raise PatchError("el resultado no coincide con el esperado (CRC)")
    return bytes(out)


# -------------------------------------------------------------------- interfaz
def apply_patch(rom: bytes, patch: bytes) -> bytes:
    if patch[:5] in (b"PATCH", b"IPS32"):
        return apply_ips(rom, patch)
    if patch[:4] == b"BPS1":
        return apply_bps(rom, patch)
    if patch[:4] == b"UPS1":
        return apply_ups(rom, patch)
    raise PatchError("formato de parche desconocido (solo IPS, BPS y UPS)")


def find_patch(rom_path: Path) -> "Path | None":
    """Busca un parche con el mismo nombre que la ROM."""
    rom_path = Path(rom_path)
    folders = [rom_path.parent, rom_path.parent / "patches", PATCH_HOME]
    for folder in folders:
        if not folder.is_dir():
            continue
        names = {f.name.lower(): f for f in folder.iterdir() if f.is_file()}
        for ext in PATCH_EXTS:
            hit = names.get((rom_path.stem + ext).lower())
            if hit:
                return hit
    return None


def apply_file(rom_path: Path, patch_path: Path, out_path: Path) -> Path:
    """Escribe la ROM parcheada en out_path (si ya existe y esta al dia, la reusa)."""
    rom_path, patch_path, out_path = Path(rom_path), Path(patch_path), Path(out_path)
    if out_path.is_file() and out_path.stat().st_mtime >= max(
            rom_path.stat().st_mtime, patch_path.stat().st_mtime):
        return out_path
    rom = rom_path.read_bytes()
    patch = patch_path.read_bytes()
    try:
        result = apply_patch(rom, patch)
    except PatchError:
        if len(rom) % 1024 == 512:  # ROM de SNES con cabecera de copiadora
            result = apply_patch(rom[512:], patch)
        else:
            raise
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(result)
    return out_path
