"""Utilidades puras de EAGLE FOX (sin Qt, para poder probarlas facilmente)."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

APP_NAME = "EAGLE FOX"
APP_SLUG = "eagle-fox"
APP_VERSION = "0.2.0"

SEARCH_ENGINES = {
    "DuckDuckGo": "https://duckduckgo.com/?q={}",
    "Brave Search": "https://search.brave.com/search?q={}",
    "Google": "https://www.google.com/search?q={}",
    "Bing": "https://www.bing.com/search?q={}",
    "Startpage": "https://www.startpage.com/do/search?q={}",
}

_LOCAL_RE = re.compile(r"^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?([/?#].*)?$", re.I)
_SCHEME_RE = re.compile(
    r"^(https?|file|ftp|about|view-source|data|blob|chrome|eaglefox|eaglefox-allow):", re.I
)
_HOSTLIKE_RE = re.compile(r"^[^\s/?#]+\.[a-zA-Z]{2,}(:\d+)?([/?#]\S*)?$")


def app_dir() -> Path:
    """Carpeta donde viven los archivos del programa (funciona tambien con PyInstaller)."""
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else Path(__file__).resolve().parent


def data_dir() -> Path:
    """Carpeta de datos del usuario (perfil, historial, ajustes, addons)."""
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        d = root / "EagleFox"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        d = root / APP_SLUG
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_input(text: str, engine_template: str, https_first: bool = True) -> str:
    """Convierte lo que se escribe en la barra en una URL (o una busqueda)."""
    t = (text or "").strip()
    if not t:
        return ""
    if _LOCAL_RE.match(t):
        return "http://" + t
    if _SCHEME_RE.match(t):
        return t
    if " " not in t and _HOSTLIKE_RE.match(t):
        return ("https://" if https_first else "http://") + t
    from urllib.parse import quote_plus

    return engine_template.replace("{}", quote_plus(t))


# ---------------------------------------------------------------- lista de bloqueo
class Blocklist:
    """Lista de dominios bloqueados. Acepta un dominio por linea, '#' comentarios
    y formato hosts ('0.0.0.0 dominio')."""

    def __init__(self) -> None:
        self.domains: set[str] = set()

    def load_file(self, path: Path | str) -> int:
        n = 0
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    entry = self.parse_line(line)
                    if entry and entry not in self.domains:
                        self.domains.add(entry)
                        n += 1
        except OSError:
            pass
        return n

    @staticmethod
    def parse_line(line: str) -> str:
        line = line.split("#", 1)[0].strip().lower()
        if not line:
            return ""
        parts = line.split()
        entry = parts[-1] if len(parts) > 1 else parts[0]
        if entry in ("localhost", "0.0.0.0", "127.0.0.1", "::1"):
            return ""
        return entry.lstrip(".").removeprefix("*.")

    def match(self, host: str) -> str:
        """Devuelve la entrada que coincide (host o dominio padre) o ''."""
        host = (host or "").lower().rstrip(".")
        while host:
            if host in self.domains:
                return host
            if "." not in host:
                break
            host = host.split(".", 1)[1]
        return ""

    def __len__(self) -> int:
        return len(self.domains)


def is_popup_strict_host(host: str, domains: set[str]) -> bool:
    host = (host or "").lower().rstrip(".")
    while host:
        if host in domains:
            return True
        if "." not in host:
            break
        host = host.split(".", 1)[1]
    return False


# ---------------------------------------------------------------- userscripts
_META_RE = re.compile(r"//\s*==UserScript==(.*?)//\s*==/UserScript==", re.S)
_KV_RE = re.compile(r"//\s*@([\w\-]+)\s+(.*)")


def parse_userscript_meta(source: str) -> dict:
    meta: dict = {"name": "", "match": [], "exclude": [], "run-at": "document-end"}
    m = _META_RE.search(source)
    if not m:
        return meta
    for line in m.group(1).splitlines():
        kv = _KV_RE.match(line.strip())
        if not kv:
            continue
        key, val = kv.group(1).lower(), kv.group(2).strip()
        if key in ("match", "include"):
            meta["match"].append(val)
        elif key == "exclude":
            meta["exclude"].append(val)
        elif key in ("name", "run-at"):
            meta[key] = val
    return meta


def glob_to_regex(pattern: str) -> str:
    """Convierte un patron @match / @include (estilo Greasemonkey) en una expresion regular."""
    if pattern == "*" or pattern == "<all_urls>":
        return r".*"
    p = pattern
    scheme_part = ""
    if p.startswith("*://"):
        scheme_part, p = r"https?://", p[4:]
    out = [scheme_part]
    i = 0
    if p.startswith("*."):
        out.append(r"([^/]*\.)?")
        i = 2
    while i < len(p):
        ch = p[i]
        out.append(r".*" if ch == "*" else re.escape(ch))
        i += 1
    return "^" + "".join(out) + "$"


def json_load(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def json_save(path: Path, data) -> None:
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
