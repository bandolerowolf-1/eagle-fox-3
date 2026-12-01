"""Chat privado sobre Tor para Eagle Fox (etapa 2).

* Eagle Fox arranca su PROPIO proceso de Tor con una configuracion temporal.
* La identidad es la direccion .onion del servicio oculto. Modo «ephemeral»: carpeta
  temporal que se borra al detener. Modo «fixed»: se guarda en ~/.local/share/eaglefox-chat.
* Los dos contactos comparten una contrasena. Se autentican con un desafio HMAC mutuo
  (la contrasena nunca viaja). El cifrado del trayecto lo da Tor (servicio oculto v3).
* La pagina del chat habla con este modulo por HTTP local (127.0.0.1:38998).
"""
import atexit
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

API_PORT = 38998
FIXED_DIR = os.path.expanduser("~/.local/share/eaglefox-chat")
ONION_RE = re.compile(r"^[a-z2-7]{56}\.onion$")
HEX_RE = re.compile(r"^[0-9a-f]{32}$")


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _recv_exact(s, n):
    buf = b""
    while len(buf) < n:
        c = s.recv(n - len(buf))
        if not c:
            raise OSError("conexion cerrada")
        buf += c
    return buf


def socks_connect(host, port, socks_port, timeout=90):
    """Conexion SOCKS5 a traves de Tor (el nombre se resuelve dentro de Tor)."""
    s = socket.create_connection(("127.0.0.1", socks_port), timeout=timeout)
    try:
        s.sendall(b"\x05\x01\x00")
        if _recv_exact(s, 2) != b"\x05\x00":
            raise OSError("SOCKS5 rechazado")
        h = host.encode("ascii")
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(h)]) + h + struct.pack(">H", port))
        head = _recv_exact(s, 4)
        if head[1] != 0:
            raise OSError("Tor no alcanzo la direccion (codigo %d)" % head[1])
        if head[3] == 1:
            _recv_exact(s, 6)
        elif head[3] == 3:
            _recv_exact(s, _recv_exact(s, 1)[0] + 2)
        elif head[3] == 4:
            _recv_exact(s, 18)
        return s
    except Exception:
        s.close()
        raise


def _torrc(base, socks, lport):
    return "\n".join([
        'DataDirectory "%s/data"' % base,
        "SocksPort 127.0.0.1:%d" % socks,
        'HiddenServiceDir "%s/hs"' % base,
        "HiddenServicePort 80 127.0.0.1:%d" % lport,
        "ClientOnly 1",
        "AvoidDiskWrites 1",
        "Log notice stdout",
        ""])


def _mac(key, role, n1, n2):
    return hmac.new(key, role + n1.encode() + n2.encode(), "sha256").hexdigest()


def _send(c, obj):
    c.sendall((json.dumps(obj) + "\n").encode())


def _read(f):
    line = f.readline(70000)
    if not line:
        raise ValueError("cerrado")
    obj = json.loads(line)
    if not isinstance(obj, dict):
        raise ValueError("protocolo")
    return obj


