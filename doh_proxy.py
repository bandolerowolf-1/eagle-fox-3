"""Proxy SOCKS5 local que resuelve los dominios por DNS sobre HTTPS (Cloudflare).

Chromium/QtWebEngine le manda el NOMBRE del dominio (sin resolver). Aqui se resuelve
consultando a Cloudflare por HTTPS (a la IP 1.1.1.1, asi no depende del DNS del sistema)
y despues se conecta al destino y se reenvia el trafico.

Uso:
    p = DohProxy()
    p.start()          # escucha en 127.0.0.1:<p.port>
    ...
    p.stop()
"""
from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import http.client
import json
import logging
import socket
import ssl
import struct
import threading
import time
import urllib.parse

# nombre -> (hostname del certificado, IPs para contactarlo sin depender del DNS del sistema)
PROVIDERS = {
    "cloudflare": ("cloudflare-dns.com", ("1.1.1.1", "1.0.0.1")),
    "cloudflare-malware": ("security.cloudflare-dns.com", ("1.1.1.2", "1.0.0.2")),
    "adguard": ("dns.adguard-dns.com", ("94.140.14.14", "94.140.15.15")),
}
_CACHE_MIN_TTL = 30
_CACHE_MAX_TTL = 600

log = logging.getLogger("doh_proxy")


def _setup_log() -> None:
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        from util import data_dir
        h: logging.Handler = logging.FileHandler(data_dir() / "doh-proxy.log", encoding="utf-8")
    except Exception:  # noqa: BLE001
        h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(h)


# ---- formato DNS (RFC 1035) para DoH RFC 8484, soportado por todos los proveedores ----
def _build_query(name: str, qtype: int) -> bytes:
    msg = struct.pack("!HHHHHH", 0, 0x0100, 1, 0, 0, 0)
    for label in name.rstrip(".").split("."):
        raw = label.encode("ascii")
        if not 0 < len(raw) < 64:
            raise OSError(f"nombre invalido: {name}")
        msg += bytes([len(raw)]) + raw
    return msg + b"\0" + struct.pack("!HH", qtype, 1)


def _skip_name(buf: bytes, pos: int) -> int:
    while True:
        n = buf[pos]
        if n == 0:
            return pos + 1
        if n & 0xC0 == 0xC0:
            return pos + 2
        pos += n + 1


def _parse_response(buf: bytes, qtype: int) -> tuple[int, list[str], int]:
    """-> (rcode, ips, ttl_minimo)"""
    _id, flags, qd, an, _ns, _ar = struct.unpack("!HHHHHH", buf[:12])
    rcode = flags & 0xF
    pos = 12
    for _ in range(qd):
        pos = _skip_name(buf, pos) + 4
    ips: list[str] = []
    ttl = 60
    for _ in range(an):
        pos = _skip_name(buf, pos)
        rtype, _cls, rttl, rdlen = struct.unpack("!HHIH", buf[pos:pos + 10])
        pos += 10
        rd = buf[pos:pos + rdlen]
        pos += rdlen
        if rtype == qtype == 1 and rdlen == 4:
            ips.append(socket.inet_ntoa(rd))
            ttl = min(ttl, rttl) if len(ips) > 1 else rttl
        elif rtype == qtype == 28 and rdlen == 16:
            ips.append(socket.inet_ntop(socket.AF_INET6, rd))
            ttl = min(ttl, rttl) if len(ips) > 1 else rttl
    return rcode, ips, ttl


