#!/usr/bin/env python3
"""EAGLE FOX - Descargador de APKs: Aurora Store, MicroG e IzzyOnDroid.

Ejecutar con el Python del entorno de Eagle Fox (el de PyQt6 con codecs), no con el del sistema.
"""
from __future__ import annotations

from email.message import Message
from html.parser import HTMLParser
import ipaddress
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from apk_packages import sha256_archivo, verificar_apk

from PyQt6.QtCore import QThread, pyqtSignal, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QComboBox, QTextEdit, QMessageBox, QFileDialog
)
# QtWebEngineWidgets debe importarse ANTES de crear QCoreApplication/QApplication
# (requisito de QtWebEngine). Se importa perezoso en el modo web, pero el módulo
# debe estar cargado con antelación para que no falle al crear la ventana.
try:  # pragma: no cover - solo falla en entornos sin QtWebEngine
    from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
except Exception:
    QWebEngineView = None

CARPETA_DESCARGAS = Path.home() / "Descargas" / "EagleFox_APKs"
RE_PAQUETE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")


# ----------------------------------------------------------------------------- utilidades
def extraer_package_id(texto: str) -> str:
    texto = texto.strip()
    match = re.search(r"[?&]id=([a-zA-Z0-9._-]+)", texto)
    if match:
        return match.group(1)
    return texto


def nombre_seguro(nombre, defecto: str = "split") -> str:
    """Nombre de archivo apto: sin rutas, sin '..', sin caracteres raros (viene de internet)."""
    n = re.sub(r"[^A-Za-z0-9._+-]", "_", Path(str(nombre)).name).lstrip(".")
    return n or defecto


# ------------------------------------------------- GitHub / GitLab Releases (como Obtainium)
# No usa ningun dispensador ni indice: lee la API publica del repositorio, toma el .apk que el
# propio desarrollador subio al ultimo release y lo descarga. Solo libreria estandar.
API_GITHUB = "https://api.github.com"
API_GITLAB = "https://gitlab.com/api/v4"
WEB_GITLAB = "https://gitlab.com"
AURORA_STORE_REPO = "https://gitlab.com/AuroraOSS/AuroraStore"
MICROG_REPO = "microg/GmsCore"
USER_AGENT = "EagleFox-APK-Downloader/1.0"
TIMEOUT_RED = 30
MAX_RELEASES = 15
MAX_AFTV_REDIRECTS = 5
RE_SEGMENTO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
# Si un release trae varios APK (uno por arquitectura) se prefiere el universal y luego arm64.
PREFERENCIA_ABI = ("universal", "arm64-v8a", "arm64", "aarch64")
IZZY_BASE_URL = "https://apt.izzysoft.de/fdroid/repo"
MAX_INDICE_JSON = 64_000_000
_FIN_RUTA_GITLAB = {"-", "tree", "blob", "releases", "tags", "issues", "merge_requests",
                    "commit", "commits", "pipelines"}


class ErrorDescarga(RuntimeError):
    """Error que no debe provocar un cambio automático de fuente."""


class PaqueteNoDisponible(ErrorDescarga):
    """La fuente respondió, pero no ofrece el paquete pedido."""


class FuenteNoDisponible(ErrorDescarga):
    """La fuente no respondió o devolvió un error temporal del servidor."""


class ErrorIntegridad(ErrorDescarga):
    """El APK descargado no coincide con los datos esperados."""


class FirmaInvalida(ErrorIntegridad):
    """apksigner rechazó la firma del APK."""


class DescargaCancelada(ErrorDescarga):
    """El usuario interrumpió la descarga."""


# Formato observado el 2026-11-20: el código abre #redirect_message; "+" muestra
# #info_url/#copy_url.
class _AftvDestinationParser(HTMLParser):
    _VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.destinations = []
        self._depth = 0
        self._redirect_depth = None
        self._info_depth = None
        self._copy_depth = None
        self._copy_url = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "div" and values.get("id") == "redirect_message":
            self._redirect_depth = self._depth
        elif tag == "div" and values.get("id") == "info_url":
            self._info_depth = self._depth
        elif (
            tag == "a"
            and self._redirect_depth is not None
            and values.get("href")
        ):
            self.destinations.append(values["href"].strip())
        elif (
            tag == "span"
            and self._info_depth is not None
            and values.get("id") == "copy_url"
        ):
            self._copy_depth = self._depth
            self._copy_url = []
        if tag not in self._VOID_TAGS:
            self._depth += 1

    def handle_endtag(self, tag):
        if tag not in self._VOID_TAGS:
            self._depth = max(0, self._depth - 1)
        if self._copy_depth is not None and self._depth <= self._copy_depth:
            value = "".join(self._copy_url).strip()
            if value:
                self.destinations.append(value)
            self._copy_depth = None
        if self._redirect_depth is not None and self._depth <= self._redirect_depth:
            self._redirect_depth = None
        if self._info_depth is not None and self._depth <= self._info_depth:
            self._info_depth = None

    def handle_data(self, data):
        if self._copy_depth is not None:
            self._copy_url.append(data)


def _validate_public_host(host: str, port: int | None) -> None:
    normalized = host.rstrip(".").casefold()
    if normalized == "localhost" or normalized.endswith((".localhost", ".local")):
        raise ErrorDescarga("No se permiten destinos localhost ni de red local.")
    try:
        addresses = {ipaddress.ip_address(normalized)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(result[4][0])
                for result in socket.getaddrinfo(
                    normalized, port or 443, type=socket.SOCK_STREAM
                )
            }
        except (OSError, ValueError) as error:
            raise ErrorDescarga(f"No se pudo resolver el dominio {host}: {error}") from error
    if not addresses or any(not address.is_global for address in addresses):
        raise ErrorDescarga("No se permiten destinos con IP privada o no pública.")


def _validate_aftv_url(url: str) -> urllib.parse.SplitResult:
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise ErrorDescarga(f"URL inválida: {error}") from error
    if (
        parts.scheme.lower() != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or any(character in url for character in "\r\n\t")
    ):
        raise ErrorDescarga("Solo se admiten URL https válidas, sin credenciales.")
    _validate_public_host(parts.hostname, port)
    return parts


class _AftvRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_AFTV_REDIRECTS
    max_repeats = 3

    def __init__(self):
        super().__init__()
        self._redirect_count = 0

    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        self._redirect_count += 1
        if self._redirect_count > MAX_AFTV_REDIRECTS:
            raise urllib.error.URLError("Demasiadas redirecciones al resolver la URL.")
        _validate_aftv_url(new_url)
        return super().redirect_request(
            request, file_pointer, code, message, headers, new_url
        )


def _open_aftv_url(url: str, accept: str = "*/*"):
    _validate_aftv_url(url)
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": accept}
    )
    opener = urllib.request.build_opener(_AftvRedirectHandler())
    return opener.open(request, timeout=TIMEOUT_RED)


