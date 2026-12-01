"""Inspección segura y verificación de paquetes Android divididos."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath


MAX_ARCHIVE_FILES = 256
MAX_ARCHIVE_SIZE = 4 * 1024**3
MAX_METADATA_SIZE = 1 * 1024**2
RE_COMPONENT = re.compile(r"^[A-Za-z0-9._+-]+$")
RE_PACKAGE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")


class PackageProcessingError(RuntimeError):
    """Error legible al inspeccionar un paquete Android dividido."""


class PackageIntegrityError(PackageProcessingError):
    """El paquete o una de sus partes no pasó las comprobaciones de integridad."""


class InvalidPackageSignature(PackageIntegrityError):
    """Una firma es inválida o las partes no comparten certificado."""


@dataclass(frozen=True)
class VerifiedPart:
    name: str
    path: Path
    sha256: str
    certificate_sha256: str


def sha256_archivo(ruta: Path) -> str:
    digest = hashlib.sha256()
    with Path(ruta).open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1 << 20), b""):
            digest.update(bloque)
    return digest.hexdigest()


def verificar_apk(ruta: Path):
    """Devuelve estado y detalle de apksigner sin modificar el APK."""
    digest = sha256_archivo(ruta)
    exe = shutil.which("apksigner")
    if not exe:
        return None, (
            f"sha256 {digest[:16]}... | firma sin verificar "
            "(instala apksigner: sudo apt install apksigner)"
        )
    try:
        proceso = subprocess.run(
            [exe, "verify", "--print-certs", str(ruta)],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return None, f"sha256 {digest[:16]}... | no pude correr apksigner ({error})"
    if proceso.returncode != 0:
        return False, f"sha256 {digest[:16]}... | FIRMA INVALIDA"
    match = re.search(
        r"certificate SHA-256 digest:\s*([0-9a-fA-F]{64})",
        proceso.stdout or "",
    )
    certificate = f", certificado SHA-256: {match.group(1).lower()}" if match else ""
    return True, f"sha256 {digest[:16]}... | firma comprobada con apksigner{certificate}"


def _safe_member_path(info: zipfile.ZipInfo) -> PurePosixPath:
    name = info.filename
    plain = name[:-1] if info.is_dir() else name
    if (
        not plain
        or "\x00" in name
        or "\\" in name
        or name.startswith("/")
        or re.match(r"^[A-Za-z]:", name)
    ):
        raise PackageProcessingError(f"Nombre de archivo peligroso: {name!r}")

    components = plain.split("/")
    if any(
        component in ("", ".", "..") or not RE_COMPONENT.fullmatch(component)
        for component in components
    ):
        raise PackageProcessingError(f"Nombre de archivo no permitido: {name!r}")

    mode = info.external_attr >> 16
    kind = stat.S_IFMT(mode)
    if stat.S_ISLNK(mode):
        raise PackageProcessingError(f"El paquete contiene un enlace simbólico: {name!r}")
    if kind and kind not in (stat.S_IFDIR, stat.S_IFREG):
        raise PackageProcessingError(f"El paquete contiene un archivo especial: {name!r}")
    if info.is_dir() and kind == stat.S_IFREG:
        raise PackageProcessingError(f"Entrada ZIP inconsistente: {name!r}")
    if not info.is_dir() and kind == stat.S_IFDIR:
        raise PackageProcessingError(f"Entrada ZIP inconsistente: {name!r}")

    if (
        len(components) >= 2
        and [component.casefold() for component in components[:2]] == ["android", "obb"]
    ):
        valid_obb_dir = (
            info.is_dir()
            and len(components) <= 3
            and (
                len(components) < 3
                or RE_PACKAGE.fullmatch(components[2]) is not None
            )
        )
        valid_obb_file = (
            not info.is_dir()
            and len(components) == 4
            and RE_PACKAGE.fullmatch(components[2]) is not None
            and PurePosixPath(components[3]).suffix.lower() == ".obb"
        )
        if not (valid_obb_dir or valid_obb_file):
            raise PackageProcessingError(
                f"Ruta OBB no permitida: {name!r}; solo se admite "
                "Android/obb/<paquete>/*.obb."
            )
    return PurePosixPath(*components)


def _archive_metadata(extension: str) -> set[str]:
    return {
        ".xapk": {"manifest.json", "icon.png"},
        ".apks": {"toc.pb"},
        ".apkm": {"info.json", "manifest.json"},
    }.get(extension, {"manifest.json"})


def _extract_archive(archive: Path, destination: Path, log, cancelled, extension: str):
    apk_entries = []
    obb_entries = []
    metadata_info = None
    declared_size = 0
    file_count = 0
    seen = set()
    metadata_names = _archive_metadata(extension)
    try:
        with zipfile.ZipFile(archive) as source:
            for info in source.infolist():
                if cancelled():
                    raise PackageProcessingError("Verificación del paquete cancelada.")
                relative_path = _safe_member_path(info)
                key = relative_path.as_posix().casefold()
                if key in seen:
                    raise PackageProcessingError(
                        f"El paquete repite una ruta de archivo: {relative_path.as_posix()}"
                    )
                seen.add(key)
                if info.is_dir():
                    continue

                file_count += 1
                declared_size += info.file_size
                if file_count > MAX_ARCHIVE_FILES:
                    raise PackageProcessingError(
                        f"El paquete supera el máximo de {MAX_ARCHIVE_FILES} archivos."
                    )
                if declared_size > MAX_ARCHIVE_SIZE:
                    raise PackageProcessingError(
                        "El tamaño descomprimido del paquete supera el límite de "
                        f"{MAX_ARCHIVE_SIZE} bytes."
                    )

                is_metadata = (
                    len(relative_path.parts) == 1
                    and relative_path.name.lower() in metadata_names
                )
                if is_metadata:
                    if info.file_size > MAX_METADATA_SIZE:
                        raise PackageProcessingError(
                            f"{relative_path.name} supera el tamaño máximo permitido."
                        )
                    if extension == ".xapk":
                        log(f"ℹ Se ignora {relative_path.name}; no se extrae ni se ejecuta.")
                    if relative_path.suffix.lower() == ".json":
                        if metadata_info is not None:
                            raise PackageProcessingError(
                                "El paquete contiene más de un archivo JSON de metadatos."
                            )
                        metadata_info = info
                elif relative_path.suffix.lower() == ".apk":
                    apk_entries.append((info, relative_path))
                elif (
                    len(relative_path.parts) == 4
                    and [part.casefold() for part in relative_path.parts[:2]]
                    == ["android", "obb"]
                    and relative_path.suffix.lower() == ".obb"
                ):
                    obb_entries.append((info, relative_path))
                else:
                    raise PackageProcessingError(
                        f"Archivo adicional no soportado: {relative_path.as_posix()}"
                    )

            if not apk_entries:
                raise PackageProcessingError("El paquete no contiene archivos APK.")

            metadata = {}
            if metadata_info is not None:
                try:
                    raw = source.read(metadata_info).decode("utf-8")
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        metadata = parsed
                    else:
                        log("⚠ Los metadatos JSON no son un objeto; se ignorará su información.")
                except (UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile) as error:
                    log(f"⚠ No se pudieron leer los metadatos ({error}); se usarán los nombres de los APK.")

            root = destination.resolve()
            extracted_apks = []
            extracted_obbs = []
            actual_size = 0
            for info, relative_path in [*apk_entries, *obb_entries]:
                if cancelled():
                    raise PackageProcessingError("Verificación del paquete cancelada.")
                output_path = destination.joinpath(*relative_path.parts)
                output_path.parent.mkdir(parents=True, exist_ok=True)
                if not output_path.resolve().is_relative_to(root):
                    raise PackageProcessingError(
                        f"Ruta de extracción fuera de la carpeta temporal: {relative_path}"
                    )
                written = 0
                with source.open(info) as incoming, output_path.open("xb") as outgoing:
                    while True:
                        if cancelled():
                            raise PackageProcessingError("Verificación del paquete cancelada.")
                        block = incoming.read(1 << 20)
                        if not block:
                            break
                        written += len(block)
                        actual_size += len(block)
                        if actual_size > MAX_ARCHIVE_SIZE:
                            raise PackageProcessingError(
                                "El tamaño real descomprimido del paquete supera el límite de "
                                f"{MAX_ARCHIVE_SIZE} bytes."
                            )
                        outgoing.write(block)
                if written != info.file_size:
                    raise PackageProcessingError(
                        f"El tamaño no coincide para {relative_path.as_posix()}."
                    )
                if relative_path.suffix.lower() == ".apk":
                    with output_path.open("rb") as apk_file:
                        if apk_file.read(4) != b"PK\x03\x04":
                            raise PackageIntegrityError(
                                f"{relative_path.as_posix()} no tiene cabecera ZIP de APK."
                            )
                    extracted_apks.append((relative_path, output_path))
                else:
                    extracted_obbs.append((relative_path, output_path))
            return metadata, extracted_apks, extracted_obbs
    except (PackageProcessingError, PackageIntegrityError):
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, OSError, RuntimeError) as error:
        raise PackageProcessingError(f"No se pudo extraer el paquete: {error}") from error


def _select_base(metadata: dict, apks: list, extension: str):
    if not apks:
        raise PackageProcessingError("El paquete no contiene un APK base.")

    def is_config(part):
        return part[0].name.casefold().startswith(("config.", "split_config."))

    def choose(candidates, reason):
        candidates = [part for part in candidates if not is_config(part)]
        if len(candidates) > 1:
            names = ", ".join(sorted(part[0].as_posix() for part in candidates))
            raise PackageProcessingError(
                f"No se pudo identificar un único APK base ({reason}): {names}"
            )
        return candidates[0] if candidates else None

    base = None
    split_apks = metadata.get("split_apks")
    if isinstance(split_apks, list):
        names = set()
        for item in split_apks:
            if not isinstance(item, dict) or str(item.get("id", "")).casefold() != "base":
                continue
            name = next(
                (
                    item.get(key)
                    for key in ("file", "filename", "name")
                    if isinstance(item.get(key), str)
                ),
                "",
            )
            if name:
                relative = PurePosixPath(name)
                names.update((relative.as_posix().casefold(), relative.name.casefold()))
        if names:
            base = choose(
                [
                    part
                    for part in apks
                    if part[0].as_posix().casefold() in names
                    or part[0].name.casefold() in names
                ],
                'split_apks con id "base"',
            )

    if base is None:
        package_name = metadata.get("package_name") or metadata.get("packageName")
        if isinstance(package_name, str) and package_name:
            base = choose(
                [
                    part
                    for part in apks
                    if part[0].name.casefold() == f"{package_name}.apk".casefold()
                ],
                "package_name",
            )
    if base is None:
        base = choose(
            [part for part in apks if part[0].name.casefold() == "base.apk"],
            "base.apk",
        )
    if base is None and extension == ".apks":
        base = choose(
            [part for part in apks if part[0].name.casefold() == "base-master.apk"],
            "base-master.apk de .apks",
        )
    if base is None and len(apks) == 1:
        base = choose(apks, "APK único")
    if base is None:
        names = ", ".join(sorted(part[0].as_posix() for part in apks))
        raise PackageProcessingError(
            f"No se pudo identificar un único APK base en el paquete. APK encontrados: {names}"
        )
    return base, [part for part in apks if part != base]


def procesar_archivo_local(
    archivo: Path,
    carpeta_salida: Path,
    log,
    cancelado=lambda: False,
    incluir_sha256_completo: bool = False,
):
    """Extrae y verifica temporalmente un paquete dividido; no instala ni modifica el original."""
    archive = Path(archivo).expanduser()
    if not archive.is_file():
        raise PackageProcessingError(f"No se encontró el archivo local: {archive}")
    extension = archive.suffix.lower()
    if extension not in (".xapk", ".apks", ".apkm"):
        raise PackageProcessingError("El archivo debe ser .xapk, .apks o .apkm.")
    if cancelado():
        raise PackageProcessingError("Verificación del paquete cancelada.")
    if not zipfile.is_zipfile(archive):
        raise PackageIntegrityError(f"{archive.name} no es un paquete ZIP válido.")

    output_root = Path(carpeta_salida)
    extracted_root = output_root / "extraidos"
    extracted_root.mkdir(parents=True, exist_ok=True)
    log(f"▶ Validando rutas y extrayendo las partes de {archive.name}...")
    metadata, apks, obbs = _extract_archive(
        archive, extracted_root, log, cancelado, extension
    )
    base, splits = _select_base(metadata, apks, extension)
    ordered = [base, *sorted(splits, key=lambda part: part[0].as_posix().casefold())]

    original_certificate = None
    verified_parts = []
    for relative_path, apk_path in ordered:
        if cancelado():
            raise PackageProcessingError("Verificación del paquete cancelada.")
        state, details = verificar_apk(apk_path)
        digest = sha256_archivo(apk_path)
        if incluir_sha256_completo:
            log(
                f"🔎 {relative_path.as_posix()}: SHA-256 completo: {digest} | {details}"
            )
        else:
            log(f"🔎 {relative_path.as_posix()}: {details}")
        if state is None:
            raise PackageProcessingError(
                f"{relative_path.name}: firma SIN verificar. Instala apksigner; no se guardaron partes."
            )
        if state is False:
            raise InvalidPackageSignature(
                f"{relative_path.name}: firma inválida; no se guardaron partes."
            )
        certificate_match = re.search(
            r"certificado SHA-256:\s*([0-9a-f]{64})", details, re.IGNORECASE
        )
        if not certificate_match:
            raise PackageIntegrityError(
                f"{relative_path.name}: apksigner no informó la huella SHA-256 del certificado."
            )
        certificate = certificate_match.group(1).lower()
        if original_certificate is None:
            original_certificate = certificate
        elif certificate != original_certificate:
            raise InvalidPackageSignature(
                "Las partes tienen huellas de certificado distintas; no se guardó ninguna."
            )
        verified_parts.append(
            VerifiedPart(relative_path.as_posix(), apk_path, digest, certificate)
        )

    for relative_path, _obb_path in obbs:
        if cancelado():
            raise PackageProcessingError("Verificación del paquete cancelada.")
        log(f"📦 OBB extraído: {relative_path.as_posix()}")
    return True, (
        f"Partes verificadas y separadas temporalmente: {len(verified_parts)}\n"
        f"Huella ORIGINAL: {original_certificate}"
    ), verified_parts