class ChatNet:
    def __init__(self):
        self.lock = threading.RLock()
        self.sendlock = threading.Lock()
        self.no_tor = False              # solo para pruebas
        self.connect_override = None     # solo para pruebas
        self.gen = 0
        self._clear()

    def _clear(self):
        self.state, self.pct, self.mode, self.onion, self.err = "off", 0, "", "", ""
        self.log, self.msgs, self.seq = [], [], 0
        self.proc = self.base = self.lsock = self.conn = self.key = None
        self.lport = self.socks = 0
        self.connecting = False

    # ---- utilidades
    def _say(self, who, text):
        with self.lock:
            self.seq += 1
            self.msgs.append({"i": self.seq, "w": who, "t": text})
            del self.msgs[:-500]

    def _fail(self, msg):
        with self.lock:
            if self.state != "off":
                self.state, self.err = "error", msg
        self._say("sys", msg)

    # ---- ciclo de vida
    def start(self, mode, secret):
        with self.lock:
            if self.state != "off":
                return "Ya está activo."
            if mode not in ("ephemeral", "fixed"):
                return "Modo inválido."
            if len(secret) < 8:
                return "La contraseña debe tener al menos 8 caracteres."
            self.key = hashlib.scrypt(secret.encode("utf-8"), salt=b"eaglefox-chat-v1",
                                      n=2 ** 14, r=8, p=1, dklen=32)
            self.mode, self.state = mode, "starting"
            self.gen += 1
            gen = self.gen
            ls = socket.socket()
            ls.bind(("127.0.0.1", 0))
            ls.listen(4)
            self.lsock, self.lport = ls, ls.getsockname()[1]
        threading.Thread(target=self._accept_loop, args=(ls, gen), daemon=True).start()
        if self.no_tor:
            with self.lock:
                self.state, self.pct, self.onion = "ready", 100, "a" * 56 + ".onion"
        else:
            threading.Thread(target=self._run_tor, args=(gen,), daemon=True).start()
        return ""

    def stop(self):
        with self.lock:
            proc, base, mode, ls, c = self.proc, self.base, self.mode, self.lsock, self.conn
            self.gen += 1
            self._clear()
        for s in (c, ls):
            if s is not None:
                try:
                    if s is c:
                        _send(s, {"t": "bye"})
                    s.close()
                except OSError:
                    pass
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if (mode == "ephemeral" and base and os.path.basename(base).startswith("efchat-")
                and os.path.dirname(base) == tempfile.gettempdir()):
            shutil.rmtree(base, ignore_errors=True)

    def status(self):
        with self.lock:
            return {"state": self.state, "pct": self.pct, "mode": self.mode,
                    "onion": self.onion, "err": self.err, "log": self.log[-6:],
                    "connected": self.conn is not None, "connecting": self.connecting}

    def clear(self):
        with self.lock:
            self.msgs = []

    def poll(self, after):
        with self.lock:
            return [m for m in self.msgs if m["i"] > after]

    # ---- Tor
    def _run_tor(self, gen):
        mode = self.mode
        try:
            base = FIXED_DIR if mode == "fixed" else tempfile.mkdtemp(prefix="efchat-")
            os.makedirs(base + "/data", 0o700, exist_ok=True)
            os.chmod(base, 0o700)
            socks = _free_port()
            with open(base + "/torrc", "w") as f:
                f.write(_torrc(base, socks, self.lport))
        except OSError as e:
            return self._fail("No pude preparar la carpeta de Tor: %s" % e)
        with self.lock:
            if gen != self.gen:
                return
            self.base, self.socks = base, socks
        exe = shutil.which("tor") or "/usr/sbin/tor"
        try:
            proc = subprocess.Popen([exe, "-f", base + "/torrc"], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError:
            return self._fail("No se pudo iniciar Tor. Instálalo con: sudo apt install tor")
        with self.lock:
            if gen != self.gen:
                proc.terminate()
                return
            self.proc = proc
        for line in proc.stdout:
            line = line.rstrip()
            with self.lock:
                if gen != self.gen:
                    return
                self.log.append(line[-200:])
                del self.log[:-12]
            m = re.search(r"Bootstrapped (\d+)%", line)
            if m:
                with self.lock:
                    self.pct = int(m.group(1))
                if int(m.group(1)) == 100:
                    self._read_hostname(base, gen)
        with self.lock:
            alive = gen == self.gen and self.state not in ("off", "error")
        if alive:
            self._fail("Tor se cerró de forma inesperada (mira el registro).")

    def _read_hostname(self, base, gen):
        for _ in range(30):
            try:
                host = open(base + "/hs/hostname").read().strip()
                if ONION_RE.match(host):
                    with self.lock:
                        if gen == self.gen:
                            self.onion, self.state = host, "ready"
                    return
            except OSError:
                pass
            time.sleep(0.5)
        self._fail("Tor arrancó pero no generó la dirección .onion.")

    # ---- red: escuchar y conectar
    def _accept_loop(self, ls, gen):
        while True:
            try:
                c, _ = ls.accept()
            except OSError:
                return
            if gen != self.gen:
                c.close()
                return
            threading.Thread(target=self._serve, args=(c, gen), daemon=True).start()

    def _serve(self, c, gen):
        try:
            c.settimeout(15)
            f = c.makefile("rb")
            nb = secrets.token_hex(16)
            _send(c, {"t": "hello", "n": nb})
            r = _read(f)
            na = r.get("n")
            if r.get("t") != "auth" or not isinstance(na, str) or not HEX_RE.match(na):
                raise ValueError("protocolo")
            if not hmac.compare_digest(_mac(self.key, b"A", nb, na), str(r.get("h", ""))):
                self._say("sys", "Alguien intentó conectarse con otra contraseña.")
                raise ValueError("auth")
            with self.lock:
                if self.conn is not None or gen != self.gen:
                    raise ValueError("ocupado")
                _send(c, {"t": "ok", "h": _mac(self.key, b"B", na, nb)})
                self.conn = c
            self._say("sys", "Contacto conectado.")
            self._pump(c, f, gen)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        finally:
            self._drop(c)

    def connect(self, onion):
        onion = onion.strip().lower()
        with self.lock:
            if self.state != "ready":
                return "Primero activa Tor."
            if not ONION_RE.match(onion):
                return "La dirección debe ser de 56 letras/números y terminar en .onion."
            if self.conn is not None or self.connecting:
                return "Ya hay una conexión."
            self.connecting, gen = True, self.gen
        threading.Thread(target=self._do_connect, args=(onion, gen), daemon=True).start()
        return ""

    def _do_connect(self, onion, gen):
        c = None
        try:
            self._say("sys", "Conectando… (Tor puede tardar hasta un minuto)")
            c = (self.connect_override(onion) if self.connect_override
                 else socks_connect(onion, 80, self.socks))
            c.settimeout(20)
            f = c.makefile("rb")
            h = _read(f)
            nb = h.get("n")
            if h.get("t") != "hello" or not isinstance(nb, str) or not HEX_RE.match(nb):
                raise ValueError("protocolo")
            na = secrets.token_hex(16)
            _send(c, {"t": "auth", "n": na, "h": _mac(self.key, b"A", nb, na)})
            r = _read(f)
            if r.get("t") != "ok" or not hmac.compare_digest(
                    _mac(self.key, b"B", na, nb), str(r.get("h", ""))):
                raise ValueError("auth")
            with self.lock:
                if self.conn is not None or gen != self.gen:
                    raise ValueError("ocupado")
                self.conn = c
            self._say("sys", "Conectado con el contacto.")
            self._pump(c, f, gen)
        except ValueError:
            self._say("sys", "El contacto cerró la conexión (¿contraseña distinta?).")
        except (OSError, KeyError, TypeError):
            self._say("sys", "No se alcanzó al contacto (¿está conectado?).")
        finally:
            self._drop(c)
            with self.lock:
                self.connecting = False

    def _pump(self, c, f, gen):
        c.settimeout(None)
        while gen == self.gen:
            o = _read(f)
            if o.get("t") == "m" and isinstance(o.get("s"), str):
                self._say("peer", o["s"][:2000])
            elif o.get("t") == "bye":
                break

    def _drop(self, c):
        if c is None:
            return
        was = False
        with self.lock:
            if self.conn is c:
                self.conn, was = None, True
        try:
            c.close()
        except OSError:
            pass
        if was:
            self._say("sys", "Contacto desconectado.")

    def send(self, text):
        text = text.strip()[:2000]
        with self.lock:
            c = self.conn
        if c is None:
            return "Sin conexión con un contacto."
        try:
            with self.sendlock:
                _send(c, {"t": "m", "s": text})
        except OSError:
            return "No se pudo enviar."
        self._say("me", text)
        return ""


_net = ChatNet()
atexit.register(_net.stop)


def serve(net, port=API_PORT):
    """API local para la pagina del chat. Solo acepta 127.0.0.1 y paginas locales."""
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):
            pass

        def _out(self, code, obj, hdr=None):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (hdr or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _ok(self):
            host = (self.headers.get("Host") or "").lower()
            org = self.headers.get("Origin") or ""
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                return None
            if host not in ("127.0.0.1:%d" % port, "localhost:%d" % port):
                return None
            if org and not org.startswith(("http://127.0.0.1:", "http://localhost:")):
                return None
            return {"Access-Control-Allow-Origin": org or "*",
                    "Access-Control-Allow-Headers": "Content-Type"}

        def do_OPTIONS(self):
            h = self._ok()
            self._out(204 if h else 403, {}, h)

        def do_GET(self):
            h = self._ok()
            if h is None:
                return self._out(403, {"ok": False})
            u = urlparse(self.path)
            if u.path == "/c/status":
                return self._out(200, net.status(), h)
            if u.path == "/c/poll":
                try:
                    after = int(parse_qs(u.query).get("after", ["0"])[0])
                except ValueError:
                    after = 0
                return self._out(200, {"msgs": net.poll(after)}, h)
            self._out(404, {"ok": False}, h)

        def do_POST(self):
            h = self._ok()
            if h is None:
                return self._out(403, {"ok": False})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(n)) if 0 < n < 20000 else {}
            except (ValueError, OSError):
                d = {}
            if not isinstance(d, dict):
                d = {}
            p = urlparse(self.path).path
            if p == "/c/start":
                err = net.start(str(d.get("mode", "")), str(d.get("secret", "")))
            elif p == "/c/connect":
                err = net.connect(str(d.get("onion", "")))
            elif p == "/c/send":
                err = net.send(str(d.get("text", "")))
            elif p == "/c/clear":
                net.clear()
                err = ""
            elif p == "/c/stop":
                net.stop()
                err = ""
            else:
                return self._out(404, {"ok": False}, h)
            self._out(200, {"ok": not err, "err": err}, h)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


_api = None


def start():
    """Arranca solo la API local. Tor NO se inicia hasta que el usuario lo pida."""
    global _api
    if _api is not None:
        return True
    try:
        _api = serve(_net, API_PORT)
    except OSError:
        return False
    return True