def _read_aftv_page(url: str) -> tuple[str, str]:
    try:
        with _open_aftv_url(url, "text/html,application/xhtml+xml") as response:
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
            if content_type != "text/html" and content_type != "application/xhtml+xml":
                raise ErrorDescarga(
                    f"El servicio AFTV no devolvió una página HTML (Content-Type: {content_type or 'desconocido'})."
                )
            body = response.read(2 * 1024 * 1024 + 1)
            if len(body) > 2 * 1024 * 1024:
                raise ErrorDescarga("La página de resolución AFTV supera el tamaño permitido.")
            return response.geturl(), body.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404:
            raise ErrorDescarga("El código o URL AFTV no existe (HTTP 404).") from error
        raise ErrorDescarga(f"AFTV respondió HTTP {error.code}.") from error
    except urllib.error.URLError as error:
        reason = error.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise ErrorDescarga("Se agotó el tiempo al consultar AFTV.") from error
        raise ErrorDescarga(f"No se pudo conectar con AFTV: {reason}") from error
    except (TimeoutError, socket.timeout) as error:
        raise ErrorDescarga("Se agotó el tiempo al consultar AFTV.") from error


def resolver_entrada_aftv(value: str) -> str:
    value = value.strip()
    if re.fullmatch(r"[0-9]+", value):
        url = f"https://go.aftvnews.com/{value}"
    else:
        try:
            parts = urllib.parse.urlsplit(value)
        except ValueError as error:
            raise ErrorDescarga(f"URL inválida: {error}") from error
        _validate_aftv_url(value)
        host = (parts.hostname or "").rstrip(".").casefold()
        if host != "go.aftvnews.com":
            return value
        match = re.fullmatch(r"/([0-9]+)\+?/?", parts.path)
        if not match or parts.query or parts.fragment:
            raise ErrorDescarga("Usa un código numérico o una URL HTTPS válida.")
        url = f"https://go.aftvnews.com/{match.group(1)}" + (
            "+" if parts.path.rstrip("/").endswith("+") else ""
        )

    final_url, html = _read_aftv_page(url)
    parser = _AftvDestinationParser()
    parser.feed(html)
    candidates = []
    for candidate in parser.destinations:
        resolved = urllib.parse.urljoin(final_url, candidate)
        if resolved not in candidates:
            candidates.append(resolved)
    if len(candidates) != 1:
        raise ErrorDescarga(
            "AFTV no devolvió un único destino; verifica que el código exista."
        )
    _validate_aftv_url(candidates[0])
    return candidates[0]


def parsear_repo(texto: str):
    """'https://github.com/u/r', 'gitlab.com/g/s/p', 'u/r filtro' -> (host, ruta, filtro).
    host es 'github' o 'gitlab'. Lanza ValueError con un mensaje legible si no se reconoce."""
    partes = texto.strip().split(None, 1)
    if not partes:
        raise ValueError("Escribe el enlace del repositorio (ej. https://github.com/usuario/proyecto).")
    ref = partes[0]
    filtro = partes[1].strip()[:60] if len(partes) > 1 else ""
    m = re.match(r"^(?:https?://)?(?:www\.)?(github\.com|gitlab\.com)/(.+)$", ref, re.I)
    if m:
        host, resto = m.group(1).lower().split(".")[0], m.group(2)
    elif "://" not in ref and ref.count("/") == 1:
        host, resto = "github", ref          # 'usuario/proyecto' sin dominio = GitHub
    else:
        raise ValueError("Solo se admiten enlaces de github.com y gitlab.com "
                         "(o 'usuario/proyecto' para GitHub).")
    segs = [s for s in re.split(r"[?#]", resto)[0].split("/") if s]
    if host == "github":
        segs = segs[:2]
    else:                                     # GitLab admite subgrupos: grupo/sub/proyecto
        for i, s in enumerate(segs):
            if i >= 2 and s in _FIN_RUTA_GITLAB:
                segs = segs[:i]
                break
    if segs:
        segs[-1] = re.sub(r"\.git$", "", segs[-1], flags=re.I)
    if len(segs) < 2 or not all(RE_SEGMENTO.match(s) for s in segs):
        raise ValueError("No reconozco ese repositorio. Usa https://github.com/usuario/proyecto "
                         "o https://gitlab.com/grupo/proyecto.")
    return host, "/".join(segs), filtro


def _url_segura(url: str) -> bool:
    return urllib.parse.urlsplit(url).scheme == "https"


