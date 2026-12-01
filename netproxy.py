"""Conexion: directa, Tor o proxy personalizado (por ejemplo el proxy local de Psiphon).

- Tor: arranca el binario `tor` (Tor Expert Bundle o el del sistema) con un SocksPort local
  y manda el trafico del navegador por ahi (SOCKS5, con DNS remoto).
- DNS Cloudflare (DoH): proxy SOCKS5 local (doh_proxy.py) que resuelve los dominios por
  DNS sobre HTTPS de Cloudflare. Modo "doh".
- VPN gratis (Cloudflare WARP): usa warp-cli en modo proxy (SOCKS5 en 127.0.0.1:40000). Modo "warp".
- Proxy personalizado: cualquier proxy SOCKS5 o HTTP local. Para Psiphon, abre su aplicacion
  y pon aqui el host/puerto de su proxy local (se ven en la propia app de Psiphon).
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from util import app_dir, data_dir


def port_open(host: str, port: int, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class TorProcess:
    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.progress = 0  # 0-100 (Bootstrapped N%)
        self.error = ""
        self._thread: threading.Thread | None = None

    @staticmethod
    def find_binary(configured: str = "") -> Path | None:
        names = ["tor.exe", "tor"] if os.name == "nt" else ["tor"]
        cands = []
        if configured:
            cands.append(Path(configured))
        for n in names:
            cands += [app_dir() / "tor" / n, app_dir() / "tor" / "tor" / n, data_dir() / "tor" / n]
        for c in cands:
            if c.is_file():
                return c
        which = shutil.which("tor")
        return Path(which) if which else None

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    @property
    def ready(self) -> bool:
        return self.running and self.progress >= 100

    def start(self, socks_port: int, configured_path: str = "") -> bool:
        if self.running:
            return True
        # Si ya hay un Tor escuchando (Tor Browser usa 9150, el servicio del sistema 9050), se usa ese.
        if port_open("127.0.0.1", socks_port):
            self.progress = 100
            return True
        binary = self.find_binary(configured_path)
        if not binary:
            self.error = (
                "Tor no esta disponible en esta instalacion de EAGLE FOX. Reinstala el navegador o elige "
                "otra opcion en Configuracion > Privacidad y conexion."
            )
            return False
        tor_data = data_dir() / "tor-data"
        tor_data.mkdir(exist_ok=True)
        cmd = [
            str(binary),
            "--SocksPort", f"127.0.0.1:{socks_port}",
            "--DataDirectory", str(tor_data),
            "--Log", "notice stdout",
        ]
        # Tor Expert Bundle: tor/ (ejecutable y librerias) + data/ (geoip, geoip6)
        for flag, name in (("--GeoIPFile", "geoip"), ("--GeoIPv6File", "geoip6")):
            for folder in (binary.parent.parent / "data", binary.parent / "data"):
                if (folder / name).is_file():
                    cmd += [flag, str(folder / name)]
                    break
        env = os.environ.copy()
        if os.name != "nt" and any(binary.parent.glob("*.so*")):
            old = env.get("LD_LIBRARY_PATH")
            env["LD_LIBRARY_PATH"] = str(binary.parent) + (":" + old if old else "")
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                creationflags=flags, cwd=str(binary.parent), env=env,
            )
        except OSError as exc:
            self.error = f"No pude iniciar Tor: {exc}"
            return False
        self.progress = 0
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()
        return True

    def _read(self) -> None:
        rx = re.compile(r"Bootstrapped (\d+)%")
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            m = rx.search(line)
            if m:
                self.progress = int(m.group(1))

    def stop(self) -> None:
        if self.running and self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


WARP_PORT = 40000
WARP_INSTALL_HELP = (
    "No encontre Cloudflare WARP en este equipo. Instalalo desde https://one.one.one.one "
    "(Windows, macOS y Linux) y vuelve a aplicar."
)


class WarpClient:
    """VPN gratis de Cloudflare WARP en modo proxy (SOCKS5 local en 127.0.0.1:40000).

    Necesita el programa oficial de Cloudflare (trae warp-cli y el servicio warp-svc).
    """

    def __init__(self) -> None:
        self.error = ""
        self.active = False

    @staticmethod
    def binary() -> str | None:
        exe = shutil.which("warp-cli")
        if exe:
            return exe
        if os.name == "nt":  # en Windows el instalador no lo agrega al PATH
            for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
                if base:
                    p = Path(base) / "Cloudflare" / "Cloudflare WARP" / "warp-cli.exe"
                    if p.is_file():
                        return str(p)
        return None

    def _run(self, *args: str, timeout: float = 15) -> subprocess.CompletedProcess | None:
        exe = self.binary()
        if not exe:
            return None
        try:
            return subprocess.run(
                [exe, "--accept-tos", *args], capture_output=True, text=True, timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired):
            return None

    def start(self) -> bool:
        self.error = ""
        if not self.binary():
            self.error = WARP_INSTALL_HELP
            return False
        # Registro (la primera vez; si ya esta registrado devuelve error y se ignora).
        r = self._run("registration", "new")
        if r is not None and r.returncode != 0 and "nknown" in (r.stderr or ""):
            self._run("register")  # versiones antiguas
        # Modo proxy y puerto (segun la version el comando cambia).
        r = self._run("mode", "proxy")
        if r is not None and r.returncode != 0:
            self._run("set-mode", "proxy")
        self._run("proxy", "port", str(WARP_PORT))
        r = self._run("connect")
        if r is None:
            self.error = "warp-cli no respondio. Revisa que el servicio warp-svc este activo (sudo systemctl start warp-svc)."
            return False
        for _ in range(30):  # hasta ~9 s a que abra el puerto SOCKS5
            if port_open("127.0.0.1", WARP_PORT):
                self.active = True
                return True
            time.sleep(0.3)
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        self.error = "WARP no abrio el proxy local. " + (out[:200] if out else "Prueba: warp-cli status")
        return False

    def stop(self) -> None:
        if self.active:
            self._run("disconnect", timeout=8)
        self.active = False


_warp: WarpClient | None = None


def warp_client() -> WarpClient:
    global _warp
    if _warp is None:
        _warp = WarpClient()
    return _warp


_doh = None


def doh_proxy(provider: str = "cloudflare"):
    """Instancia unica del proxy DoH; se recrea si cambia el servidor DNS."""
    global _doh
    if _doh is not None and _doh.provider != provider:
        _doh.stop()
        _doh = None
    if _doh is None:
        from doh_proxy import DohProxy
        _doh = DohProxy(provider=provider)
    return _doh


def apply_application_proxy(mode: str, kind: str, host: str, port: int, doh_server: str = "cloudflare") -> str:
    """Configura el proxy de la aplicacion (lo usa QtWebEngine).

    mode: "direct", "doh" o cualquier otro (Tor / proxy personalizado, usan kind/host/port).
    Devuelve "" si todo bien, o un mensaje de error.
    """
    from PyQt6.QtNetwork import QNetworkProxy

    if mode != "doh" and _doh is not None:
        _doh.stop()
    if mode != "warp" and _warp is not None:
        _warp.stop()
    if mode == "direct":
        QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        return ""
    if mode == "doh":
        d = doh_proxy(doh_server)
        if not d.start():
            QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
            return d.error or "No pude iniciar el proxy DoH."
        QNetworkProxy.setApplicationProxy(
            QNetworkProxy(QNetworkProxy.ProxyType.Socks5Proxy, "127.0.0.1", d.port)
        )
        return ""
    if mode == "warp":
        w = warp_client()
        if not w.start():
            QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
            return w.error
        QNetworkProxy.setApplicationProxy(
            QNetworkProxy(QNetworkProxy.ProxyType.Socks5Proxy, "127.0.0.1", WARP_PORT)
        )
        return ""
    ptype = QNetworkProxy.ProxyType.Socks5Proxy if kind == "socks5" else QNetworkProxy.ProxyType.HttpProxy
    QNetworkProxy.setApplicationProxy(QNetworkProxy(ptype, host, int(port)))
    return ""