class _TlsConn(http.client.HTTPSConnection):
    """Conecta por IP pero valida el certificado contra el nombre del proveedor."""

    def __init__(self, ip: str, hostname: str, timeout: float = 5) -> None:
        super().__init__(ip, timeout=timeout, context=ssl.create_default_context())
        self._hostname = hostname

    def connect(self) -> None:
        sock = socket.create_connection((self.host, self.port), self.timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = self._context.wrap_socket(sock, server_hostname=self._hostname)


class _Resolver:
    """Consulta DoH con conexiones HTTPS reutilizadas por hilo."""

    def __init__(self, provider: str = "cloudflare") -> None:
        self.provider = provider if provider in PROVIDERS else "cloudflare"
        self._hostname, self._ips = PROVIDERS[self.provider]
        self._cache: dict[str, tuple[float, list[str]]] = {}
        self._local = threading.local()

    def _conn(self, ip: str) -> _TlsConn:
        conns = getattr(self._local, "conns", None)
        if conns is None:
            conns = self._local.conns = {}
        c = conns.get(ip)
        if c is None:
            c = conns[ip] = _TlsConn(ip, self._hostname)
        return c

    def _drop(self, ip: str) -> None:
        c = getattr(self._local, "conns", {}).pop(ip, None)
        if c is not None:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass

    def _query(self, name: str, qtype: int) -> tuple[int, list[str], int]:
        q = base64.urlsafe_b64encode(_build_query(name, qtype)).rstrip(b"=").decode()
        path = f"/dns-query?dns={q}"
        headers = {"Host": self._hostname, "Accept": "application/dns-message"}
        last: Exception | None = None
        for ip in self._ips:
            for _attempt in (0, 1):  # 2o intento: la conexion reutilizada pudo haberse cerrado
                try:
                    c = self._conn(ip)
                    c.request("GET", path, headers=headers)
                    r = c.getresponse()
                    body = r.read()
                    if r.status != 200:
                        raise OSError(f"HTTP {r.status}")
                    return _parse_response(body, qtype)
                except Exception as exc:  # noqa: BLE001
                    last = exc
                    self._drop(ip)
        raise OSError(f"DoH fallo ({name} via {self.provider}): {last!r}")

    @staticmethod
    def _is_blocked(ips: list[str]) -> bool:
        return bool(ips) and all(i in ("0.0.0.0", "::") for i in ips)

    def resolve(self, name: str) -> list[str]:
        """Bloqueante. IPv4 primero; IPv6 solo si no hay IPv4. Lanza OSError si no hay respuesta o esta bloqueado."""
        key = name.lower()
        hit = self._cache.get(key)
        if hit and hit[0] > time.time():
            if not hit[1]:
                raise OSError(f"bloqueado/inexistente: {name}")
            return hit[1]
        t0 = time.time()
        rcode, ips, ttl = self._query(key, 1)
        if not ips and rcode == 0:
            rcode, ips, ttl = self._query(key, 28)
        ttl = max(_CACHE_MIN_TTL, min(_CACHE_MAX_TTL, ttl))
        if rcode != 0 or not ips or self._is_blocked(ips):
            self._cache[key] = (time.time() + ttl, [])
            log.info("BLOQUEADO/sin respuesta %s (rcode %s, %s)", name, rcode, self.provider)
            raise OSError(f"bloqueado/inexistente: {name}")
        self._cache[key] = (time.time() + ttl, ips)
        log.info("resuelto %s -> %s (%.0f ms)", name, ips[0], (time.time() - t0) * 1000)
        return ips


class DohProxy:
    def __init__(self, port: int = 0, provider: str = "cloudflare") -> None:
        self.provider = provider
        self._want_port = port
        self.port = 0
        self.error = ""
        self._resolver = _Resolver(provider)
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=24, thread_name_prefix="doh")
        self._inflight: dict[str, asyncio.Future] = {}
        _setup_log()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server: asyncio.base_events.Server | None = None
        self._ready = threading.Event()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and self.port > 0

    def start(self) -> bool:
        if self.running:
            return True
        self.error = ""
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(5)
        return self.running

    def stop(self) -> None:
        loop = self._loop
        if loop and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None
        self._loop = None
        self.port = 0

    # ---- internals ----
    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            self._server = loop.run_until_complete(
                asyncio.start_server(self._handle, "127.0.0.1", self._want_port)
            )
            self.port = self._server.sockets[0].getsockname()[1]
        except OSError as exc:
            self.error = f"No pude abrir el proxy DoH: {exc}"
            self._ready.set()
            loop.close()
            return
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            self._server.close()
            for t in asyncio.all_tasks(loop):
                t.cancel()
            loop.run_until_complete(asyncio.sleep(0))
            loop.close()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        remote_w: asyncio.StreamWriter | None = None
        try:
            # Saludo: VER, NMETHODS, METHODS -> sin autenticacion
            head = await reader.readexactly(2)
            if head[0] != 5:
                return
            await reader.readexactly(head[1])
            writer.write(b"\x05\x00")
            await writer.drain()

            # Peticion: VER CMD RSV ATYP ...
            ver, cmd, _, atyp = await reader.readexactly(4)
            if cmd != 1:  # solo CONNECT
                writer.write(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")
                await writer.drain()
                return
            if atyp == 1:
                host = socket.inet_ntoa(await reader.readexactly(4))
            elif atyp == 4:
                host = socket.inet_ntop(socket.AF_INET6, await reader.readexactly(16))
            elif atyp == 3:
                n = (await reader.readexactly(1))[0]
                host = (await reader.readexactly(n)).decode("ascii", "ignore")  # Chromium ya manda punycode
            else:
                return
            (port,) = struct.unpack("!H", await reader.readexactly(2))

            # Resolver por DoH (solo si es un nombre)
            if atyp == 3:
                try:
                    ips = await self._resolve(host)
                except OSError as exc:
                    log.info("FALLO resolver %s: %s", host, exc)
                    writer.write(b"\x05\x04\x00\x01\x00\x00\x00\x00\x00\x00")  # host unreachable
                    await writer.drain()
                    return
            else:
                ips = [host]

            remote_r = None
            for ip in ips:
                try:
                    remote_r, remote_w = await asyncio.wait_for(
                        asyncio.open_connection(ip, port), timeout=10
                    )
                    break
                except (OSError, asyncio.TimeoutError):
                    continue
            if remote_r is None or remote_w is None:
                log.info("FALLO conectar %s:%s (%s)", host, port, ips[:3])
                writer.write(b"\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00")  # connection refused
                await writer.drain()
                return

            writer.write(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
            await asyncio.gather(self._pipe(reader, remote_w), self._pipe(remote_r, writer))
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        finally:
            for w in (writer, remote_w):
                if w is not None:
                    try:
                        w.close()
                    except Exception:  # noqa: BLE001
                        pass

    async def _resolve(self, host: str) -> list[str]:
        """Resuelve sin duplicar consultas simultaneas del mismo dominio."""
        key = host.lower()
        fut = self._inflight.get(key)
        if fut is None:
            loop = asyncio.get_running_loop()
            fut = asyncio.ensure_future(loop.run_in_executor(self._pool, self._resolver.resolve, host))
            self._inflight[key] = fut
            fut.add_done_callback(lambda _f, k=key: self._inflight.pop(k, None))
        return await asyncio.shield(fut)

    @staticmethod
    async def _pipe(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
        try:
            while True:
                data = await src.read(65536)
                if not data:
                    break
                dst.write(data)
                await dst.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            try:
                dst.close()
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    # Diagnostico: python doh_proxy.py [cloudflare|cloudflare-malware|adguard]
    import sys
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    prov = sys.argv[1] if len(sys.argv) > 1 else "cloudflare"
    r = _Resolver(prov)
    print("Proveedor:", r.provider)
    for d in ("www.youtube.com", "i.ytimg.com", "one.one.one.one", "doubleclick.net"):
        t0 = time.time()
        try:
            print(f"{d}: {r.resolve(d)[:2]}  ({(time.time() - t0) * 1000:.0f} ms)")
        except OSError as exc:
            print(f"{d}: {exc}")