class _SoloHttps(urllib.request.HTTPRedirectHandler):
    """Sigue redirecciones (GitHub redirige las descargas a otro dominio) pero nunca a http."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _url_segura(newurl):
            raise urllib.error.URLError(f"redireccion no segura bloqueada: {newurl[:100]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SoloHttps())


def _abrir(url: str, aceptar: str = "*/*"):
    if not _url_segura(url):
        raise RuntimeError(f"URL no segura (solo se admite https): {url[:100]}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": aceptar})
    return _OPENER.open(req, timeout=TIMEOUT_RED)


def _json_api(url: str, no_encontrado: str | None = None):
    try:
        with _abrir(url, "application/json") as r:
            return json.loads(r.read(8_000_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 404:
            raise PaqueteNoDisponible(no_encontrado or "repositorio no encontrado, o es privado (404)")
        if e.code in (403, 429):
            raise ErrorDescarga("la API limitó las consultas (HTTP %d). Espera un rato y reintenta; "
                                "GitHub permite unas 60 por hora sin cuenta." % e.code)
        if e.code >= 500:
            raise FuenteNoDisponible(f"la API respondió HTTP {e.code}")
        raise ErrorDescarga(f"la API respondió HTTP {e.code}")
    except urllib.error.URLError as e:
        raise FuenteNoDisponible(f"sin conexión con la API: {e}")
    except (OSError, ValueError) as e:
        raise ErrorDescarga(f"respuesta inválida de la API: {e}")


def _validar_paquete(paquete: str) -> str:
    paquete = str(paquete).strip()
    if not RE_PAQUETE.fullmatch(paquete):
        raise ValueError("ID de paquete inválido. Usa un identificador como org.telegram.messenger.")
    return paquete


def _version_codigo(entrada):
    try:
        return int(entrada["versionCode"])
    except (KeyError, TypeError, ValueError):
        return None


def _preferencia_arquitectura(entrada):
    nativecode = entrada.get("nativecode") or []
    if isinstance(nativecode, str):
        nativecode = [nativecode]
    return 0 if "arm64-v8a" in nativecode else 1


def _elegir_version(entradas, sugerida=None):
    candidatas = [e for e in entradas if isinstance(e, dict) and _version_codigo(e) is not None]
    if not candidatas:
        raise ErrorDescarga("el índice no contiene versiones APK válidas")
    try:
        sugerida = int(sugerida) if sugerida is not None else None
    except (TypeError, ValueError):
        sugerida = None
    if sugerida is not None:
        coincidencias = [e for e in candidatas if _version_codigo(e) == sugerida]
        if coincidencias:
            return min(coincidencias, key=_preferencia_arquitectura)
    version_maxima = max(_version_codigo(e) for e in candidatas)
    return min((e for e in candidatas if _version_codigo(e) == version_maxima),
               key=_preferencia_arquitectura)


def _seleccionar_datos_indice(datos, paquete, nombre_repo):
    claves = sorted(str(k) for k in datos) if isinstance(datos, dict) else []
    if (not isinstance(datos, dict) or not isinstance(datos.get("apps"), list)
            or not isinstance(datos.get("packages"), dict)):
        raise ErrorDescarga(
            f"Índice inválido de {nombre_repo}; claves de primer nivel encontradas: "
            f"{', '.join(claves) if claves else '(ninguna)'}"
        )
    app = next((a for a in datos["apps"]
                if isinstance(a, dict) and a.get("packageName") == paquete), None)
    entradas = datos["packages"].get(paquete)
    if app is None or not isinstance(entradas, list) or not entradas:
        raise PaqueteNoDisponible(f"{nombre_repo} no tiene el paquete {paquete}")
    return _elegir_version(entradas, app.get("suggestedVersionCode"))


def clasificar_entrada_automatica(texto: str) -> tuple:
    texto = texto.strip()
    if "play.google.com" in texto.lower():
        raise ValueError("El modo Automático no consulta Play Store; pega un ID de paquete.")
    if re.match(r"^(?:https?://)?(?:www\.)?(?:github\.com|gitlab\.com)/", texto, re.I):
        parsear_repo(texto)
        return "releases", texto
    if "://" not in texto and texto.count("/") == 1:
        parsear_repo(texto)
        return "releases", texto
    paquete = _validar_paquete(extraer_package_id(texto))
    return "paquete", paquete


def _nombre_apk(nombre, url: str) -> str:
    """Nombre de archivo .apk seguro, o '' si el elemento no es un APK."""
    base = Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name
    for cand in (str(nombre or ""), base):
        if cand.lower().endswith(".apk"):
            return nombre_seguro(cand)
    return ""


def _apk(nombre, url, sha: str = ""):
    if not isinstance(url, str):
        return None
    f = _nombre_apk(nombre, url)
    sha = sha.lower() if isinstance(sha, str) else ""
    return {"fname": f, "url": url, "sha256": sha if RE_SHA256.match(sha) else ""} if f else None


def _sin_repetidos(apks):
    vistos, out = set(), []
    for a in apks:
        if a and a["url"] not in vistos:
            vistos.add(a["url"])
            out.append(a)
    return out


def _releases_github(ruta: str):
    datos = _json_api(f"{API_GITHUB}/repos/{ruta}/releases?per_page={MAX_RELEASES}")
    if not isinstance(datos, list):
        raise RuntimeError("respuesta inesperada de GitHub")
    out = []
    for r in datos:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        apks = []
        for a in r.get("assets") or []:
            if isinstance(a, dict):
                dig = a.get("digest")      # "sha256:<hex>"; GitHub lo publica en releases recientes
                sha = dig.split(":", 1)[1] if isinstance(dig, str) and dig.lower().startswith("sha256:") else ""
                apks.append(_apk(a.get("name"), a.get("browser_download_url"), sha))
        out.append({"tag": str(r.get("tag_name") or r.get("name") or "?"),
                    "pre": bool(r.get("prerelease")), "apks": _sin_repetidos(apks)})
    return out


def _id_proyecto_gitlab(ruta: str) -> int:
    """Devuelve el id numérico del proyecto GitLab consultando la API.

    Los enlaces relativos /uploads/<hash>/<archivo> solo se resuelven correctamente
    bajo https://gitlab.com/-/project/<id>/uploads/..., nunca contra la raíz del dominio.
    Lanza ErrorDescarga con un mensaje claro si no se puede obtener o validar el id."""
    pid = urllib.parse.quote(ruta, safe="")
    datos = _json_api(f"{API_GITLAB}/projects/{pid}")
    if not isinstance(datos, dict):
        raise ErrorDescarga("respuesta inesperada de la API de GitLab al consultar el proyecto")
    pid_num = datos.get("id")
    if isinstance(pid_num, bool) or not isinstance(pid_num, int):
        raise ErrorDescarga(f"la API de GitLab no devolvió un id de proyecto entero para {ruta}")
    return pid_num


def _releases_gitlab(ruta: str):
    pid_num = _id_proyecto_gitlab(ruta)
    prefijo_subida = f"{WEB_GITLAB}/-/project/{pid_num}/"
    pid = urllib.parse.quote(ruta, safe="")
    datos = _json_api(f"{API_GITLAB}/projects/{pid}/releases?per_page={MAX_RELEASES}")
    if not isinstance(datos, list):
        raise RuntimeError("respuesta inesperada de GitLab")
    out = []
    for r in datos:
        if not isinstance(r, dict):
            continue
        apks = []
        links = (r.get("assets") or {}).get("links") if isinstance(r.get("assets"), dict) else None
        for l in links or []:
            if isinstance(l, dict):
                apks.append(_apk(l.get("name"), l.get("direct_asset_url") or l.get("url")))
        # Muchos proyectos suben el APK en la descripcion: [app.apk](/uploads/<hash>/app.apk)
        # GitLab los sirve bajo https://gitlab.com/-/project/<id>/uploads/...
        for m in re.finditer(r"\]\(([^)\s]+\.apk)\)", str(r.get("description") or ""), re.I):
            u = m.group(1)
            if u.startswith("/"):
                u = prefijo_subida + u.lstrip("/")
                if not u.startswith("https://gitlab.com/-/project/"):
                    raise ErrorDescarga(f"URL de subida de GitLab fuera del proyecto: {u[:100]}")
            apks.append(_apk("", u))
        out.append({"tag": str(r.get("tag_name") or r.get("name") or "?"),
                    "pre": bool(r.get("upcoming_release")), "apks": _sin_repetidos(apks)})
    return out


def elegir_release(releases):
    """Primer release estable con APK; si ninguno lo tiene, el primer pre-release con APK."""
    for solo_estables in (True, False):
        for r in releases:
            if r["apks"] and not (solo_estables and r["pre"]):
                return r
    return None


def _rango(a) -> tuple:
    n = a["fname"].lower()
    for i, clave in enumerate(PREFERENCIA_ABI):
        if clave in n:
            return (0, i)
    if any(x in n for x in ("x86", "debug", "armeabi", "arm32")):
        return (2, 0)
    return (1, 0)


def elegir_apk(apks, filtro: str = ""):
    """-> (elegido o None, candidatos). Con filtro solo cuentan los APK cuyo nombre lo contiene."""
    cand = [a for a in apks if filtro.lower() in a["fname"].lower()] if filtro else list(apks)
    return (min(cand, key=_rango) if cand else None), cand


def elegir_apks_microg(apks, variante: str) -> list:
    if variante not in ("standard", "huawei"):
        raise ValueError(f"variante de MicroG desconocida: {variante}")

    es_huawei = variante == "huawei"
    elegidos = []
    for prefijo in ("com.google.android.gms-", "com.android.vending-"):
        candidatos = [
            apk for apk in apks
            if apk["fname"].lower().startswith(prefijo)
            and apk["fname"].lower().endswith(".apk")
            and apk["fname"].lower().endswith("-hw.apk") == es_huawei
        ]
        if not candidatos:
            raise ErrorDescarga(
                f"el release oficial de MicroG no incluye {prefijo.rstrip('-')} para {variante}"
            )
        elegidos.append(candidatos[0])
    return elegidos


def _trozos(resp):
    while True:
        bloque = resp.read(1 << 20)
        if not bloque:
            return
        yield bloque


# ---------------------------------------------------------------------------------- hilo
class DescargaWorker(QThread):
    log_signal = pyqtSignal(str)
    fin_signal = pyqtSignal(bool, str)
    aftv_destination_ready = pyqtSignal(str, object)
    aftv_html_ready = pyqtSignal(str)

    def __init__(self, fuente: str, paquete: str):
        super().__init__()
        self.fuente = fuente
        self.paquete = paquete
        self._aftv_decision = threading.Event()
        self._aftv_approved = False

    def run(self):
        try:
            if self.fuente == "aurora-store":
                ok, msg = self.descargar_aurora_store()
            elif self.fuente in ("microg-standard", "microg-huawei"):
                variante = "huawei" if self.fuente == "microg-huawei" else "standard"
                ok, msg = self.descargar_microg(variante)
            elif self.fuente == "releases":
                ok, msg = self.descargar_releases()
            elif self.fuente == "izzy":
                ok, msg = self.descargar_izzy()
            elif self.fuente == "automatico":
                ok, msg = self.descargar_automatico()
            elif self.fuente == "archivo-local":
                ok, msg = self.procesar_archivo_local(Path(self.paquete))
            elif self.fuente == "aftv":
                destination = resolver_entrada_aftv(self.paquete)
                self.log_signal.emit(f"Destino resuelto: {destination}")
                self.aftv_destination_ready.emit(destination, self)
                while not self._aftv_decision.wait(0.1):
                    if self.isInterruptionRequested():
                        raise DescargaCancelada("Resolución AFTV cancelada.")
                if not self._aftv_approved:
                    raise DescargaCancelada(
                        "Descarga cancelada; no se solicitó el archivo de destino."
                    )
                ok, msg = self.descargar_aftv(destination)
            else:
                raise ValueError(f"fuente de descarga desconocida: {self.fuente}")
        except DescargaCancelada as e:
            ok, msg = False, str(e)
        except Exception as e:
            origen = {
                "releases": "GitHub/GitLab",
                "aurora-store": "Aurora Store",
                "microg-standard": "MicroG", "microg-huawei": "MicroG",
                "izzy": "IzzyOnDroid", "automatico": "modo Automático",
                "archivo-local": "archivo local",
                "aftv": "Código AFTV / URL",
            }.get(self.fuente, "fuente seleccionada")
            msg = f"Fallo en la descarga desde {origen}: {e}"
            ok = False
        self.fin_signal.emit(ok, msg)

    def confirmar_aftv(self, aprobado: bool) -> None:
        self._aftv_approved = aprobado
        self._aftv_decision.set()

    # -- comunes
    def _guardar(self, chunks, ruta: Path) -> Path:
        tmp = ruta.with_name(ruta.name + ".part")
        try:
            with open(tmp, "wb") as f:
                for chunk in chunks:
                    if self.isInterruptionRequested():
                        raise DescargaCancelada("Descarga cancelada.")
                    f.write(chunk)
            if tmp.stat().st_size == 0:
                raise ErrorIntegridad(f"{ruta.name} llegó vacío")
            os.replace(tmp, ruta)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return ruta

    def _verificar(self, ruta: Path) -> None:
        ok, texto = verificar_apk(ruta)
        self.log_signal.emit(f"   🔎 {ruta.name}: {texto}")
        if ok is not True:
            ruta.unlink(missing_ok=True)
            if ok is False:
                raise FirmaInvalida(f"{ruta.name} tiene la firma inválida y fue borrado")
            raise ErrorIntegridad(
                f"No se pudo verificar la firma de {ruta.name}; fue borrado. "
                "Instala apksigner para validar APK descargados."
            )

    def procesar_archivo_local(self, archivo: Path):
        archivo = Path(archivo).expanduser()
        if not archivo.is_file():
            raise ErrorDescarga(f"No se encontró el archivo local: {archivo}")

        extension = archivo.suffix.lower()
        if extension in (".xapk", ".apks", ".apkm"):
            raise ErrorDescarga(
                "Los paquetes .xapk, .apks y .apkm no están soportados por este descargador; "
                "abre un archivo .apk individual."
            )
        if extension != ".apk":
            raise ErrorDescarga("El archivo debe ser un APK individual (.apk).")
        if self.isInterruptionRequested():
            raise DescargaCancelada("Procesamiento del archivo local cancelado.")

        with archivo.open("rb") as apk_file:
            if apk_file.read(4) != b"PK\x03\x04":
                raise ErrorIntegridad("El archivo local no tiene cabecera ZIP de APK.")
        digest = sha256_archivo(archivo)
        self.log_signal.emit(f"SHA-256: {digest}")
        estado, detalle = verificar_apk(archivo)
        self.log_signal.emit(f"Firma: {detalle}")
        if estado is False:
            raise FirmaInvalida("El APK local tiene una firma inválida.")
        if estado is None:
            return True, f"APK inspeccionado: {archivo}\nFirma SIN verificar."
        return True, f"APK inspeccionado: {archivo}\n{detalle}"

    def descargar_aftv(self, url: str):
        destination = url
        try:
            response = _open_aftv_url(
                destination,
                "application/vnd.android.package-archive,application/octet-stream,*/*",
            )
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 404:
                raise ErrorDescarga("El destino no existe (HTTP 404).") from error
            raise ErrorDescarga(f"El destino respondió HTTP {error.code}.") from error
        except urllib.error.URLError as error:
            reason = error.reason
            if isinstance(reason, (TimeoutError, socket.timeout)):
                raise ErrorDescarga("Se agotó el tiempo al consultar el destino.") from error
            raise ErrorDescarga(f"El destino no respondió: {reason}") from error
        except (TimeoutError, socket.timeout) as error:
            raise ErrorDescarga("Se agotó el tiempo al consultar el destino.") from error

        with response:
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
            content_disposition = Message()
            content_disposition["content-disposition"] = response.headers.get(
                "Content-Disposition", ""
            )
            header_name = content_disposition.get_filename()
            disposition_suffix = (
                Path(header_name).suffix.lower()
                if isinstance(header_name, str)
                else ""
            )
            final_url = response.geturl()
            final_path = urllib.parse.unquote(
                urllib.parse.urlsplit(final_url).path
            )
            final_name = Path(final_path).name
            url_suffix = Path(final_name).suffix.lower()
            if disposition_suffix in (".xapk", ".apks", ".apkm") or url_suffix in (
                ".xapk",
                ".apks",
                ".apkm",
            ):
                raise ErrorDescarga(
                    "Los paquetes .xapk, .apks y .apkm no están soportados; solo se admite .apk."
                )
            disposition_is_apk = disposition_suffix == ".apk"
            url_is_apk = url_suffix == ".apk"
            content_type_is_apk = content_type in (
                "application/vnd.android.package-archive",
                "application/octet-stream",
            )
            is_apk_candidate = (
                disposition_is_apk or content_type_is_apk or url_is_apk
            )
            if (
                content_type in ("text/html", "application/xhtml+xml")
                and not is_apk_candidate
            ):
                self.aftv_html_ready.emit(final_url)
                return False, (
                    "El destino devolvió HTML; no se buscarán enlaces APK dentro de la página."
                )
            if not is_apk_candidate:
                raise ErrorDescarga(
                    "El destino no se identificó como APK "
                    "(Content-Type, Content-Disposition ni URL válidos)."
                )

            filename = header_name or final_name
            filename = nombre_seguro(filename or "download.apk", "download.apk")
            suffix = Path(filename).suffix.lower()
            if suffix in (".xapk", ".apks", ".apkm"):
                raise ErrorDescarga(
                    "Los paquetes .xapk, .apks y .apkm no están soportados; solo se admite .apk."
                )
            if suffix != ".apk":
                filename += ".apk"

            folder = CARPETA_DESCARGAS / "AFTV"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / filename
            length = response.headers.get("Content-Length", "")
            if length.isdigit():
                self.log_signal.emit(f"Tamaño: {int(length) / 1048576:.1f} MB")
            self.log_signal.emit(f"Descargando {filename}...")
            self._guardar(_trozos(response), path)

        with path.open("rb") as downloaded:
            if downloaded.read(4) != b"PK\x03\x04":
                path.unlink(missing_ok=True)
                raise ErrorIntegridad(
                    f"{filename} no tiene cabecera ZIP de APK; se eliminó."
                )
        estado, detalle = verificar_apk(path)
        self.log_signal.emit(f"   🔎 {path.name}: {detalle}")
        if estado is not True:
            path.unlink(missing_ok=True)
            if estado is False:
                raise FirmaInvalida(
                    f"{filename} tiene la firma inválida y fue borrado."
                )
            raise FirmaInvalida(
                f"No se pudo comprobar con apksigner la firma de {filename}; fue borrado."
            )
        return True, f"APK descargado en:\n{path}"

    def descargar_aurora_store(self):
        self.paquete = AURORA_STORE_REPO
        return self.descargar_releases()

    def descargar_microg(self, variante: str):
        releases = _releases_github(MICROG_REPO)
        release = elegir_release(releases)
        if release is None:
            raise PaqueteNoDisponible("MicroG no tiene un release estable con APK disponible.")

        apks = elegir_apks_microg(release["apks"], variante)
        carpeta = CARPETA_DESCARGAS / "MicroG" / variante
        carpeta.mkdir(parents=True, exist_ok=True)

        for apk in apks:
            destino = carpeta / apk["fname"]
            self.log_signal.emit(f"⬇ Descargando MicroG: {apk['fname']}...")
            with _abrir(apk["url"], "application/vnd.android.package-archive,*/*") as resp:
                total = resp.headers.get("Content-Length") or ""
                if total.isdigit():
                    self.log_signal.emit(f"   tamaño: {int(total) / 1048576:.1f} MB")
                self._guardar(_trozos(resp), destino)

            if apk["sha256"] and sha256_archivo(destino) != apk["sha256"]:
                destino.unlink(missing_ok=True)
                raise ErrorIntegridad(f"{destino.name}: el SHA-256 no coincide con GitHub; se borró")
            if apk["sha256"]:
                self.log_signal.emit(f"   🔎 SHA-256 coincide con GitHub")
            else:
                self.log_signal.emit(f"   ℹ GitHub no publicó SHA-256 para {destino.name}.")

            with open(destino, "rb") as archivo:
                if archivo.read(4) != b"PK\x03\x04":
                    destino.unlink(missing_ok=True)
                    raise ErrorIntegridad(f"{destino.name}: no es un APK ZIP válido; se borró")
            self._verificar(destino)

        return True, (
            f"MicroG ({variante}) descargado en:\n{carpeta}\n"
            "Instálalo en un Android compatible; Eagle Fox no lo instala en el teléfono."
        )

    # -- GitHub / GitLab Releases (como Obtainium)
    def descargar_releases(self):
        try:
            host, ruta, filtro = parsear_repo(self.paquete)
        except ValueError as e:
            return False, str(e)
        sitio = "GitHub" if host == "github" else "GitLab"
        self.log_signal.emit(f"▶ Consultando los releases de {sitio}: {ruta}")
        releases = (_releases_github if host == "github" else _releases_gitlab)(ruta)
        if not releases:
            return False, ("Ese repositorio no tiene releases publicados "
                           "(puede que solo use etiquetas, o que sea privado).")
        rel = elegir_release(releases)
        if rel is None:
            return False, (f"Ninguno de los últimos {len(releases)} releases trae un archivo .apk. "
                           "Algunos proyectos solo publican el código fuente.")
        self.log_signal.emit(f"📦 Release {rel['tag']}" + (" (pre-release)" if rel["pre"] else ""))
        if rel["pre"]:
            self.log_signal.emit("⚠ No hay un release estable con APK; uso un pre-release.")

        apk, cand = elegir_apk(rel["apks"], filtro)
        nombres = ", ".join(a["fname"] for a in rel["apks"][:8])
        if apk is None:
            return False, f"Ningún APK de ese release contiene «{filtro}». Disponibles: {nombres}"
        self.log_signal.emit(f"📄 APK elegido: {apk['fname']}")
        if len(cand) > 1:
            self.log_signal.emit(f"ℹ Hay {len(cand)} APK en el release ({nombres}). Si necesitas otro, escribe "
                                 "una palabra de su nombre después del enlace (ej. x86_64).")

        destino_app = CARPETA_DESCARGAS / nombre_seguro(ruta.replace("/", "_"), "repo")
        destino_app.mkdir(parents=True, exist_ok=True)
        destino = destino_app / apk["fname"]
        self.log_signal.emit("⬇ Descargando APK...")
        with _abrir(apk["url"], "application/vnd.android.package-archive,*/*") as resp:
            total = resp.headers.get("Content-Length") or ""
            if total.isdigit():
                self.log_signal.emit(f"   tamaño: {int(total) / 1048576:.1f} MB")
            self._guardar(_trozos(resp), destino)

        if apk["sha256"]:
            if sha256_archivo(destino) != apk["sha256"]:
                destino.unlink(missing_ok=True)
                raise RuntimeError(f"{destino.name}: el hash no coincide con el publicado en el release; "
                                   "se borró el archivo")
            self.log_signal.emit("   🔎 sha256 coincide con el publicado en el release")
        else:
            self.log_signal.emit("   ℹ Este release no publica hash; solo se comprueba la firma.")
        self._verificar(destino)
        self.log_signal.emit(f"💡 Para recibir actualizaciones en el celular: Obtainium → Añadir app → "
                             f"pega https://{host}.com/{ruta}")
        return True, f"Descarga completada en:\n{destino_app}\nVersión: {rel['tag']}"

    # -- Repositorios compatibles con índice v1
    def _descargar_apk_indice(self, nombre_repo: str, base_url: str, paquete: str,
                              entrada: dict, exigir_hash: bool = False) -> tuple:
        paquete = _validar_paquete(paquete)
        nombre = entrada.get("apkName")
        if not isinstance(nombre, str) or not nombre.lower().endswith(".apk"):
            raise ErrorDescarga(f"{nombre_repo}: nombre APK inválido en el índice")
        nombre = nombre_seguro(nombre)
        url = entrada.get("_url") or (
            f"{base_url.rstrip('/')}/{urllib.parse.quote(nombre, safe='')}"
        )
        destino_app = CARPETA_DESCARGAS / nombre_seguro(paquete)
        destino_app.mkdir(parents=True, exist_ok=True)
        destino = destino_app / nombre

        self.log_signal.emit(f"📄 APK elegido en {nombre_repo}: {nombre}")
        self.log_signal.emit("⬇ Descargando APK...")
        try:
            with _abrir(url, "application/vnd.android.package-archive,*/*") as resp:
                total = resp.headers.get("Content-Length") or ""
                if total.isdigit():
                    self.log_signal.emit(f"   tamaño: {int(total) / 1048576:.1f} MB")
                self._guardar(_trozos(resp), destino)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code == 404:
                raise PaqueteNoDisponible(f"{nombre_repo} no encontró {nombre}")
            if e.code >= 500:
                raise FuenteNoDisponible(f"{nombre_repo} respondió HTTP {e.code} al descargar el APK")
            raise ErrorDescarga(f"{nombre_repo} respondió HTTP {e.code} al descargar el APK")
        except urllib.error.URLError as e:
            raise FuenteNoDisponible(f"{nombre_repo} no respondió al descargar el APK: {e}")

        with open(destino, "rb") as f:
            if f.read(4) != b"PK\x03\x04":
                destino.unlink(missing_ok=True)
                raise ErrorIntegridad(f"{destino.name}: el archivo no es un APK ZIP válido; se borró")

        hash_esperado = entrada.get("hash")
        tipo_hash = str(entrada.get("hashType") or "").lower()
        if hash_esperado:
            if tipo_hash != "sha256" or not re.fullmatch(r"[0-9a-fA-F]{64}", str(hash_esperado)):
                destino.unlink(missing_ok=True)
                raise ErrorIntegridad(f"{destino.name}: el índice de {nombre_repo} no publica un SHA-256 válido")
            if sha256_archivo(destino).lower() != str(hash_esperado).lower():
                destino.unlink(missing_ok=True)
                raise ErrorIntegridad(f"{destino.name}: el SHA-256 no coincide con el índice; se borró el archivo")
            self.log_signal.emit("   🔎 SHA-256 coincide con el índice")
        elif exigir_hash:
            destino.unlink(missing_ok=True)
            raise ErrorIntegridad(f"{destino.name}: el índice de {nombre_repo} no incluye SHA-256")
        else:
            self.log_signal.emit(f"   ℹ {nombre_repo} no publicó hash para esta versión; se comprobará la firma.")

        self._verificar(destino)
        return True, f"Descarga completada en:\n{destino_app}\nFuente: {nombre_repo}"

    def _leer_indice_repo(self, nombre_repo: str, base_url: str) -> dict:
        url = f"{base_url.rstrip('/')}/index-v1.jar"
        with tempfile.TemporaryDirectory(prefix="eaglefox-indice-") as temporal:
            jar = Path(temporal) / "index-v1.jar"
            self.log_signal.emit(f"▶ Descargando índice de {nombre_repo}...")
            try:
                with _abrir(url, "application/java-archive,*/*") as resp:
                    total = resp.headers.get("Content-Length") or ""
                    if total.isdigit():
                        self.log_signal.emit(f"   tamaño del índice: {int(total) / 1048576:.1f} MB")
                    self._guardar(_trozos(resp), jar)
            except urllib.error.HTTPError as e:
                e.close()
                if e.code == 404:
                    raise PaqueteNoDisponible(f"{nombre_repo} no tiene índice disponible")
                if e.code >= 500:
                    raise FuenteNoDisponible(f"{nombre_repo} respondió HTTP {e.code} al descargar el índice")
                raise ErrorDescarga(f"{nombre_repo} respondió HTTP {e.code} al descargar el índice")
            except urllib.error.URLError as e:
                raise FuenteNoDisponible(f"{nombre_repo} no respondió al descargar el índice: {e}")
            self.log_signal.emit(f"   índice recibido: {jar.stat().st_size / 1048576:.1f} MB")

            try:
                with zipfile.ZipFile(jar) as indice:
                    info = indice.getinfo("index-v1.json")
                    if info.file_size > MAX_INDICE_JSON:
                        raise ErrorDescarga(
                            f"índice JSON de {nombre_repo} supera el límite de {MAX_INDICE_JSON} bytes"
                        )
                    with indice.open(info) as archivo:
                        contenido = archivo.read(MAX_INDICE_JSON + 1)
                    if len(contenido) > MAX_INDICE_JSON:
                        raise ErrorDescarga(
                            f"índice JSON de {nombre_repo} supera el límite de {MAX_INDICE_JSON} bytes"
                        )
                    datos = json.loads(contenido.decode("utf-8"))
                    del contenido
            except ErrorDescarga:
                raise
            except (KeyError, OSError, UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile) as e:
                raise ErrorDescarga(f"no se pudo leer index-v1.json de {nombre_repo}: {e}")
            # No se verifica la firma del .jar; únicamente se valida el APK con su SHA-256 y firma.
            return datos

    def descargar_repo_indice(self, nombre_repo: str, base_url: str):
        paquete = _validar_paquete(self.paquete)
        datos = self._leer_indice_repo(nombre_repo, base_url)
        entrada = _seleccionar_datos_indice(datos, paquete, nombre_repo)
        return self._descargar_apk_indice(
            nombre_repo, base_url, paquete, entrada, exigir_hash=True
        )

    def descargar_izzy(self):
        return self.descargar_repo_indice("IzzyOnDroid", IZZY_BASE_URL)

    def descargar_automatico(self):
        tipo, dato = clasificar_entrada_automatica(self.paquete)
        if tipo == "releases":
            resultado = self.descargar_releases()
            if resultado[0]:
                self.log_signal.emit("✅ Descargado desde GitHub/GitLab Releases.")
            return resultado

        fuentes = [("IzzyOnDroid", self.descargar_izzy)]
        self.paquete = dato

        for nombre, descargar in fuentes:
            self.log_signal.emit(f"▶ Automático: intentando {nombre}...")
            try:
                resultado = descargar()
            except (PaqueteNoDisponible, FuenteNoDisponible) as e:
                self.log_signal.emit(f"ℹ {nombre}: {e}. Paso a la siguiente fuente.")
                continue
            if resultado[0]:
                self.log_signal.emit(f"✅ Descargado desde {nombre}.")
            return resultado
        raise PaqueteNoDisponible("Ninguna fuente automática disponible tiene este paquete.")


# -------------------------------------------------------------------------------- ventana
class EagleFoxAPKDownloader(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Eagle Fox — Descargador de APKs")
        self.resize(700, 480)
        self.worker = None
        self.dl_web = None
        self._close_waiting_worker = False
        self.init_ui()

    def init_ui(self):
        self.setStyleSheet("""
            QWidget {
                background-color: #0d1117;
                color: #e6edf3;
                font-family: 'Segoe UI', sans-serif;
                font-size: 13px;
            }
            QLineEdit, QComboBox {
                background-color: #161b22;
                border: 1px solid #30363d;
                border-radius: 6px;
                padding: 8px 10px;
                color: #ffffff;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1px solid #38bdf8;
            }
            QPushButton {
                background-color: #1f6feb;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 9px 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #388bfd;
            }
            QPushButton:disabled {
                background-color: #21262d;
                color: #8b949e;
            }
            QPushButton#btnSecundario {
                background-color: #21262d;
                border: 1px solid #30363d;
            }
            QPushButton#btnSecundario:hover {
                background-color: #30363d;
            }
            QTextEdit {
                background-color: #010409;
                border: 1px solid #30363d;
                border-radius: 6px;
                font-family: monospace;
                font-size: 12px;
                color: #7ee787;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        titulo = QLabel("🦅 EAGLE FOX — DESCARGADOR LIMPIO DE APKs")
        titulo.setStyleSheet("font-size: 16px; font-weight: bold; color: #38bdf8;")
        layout.addWidget(titulo)

        subtitulo = QLabel("Automático prueba IzzyOnDroid para IDs de paquete, o Releases para "
                           "repositorios de GitHub/GitLab. Aurora Store y MicroG son descargas separadas. "
                           "Cada APK se verifica al terminar.")
        subtitulo.setStyleSheet("color: #8b949e;")
        subtitulo.setWordWrap(True)
        layout.addWidget(subtitulo)

        fila_entrada = QHBoxLayout()
        self.combo_fuente = QComboBox()
        self.combo_fuente.addItem("Automático", "automatico")
        self.combo_fuente.addItem("IzzyOnDroid", "izzy")
        self.combo_fuente.addItem("GitHub / GitLab (estilo Obtainium)", "releases")
        self.combo_fuente.addItem("Aurora Store (oficial)", "aurora-store")
        self.combo_fuente.addItem("MicroG (Android compatible)", "microg-standard")
        self.combo_fuente.addItem("MicroG (Huawei)", "microg-huawei")
        self.combo_fuente.addItem("Web (Chromium aislado)", "web")
        self.combo_fuente.addItem("Código AFTV / URL", "aftv")
        self.combo_fuente.setFixedWidth(270)

        self.input_paquete = QLineEdit()
        self.input_paquete.returnPressed.connect(self.iniciar_descarga)
        # Campos extra que solo se muestran para ciertas fuentes.
        self.input_web_id = QLineEdit()
        self.input_web_id.setPlaceholderText("ID del paquete (ej. org.ejemplo.app)")
        self.input_web_id.setToolTip("ID del paquete Android para la descarga web.")
        self.input_web_id.setVisible(False)

        self.combo_fuente.currentIndexChanged.connect(self._cambiar_fuente)
        self._cambiar_fuente()

        fila_entrada.addWidget(self.combo_fuente)
        fila_entrada.addWidget(self.input_paquete)
        layout.addLayout(fila_entrada)

        fila_extra = QHBoxLayout()
        fila_extra.addWidget(self.input_web_id)
        layout.addLayout(fila_extra)

        fila_botones = QHBoxLayout()
        self.btn_descargar = QPushButton("⬇ Descargar APK")
        self.btn_descargar.clicked.connect(self.iniciar_descarga)

        self.btn_archivo_local = QPushButton("Abrir archivo local")
        self.btn_archivo_local.clicked.connect(self.abrir_archivo_local)

        self.btn_playstore = QPushButton("🔍 Buscar en Play Store")
        self.btn_playstore.setObjectName("btnSecundario")
        self.btn_playstore.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://play.google.com/store/apps"))
        )

        self.btn_carpeta = QPushButton("📂 Abrir carpeta")
        self.btn_carpeta.setObjectName("btnSecundario")
        self.btn_carpeta.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(CARPETA_DESCARGAS)))
        )

        fila_botones.addWidget(self.btn_descargar)
        fila_botones.addWidget(self.btn_archivo_local)
        fila_botones.addWidget(self.btn_playstore)
        fila_botones.addWidget(self.btn_carpeta)
        layout.addLayout(fila_botones)

        self.consola = QTextEdit()
        self.consola.setReadOnly(True)
        self.consola.setPlaceholderText("Aquí aparece el registro de la descarga...")
        layout.addWidget(self.consola)

    def _cambiar_fuente(self):
        fuente = self.combo_fuente.currentData()
        self.input_paquete.setEnabled(
            fuente not in ("aurora-store", "microg-standard", "microg-huawei")
        )
        # Ocultar campos extra; se muestran solo para las fuentes que los necesiten.
        self.input_web_id.setVisible(False)
        if fuente == "automatico":
            self.input_paquete.setPlaceholderText(
                "GitHub/GitLab, usuario/proyecto o ID de paquete")
            self.input_paquete.setToolTip(
                "Usa Releases para GitHub/GitLab y, para un ID, prueba IzzyOnDroid. "
                "No consulta Play Store.")
        elif fuente == "releases":
            self.input_paquete.setPlaceholderText("github.com/usuario/proyecto  [filtro opcional]")
            self.input_paquete.setToolTip(
                "Enlace del repositorio en GitHub o GitLab (también vale 'usuario/proyecto' para GitHub).\n"
                "Si el release trae varios APK, escribe después una palabra de su nombre (ej. x86_64).")
        elif fuente == "izzy":
            self.input_paquete.setPlaceholderText("ID de paquete (ej. org.telegram.messenger)")
            self.input_paquete.setToolTip("Escribe un ID de paquete disponible en IzzyOnDroid.")
        elif fuente == "aurora-store":
            self.input_paquete.setPlaceholderText("Se descargará el APK oficial más reciente")
            self.input_paquete.setToolTip(
                "Descarga el APK estable más reciente desde los releases oficiales de Aurora Store en GitLab."
            )
        elif fuente in ("microg-standard", "microg-huawei"):
            variante = "Huawei" if fuente == "microg-huawei" else "Android compatible"
            self.input_paquete.setPlaceholderText(f"Se descargarán los APK oficiales de MicroG ({variante})")
            self.input_paquete.setToolTip(
                "Descarga por separado MicroG Services y Companion desde el release oficial de GitHub. "
                "La instalación requiere un Android compatible."
            )
        elif fuente == "web":
            self.input_paquete.setPlaceholderText("URL https de la página de descarga")
            self.input_paquete.setToolTip(
                "Pega la URL https de la página donde está el enlace al .apk. "
                "El ID del paquete va en el campo de la derecha."
            )
            self.input_web_id.setVisible(True)
        elif fuente == "aftv":
            self.input_paquete.setPlaceholderText("Código numérico o URL https")
            self.input_paquete.setToolTip(
                "Resuelve un código de Downloader de AFTVnews o inspecciona una URL https. "
                "Confirma el destino antes de descargar."
            )

    def iniciar_descarga(self):
        raw = self.input_paquete.text()
        fuente = self.combo_fuente.currentData()
        if fuente == "aftv":
            entrada = raw.strip()
            if not re.fullmatch(r"[0-9]+", entrada) and not entrada.lower().startswith(
                "https://"
            ):
                QMessageBox.warning(
                    self,
                    "Dato inválido",
                    "Ingresa un código numérico o una URL https.",
                )
                return
            self.consola.clear()
            self.btn_descargar.setEnabled(False)
            self.worker = DescargaWorker("aftv", entrada)
            self.worker.log_signal.connect(self.consola.append)
            self.worker.aftv_destination_ready.connect(self.confirmar_destino_aftv)
            self.worker.aftv_html_ready.connect(self.ofrecer_web_aftv)
            self.worker.fin_signal.connect(self.finalizar_descarga)
            self.worker.start()
            return
        if fuente == "automatico":
            try:
                tipo, valor = clasificar_entrada_automatica(raw)
            except ValueError as e:
                QMessageBox.warning(self, "Dato inválido", str(e))
                return
            paquete = raw.strip() if tipo == "releases" else valor
        elif fuente == "releases":
            try:
                parsear_repo(raw)
            except ValueError as e:
                QMessageBox.warning(self, "Dato inválido", str(e))
                return
            paquete = raw.strip()
        elif fuente == "aurora-store":
            paquete = AURORA_STORE_REPO
        elif fuente in ("microg-standard", "microg-huawei"):
            paquete = ""
        elif fuente == "web":
            url_web = raw.strip()
            partes = urllib.parse.urlsplit(url_web)
            if partes.scheme != "https" or not partes.hostname:
                QMessageBox.warning(self, "Dato inválido", "La URL debe ser https y tener un host.")
                return
            paquete = (self.input_web_id.text() or "").strip()
            if not RE_PAQUETE.fullmatch(paquete):
                QMessageBox.warning(self, "Dato inválido", "Ingresa un ID de paquete válido (ej. org.ejemplo.app).")
                return
            return self._iniciar_web(url_web, paquete)
        else:
            es_url_play = "play.google.com" in raw.lower()
            if fuente == "izzy" and es_url_play:
                QMessageBox.warning(self, "Dato inválido",
                                    "IzzyOnDroid acepta un ID de paquete, no un enlace de Play Store.")
                return
            if fuente == "izzy" and "://" in raw:
                QMessageBox.warning(self, "Dato inválido",
                                    "Ingresa un ID de paquete para buscarlo en IzzyOnDroid.")
                return
            paquete = extraer_package_id(raw)
            if not RE_PAQUETE.fullmatch(paquete):
                QMessageBox.warning(self, "Dato inválido", "Ingresa un ID de paquete válido (ej. org.telegram.messenger).")
                return

        self.consola.clear()
        self.btn_descargar.setEnabled(False)
        self.worker = DescargaWorker(
            fuente,
            paquete,
        )
        self.worker.log_signal.connect(self.consola.append)
        self.worker.fin_signal.connect(self.finalizar_descarga)
        self.worker.start()

    def confirmar_destino_aftv(
        self, url: str, worker: DescargaWorker | None = None
    ) -> None:
        host = urllib.parse.urlsplit(url).hostname or "(host desconocido)"
        respuesta = QMessageBox.question(
            self,
            "Confirmar destino AFTV",
            f"Dominio: {host}\nURL completa:\n{url}\n\n¿Descargar desde este destino?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        worker = worker or self.worker
        if worker is not None:
            worker.confirmar_aftv(respuesta == QMessageBox.StandardButton.Yes)

    def ofrecer_web_aftv(self, url: str) -> None:
        respuesta = QMessageBox.question(
            self,
            "El destino es una página web",
            f"El destino devolvió HTML:\n{url}\n\n"
            "No se buscarán enlaces APK dentro de la página. "
            "¿Quieres abrirla en el modo Web aislado?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if respuesta == QMessageBox.StandardButton.Yes:
            self._iniciar_web(url, "")

    def abrir_archivo_local(self):
        archivo, _ = QFileDialog.getOpenFileName(
            self,
            "Abrir archivo local",
            str(Path.home()),
            "APK (*.apk)",
        )
        if not archivo:
            return

        self.consola.clear()
        self.btn_descargar.setEnabled(False)
        self.btn_archivo_local.setEnabled(False)
        self.worker = DescargaWorker(
            "archivo-local",
            archivo,
        )
        self.worker.log_signal.connect(self.consola.append)
        self.worker.fin_signal.connect(self.finalizar_descarga)
        self.worker.start()

    def finalizar_descarga(self, exito: bool, mensaje: str):
        self.btn_descargar.setEnabled(True)
        self.btn_archivo_local.setEnabled(True)
        self.consola.append("\n" + ("✅ " if exito else "❌ ") + mensaje)

    # ----------------------------------------------------------------- modo web
    def _iniciar_web(self, url_web: str, paquete: str) -> None:
        try:
            import web_apk_downloader as web_apk
        except Exception as e:
            QMessageBox.critical(self, "Modo web no disponible",
                                 f"No se pudo cargar el módulo de descarga web:\n{e}")
            self.btn_descargar.setEnabled(True)
            return
        self.dl_web = web_apk.WebApkDownloader(self)
        self.dl_web.log_signal.connect(self.consola.append)
        self.dl_web.fin_signal.connect(self._fin_web)
        self.dl_web.descargar_desde_web(url_web, paquete)
        self.dl_web.view.resize(1000, 700)
        self.dl_web.view.setWindowTitle("Eagle Fox — descarga web de APK (aislada)")
        self.dl_web.view.show()
        self.consola.clear()
        self.btn_descargar.setText("⏹ Cancelar descarga web")
        self.btn_descargar.setEnabled(True)
        try:
            self.btn_descargar.clicked.disconnect()
        except TypeError:
            pass
        self.btn_descargar.clicked.connect(self._cancelar_web)

    def _fin_web(self, exito: bool, mensaje: str) -> None:
        self.consola.append("\n" + ("✅ " if exito else "❌ ") + mensaje)
        self.btn_descargar.setText("⬇ Descargar APK")
        try:
            self.btn_descargar.clicked.disconnect()
        except TypeError:
            pass
        self.btn_descargar.clicked.connect(self.iniciar_descarga)
        self.dl_web = None

    def _cancelar_web(self) -> None:
        if self.dl_web is not None:
            self.dl_web.cancelar()
        self.btn_descargar.setEnabled(False)

    def closeEvent(self, evento):
        # Evita cerrar la ventana con el hilo vivo (si no, Qt aborta el programa)
        if self.dl_web is not None:
            dl_web = self.dl_web
            self.dl_web = None
            try:
                dl_web.cancelar()
                dl_web.cerrar()
            except RuntimeError:
                pass
        if self.worker is not None and self.worker.isRunning():
            self.worker.requestInterruption()
            if not self._close_waiting_worker:
                self.worker.finished.connect(self._close_after_worker)
                self._close_waiting_worker = True
            if not self.worker.wait(15000):
                evento.ignore()
                return
            try:
                self.worker.finished.disconnect(self._close_after_worker)
            except TypeError:
                pass
            self._close_waiting_worker = False
        super().closeEvent(evento)

    def _close_after_worker(self):
        self._close_waiting_worker = False
        self.close()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    ventana = EagleFoxAPKDownloader()
    ventana.show()
    sys.exit(app.exec())
