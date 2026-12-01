"""Integracion con Eagle Claw Antivirus (sin Qt).

PROTOCOLO ASUMIDO con el servicio local (127.0.0.1:47831)
----------------------------------------------------------
Tu manifest.json solo dice que la extension habla con http://127.0.0.1:47831/*,
pero no el formato de los mensajes. Este modulo asume lo siguiente; si tu servicio
real usa otras rutas o campos, solo hay que cambiarlos aqui (clase ServiceClient):

  GET  /v1/status                      -> {"ok": true}
  POST /v1/check-url   {"url": "..."}  -> {"blocked": bool, "reason": "..."}
  POST /v1/download    {"url","filename"} -> {"blocked": bool, "reason": "..."}
  POST /v1/extension   {"id","name","version","permissions":[...]} -> {"blocked": bool}

Si el servicio no responde, EAGLE FOX sigue funcionando con la lista local
(dominios_bloqueados.txt) y no se bloquea nada por error de conexion.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from util import Blocklist, app_dir, data_dir


@dataclass
class Verdict:
    blocked: bool = False
    reason: str = ""
    source: str = ""  # "lista local" | "Eagle Claw" | ""


class ServiceClient:
    def __init__(self, base_url: str = "http://127.0.0.1:47831", timeout: float = 0.4) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._down_until = 0.0
        self.up: bool | None = None  # None = aun sin intentar; True/False = ultimo resultado
        self._cache: dict[str, tuple[float, Verdict]] = {}

    # -- bajo nivel
    def _post(self, path: str, payload: dict) -> dict | None:
        if time.time() < self._down_until:
            return None
        req = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8") or "{}")
            self.up = True
            return data
        except (urllib.error.URLError, OSError, ValueError):
            self.up = False
            self._down_until = time.time() + 30  # no insistir durante 30 s
            return None

    def online(self) -> bool:
        self._down_until = 0.0
        try:
            with urllib.request.urlopen(self.base_url + "/v1/status", timeout=self.timeout) as r:
                self.up = r.status == 200
                return self.up
        except (urllib.error.URLError, OSError):
            self.up = False
            return False

    # -- operaciones
    def check_url(self, url: str) -> Verdict:
        host = urlparse(url).netloc
        hit = self._cache.get(host)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        data = self._post("/v1/check-url", {"url": url})
        verdict = Verdict()
        if data and data.get("blocked"):
            verdict = Verdict(True, str(data.get("reason", "Sitio peligroso")), "Eagle Claw")
        if data is not None:
            self._cache[host] = (time.time(), verdict)
        return verdict

    def check_download(self, url: str, filename: str) -> Verdict:
        data = self._post("/v1/download", {"url": url, "filename": filename})
        if data and data.get("blocked"):
            return Verdict(True, str(data.get("reason", "Descarga riesgosa")), "Eagle Claw")
        return Verdict()

    def report_extension(self, info: dict) -> Verdict:
        data = self._post("/v1/extension", info)
        if data and data.get("blocked"):
            return Verdict(True, str(data.get("reason", "Extension riesgosa")), "Eagle Claw")
        return Verdict()


class EagleClaw:
    """Fachada que usa el navegador: lista local + servicio Eagle Claw."""

    def __init__(self, get_setting) -> None:
        self.get = get_setting  # funcion (clave, defecto) -> valor
        self.blocklist = Blocklist()
        self.client = ServiceClient(self.get("eagleclaw_url", "http://127.0.0.1:47831"))
        self._allowed: set[str] = set()
        self.navigations_blocked = 0
        self.requests_blocked = 0
        self.reload_lists()

    def enabled(self) -> bool:
        return bool(self.get("eagleclaw_enabled", True))

    def reload_lists(self) -> int:
        self.blocklist = Blocklist()
        candidates = [
            app_dir() / "dominios_bloqueados.txt",
            app_dir() / "blocklist_hosts.txt",
            data_dir() / "dominios_bloqueados.txt",
            Path("/usr/share/doc/eagle-fox/examples/dominios_bloqueados.txt"),
        ]
        for c in candidates:
            if c.exists():
                self.blocklist.load_file(c)
        self.client.base_url = str(self.get("eagleclaw_url", "http://127.0.0.1:47831")).rstrip("/")
        return len(self.blocklist)

    def service_state(self) -> str:
        """"local" = servicio desactivado por el usuario, "down" = no responde, "ok" = conectado o sin probar."""
        if not self.get("eagleclaw_service", True):
            return "local"
        return "down" if self.client.up is False else "ok"

    def allow_once(self, host: str) -> None:
        self._allowed.add(host.lower())

    def check_navigation(self, url: str) -> Verdict:
        if not self.enabled():
            return Verdict()
        host = (urlparse(url).hostname or "").lower()
        if host in self._allowed:
            return Verdict()
        entry = self.blocklist.match(host)
        if entry:
            self.navigations_blocked += 1
            return Verdict(True, f"El dominio {entry} esta en tu lista de bloqueo", "lista local")
        if self.get("eagleclaw_service", True):
            v = self.client.check_url(url)
            if v.blocked:
                self.navigations_blocked += 1
            return v
        return Verdict()

    def check_download(self, url: str, filename: str) -> Verdict:
        if not (self.enabled() and self.get("eagleclaw_service", True)):
            return Verdict()
        return self.client.check_download(url, filename)

    def report_extension(self, info: dict) -> Verdict:
        if not (self.enabled() and self.get("eagleclaw_service", True)):
            return Verdict()
        return self.client.report_extension(info)
