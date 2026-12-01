"""Tienda de complementos de EAGLE FOX (logica sin Qt, se puede probar por separado).

Fuentes que sabe instalar:
  github     ultima version publicada en GitHub (solo si el proyecto adjunta un zip para Chromium)
  webstore   una extension de la Chrome Web Store, por ID o enlace
  local      un addon .user.js / .css que viene con EAGLE FOX, en la carpeta addons_catalogo/
  zip / crx  un .zip o .crx en una direccion https
  userscript un archivo .user.js / .js / .css para la carpeta de addons

Qt solo acepta extensiones Manifest V3 con manifest.json en la raiz del zip: aqui se
descargan, se convierten (CRX -> ZIP), se normalizan y se validan antes de instalarlas.
Puedes anadir tus propias entradas en  <carpeta de datos>/catalogo_addons.json
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import struct
import urllib.request
import zipfile
from dataclasses import dataclass, fields
from pathlib import Path

from util import app_dir, data_dir

MAX_BYTES = 64 * 1024 * 1024
MAX_SCRIPT_BYTES = 2 * 1024 * 1024
UA = "EAGLE-FOX/0.2 (tienda de complementos)"
CHROMIUM_VERSION = "140.0.0.0"
CWS_URL = ("https://clients2.google.com/service/update2/crx?response=redirect&prodversion={ver}"
           "&acceptformat=crx2,crx3&x=id%3D{id}%26installsource%3Dondemand%26uc")
_ID_RE = re.compile(r"[a-p]{32}")


class AddonError(Exception):
    """Error con un mensaje listo para mostrar al usuario."""


@dataclass
class CatalogItem:
    id: str
    name: str
    description: str = ""
    kind: str = "zip"          # github | webstore | zip | crx | userscript | local
    url: str = ""
    repo: str = ""             # github: "usuario/repositorio"
    asset_suffix: str = ""     # github: final del nombre del archivo a bajar
    webstore_id: str = ""
    sha256: str = ""           # opcional: si lo pones, se verifica la descarga


BUILTIN: list[CatalogItem] = [
    CatalogItem(
        id="ublock-origin-lite",
        name="uBlock Origin Lite",
        description="Bloqueador de anuncios y rastreadores (Manifest V3). Sustituye a uBlock Origin clasico, "
                    "que es Manifest V2 y Qt no puede cargar.",
        kind="webstore", webstore_id="ddkjiahejlhfcafbddmgiahcphecmpfh",
    ),
    CatalogItem(
        id="clear-urls",
        name="Clear URLs (userscript)",
        description="Quita parametros de rastreo (utm_*, fbclid, gclid...) de la barra y de los enlaces.",
        kind="local", url="clear-urls.user.js",
    ),
    CatalogItem(
        id="youtube-adblock",
        name="YouTube Adblock (userscript)",
        description="Bloquea anuncios de YouTube directamente en la pagina: oculta superposiciones de publicidad, salta el boton 'Saltar anuncio' y avanza los anuncios pre-roll, mid-roll y de Shorts. No necesita extensiones de Chrome ni APIs de Manifest V3.",
        kind="local", url="youtube-adblock.user.js",
    ),
    CatalogItem(
        id="google-result-tabs",
        name="Google: pestañas IA, Videos, Imágenes, Maps, Libros",
        description="En la pagina de resultados de Google agrega las pestañas Todo, IA, Videos, Imágenes, Maps, Noticias y Libros para filtrar sin salir de los resultados. No pide registro ni cuenta de Google.",
        kind="local", url="google-result-tabs.user.js",
    ),
]


def catalog() -> list[CatalogItem]:
    """Catalogo integrado + el del usuario (catalogo_addons.json)."""
    items = list(BUILTIN)
    p = data_dir() / "catalogo_addons.json"
    if p.is_file():
        allowed = {f.name for f in fields(CatalogItem)}
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = []
        for d in raw if isinstance(raw, list) else []:
            if isinstance(d, dict) and d.get("id") and d.get("name"):
                try:
                    items.append(CatalogItem(**{k: str(v) for k, v in d.items() if k in allowed}))
                except TypeError:
                    continue
    return items


# ------------------------------------------------------------------ red
def fetch(url: str, limit: int = MAX_BYTES) -> bytes:
    if not url.lower().startswith("https://"):
        raise AddonError("Solo se permiten descargas https.")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            buf = bytearray()
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                buf += chunk
                if len(buf) > limit:
                    raise AddonError("La descarga es demasiado grande.")
            return bytes(buf)
    except AddonError:
        raise
    except Exception as exc:  # noqa: BLE001 - red, DNS, TLS, 404...
        raise AddonError(f"No se pudo descargar: {exc}") from exc


def github_asset_url(repo: str, suffix: str) -> str:
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise AddonError(f"Repositorio no valido: {repo}")
    data = json.loads(fetch(f"https://api.github.com/repos/{repo}/releases/latest", 2 * 1024 * 1024))
    for a in data.get("assets", []):
        if str(a.get("name", "")).endswith(suffix):
            return str(a["browser_download_url"])
    raise AddonError(f"La ultima version de {repo} no trae un archivo '*{suffix}'.")


def webstore_id(text: str) -> str:
    m = _ID_RE.search(text.strip().lower())
    if not m:
        raise AddonError("No encontre un ID de extension (32 letras de la a a la p) en ese texto.")
    return m.group(0)


# ------------------------------------------------------------------ formatos
def crx_to_zip(data: bytes) -> bytes:
    """Quita la cabecera de un .crx (versiones 2 y 3) y devuelve el zip de dentro."""
    if data[:2] == b"PK":
        return data
    if data[:4] != b"Cr24":
        raise AddonError("El archivo no es un .crx ni un .zip.")
    version = struct.unpack("<I", data[4:8])[0]
    if version == 3:
        start = 12 + struct.unpack("<I", data[8:12])[0]
    elif version == 2:
        pk, sig = struct.unpack("<II", data[8:16])
        start = 16 + pk + sig
    else:
        raise AddonError(f"Version de CRX no soportada: {version}")
    if data[start:start + 2] != b"PK":
        raise AddonError("CRX danado: no se encontro el zip.")
    return data[start:]


def normalize_zip(data: bytes) -> tuple[bytes, dict]:
    """Devuelve (zip con manifest.json en la raiz, manifest). Exige Manifest V3."""
    try:
        zin = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise AddonError("El archivo descargado no es un zip valido.") from exc
    names = [n for n in zin.namelist() if not n.endswith("/")]
    for n in names:
        if n.startswith(("/", "\\")) or ".." in Path(n).parts or re.match(r"^[A-Za-z]:", n):
            raise AddonError(f"Ruta peligrosa dentro del zip: {n}")
    prefix = ""
    if "manifest.json" not in names:
        cands = [n for n in names if n.endswith("/manifest.json") and n.count("/") == 1]
        if len(cands) != 1:
            raise AddonError("El paquete no tiene manifest.json en la raiz.")
        prefix = cands[0][: -len("manifest.json")]
    try:
        manifest = json.loads(zin.read(prefix + "manifest.json").decode("utf-8-sig"))
    except (ValueError, KeyError) as exc:
        raise AddonError("manifest.json no se puede leer.") from exc
    if manifest.get("manifest_version") != 3:
        raise AddonError(
            f"'{manifest.get('name', '?')}' usa Manifest V{manifest.get('manifest_version', '?')}. "
            "Qt solo admite Manifest V3: busca la version MV3 (por ejemplo uBlock Origin Lite)."
        )
    if not prefix:
        return data, manifest
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in names:
            if n.startswith(prefix):
                zout.writestr(n[len(prefix):], zin.read(n))
    return out.getvalue(), manifest


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", text)[:80] or "addon"


def cache_dir() -> Path:
    d = data_dir() / "descargas_addons"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------ operacion principal
def prepare(item: CatalogItem, addons_dir: Path | None = None) -> tuple[str, Path, str]:
    """Descarga y valida. Devuelve (tipo, ruta, nombre):
       tipo "extension" -> zip listo para hub.install(); tipo "userscript" -> archivo ya guardado."""
    kind = item.kind
    if kind == "userscript":
        data = fetch(item.url, MAX_SCRIPT_BYTES)
        _check_hash(data, item.sha256)
        ext = ".css" if item.url.lower().split("?")[0].endswith(".css") else ".user.js"
        if addons_dir is None:
            from addons import addons_folder
            addons_dir = addons_folder()
        dest = addons_dir / (_safe(item.id) + ext)
        dest.write_bytes(data)
        return "userscript", dest, item.name

    if kind == "local":
        src_dir = (app_dir() / "addons_catalogo").resolve()
        src = (src_dir / Path(item.url).name).resolve()  # solo el nombre: nada de rutas con ..
        if src.parent != src_dir or not src.is_file():
            raise AddonError(f"Falta el archivo {item.url} en la carpeta addons_catalogo.")
        if addons_dir is None:
            from addons import addons_folder
            addons_dir = addons_folder()
        dest = addons_dir / (_safe(item.id) + (".css" if src.suffix.lower() == ".css" else ".user.js"))
        dest.write_bytes(src.read_bytes())
        return "userscript", dest, item.name

    if kind == "github":
        url = github_asset_url(item.repo, item.asset_suffix or ".zip")
    elif kind == "webstore":
        url = CWS_URL.format(ver=CHROMIUM_VERSION, id=webstore_id(item.webstore_id or item.url))
    elif kind in ("zip", "crx"):
        url = item.url
    else:
        raise AddonError(f"Tipo de origen desconocido: {kind}")

    raw = fetch(url)
    _check_hash(raw, item.sha256)
    zdata, manifest = normalize_zip(crx_to_zip(raw))
    name = str(manifest.get("name", item.name))
    if name.startswith("__MSG_"):  # nombre localizado: usa el del catalogo
        name = item.name
    dest = cache_dir() / f"{_safe(item.id)}-{_safe(str(manifest.get('version', '0')))}.zip"
    dest.write_bytes(zdata)
    return "extension", dest, name


def _check_hash(data: bytes, expected: str) -> None:
    if expected and hashlib.sha256(data).hexdigest().lower() != expected.strip().lower():
        raise AddonError("La suma SHA-256 no coincide: la descarga no es la esperada.")


def prepare_from_path(text: str) -> tuple[str, str]:
    """Para "instalar desde archivo": acepta una carpeta con manifest.json, el propio manifest.json,
    un .zip o un .crx. Devuelve (ruta lista para hub.install, nombre)."""
    p = Path(text.strip().strip('"').strip("'")).expanduser()
    if p.name.lower() == "manifest.json":
        p = p.parent  # error muy comun: se elige el archivo en vez de su carpeta
    if p.is_dir():
        mf = p / "manifest.json"
        if not mf.is_file():
            raise AddonError(f"La carpeta no tiene manifest.json: {p}")
        try:
            manifest = json.loads(mf.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise AddonError("manifest.json no se puede leer.") from exc
        if manifest.get("manifest_version") != 3:
            raise AddonError(f"'{manifest.get('name', p.name)}' usa Manifest V{manifest.get('manifest_version', '?')}: "
                             "Qt solo admite Manifest V3.")
        name = str(manifest.get("name", p.name))
        return str(p), p.name if name.startswith("__MSG_") else name
    if p.is_file() and p.suffix.lower() in (".zip", ".crx"):
        zdata, manifest = normalize_zip(crx_to_zip(p.read_bytes()))
        name = str(manifest.get("name", p.stem))
        if name.startswith("__MSG_"):
            name = p.stem
        dest = cache_dir() / f"{_safe(p.stem)}-{_safe(str(manifest.get('version', '0')))}.zip"
        dest.write_bytes(zdata)
        return str(dest), name
    raise AddonError("No existe esa ruta, o no es una carpeta, un .zip ni un .crx.")
