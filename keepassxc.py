"""Cliente del protocolo KeePassXC-Browser para EAGLE FOX (sin dependencias de Qt).

Habla con KeePassXC por su socket local, con el mismo protocolo que usa la extension
oficial KeePassXC-Browser. Las contrasenas viven SOLO en tu archivo .kdbx: EAGLE FOX
guarda unicamente el identificador de la vinculacion (ver `state_path`).

Requiere pynacl:   pip install pynacl
"""
from __future__ import annotations

import base64
import codecs
import json
import os
import socket
from contextlib import contextmanager
from pathlib import Path

try:  # pynacl
    from nacl.public import Box, PrivateKey, PublicKey
    from nacl.utils import random as _random
except ImportError:  # se avisa al usuario al usarlo, no al importar
    Box = PrivateKey = PublicKey = _random = None

STATE_FILE = "keepassxc.json"
NONCE_SIZE = 24

_ES = {
    1: "La base de datos de KeePassXC está bloqueada o cerrada. Desbloquéala en KeePassXC y vuelve a intentarlo.",
    6: "KeePassXC denegó o canceló el acceso.",
    10: "Esta vinculación ya no es válida para la base de datos abierta. Usa «Conectar con KeePassXC» otra vez.",
    11: "Todavía no has vinculado EAGLE FOX con ninguna base de datos. Usa «Conectar con KeePassXC».",
    15: "No hay entradas guardadas para este sitio.",
}


class KeePassXCError(Exception):
    def __init__(self, message: str, code: int | None = None, server_text: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.server_text = server_text.lower()


class NotAssociated(KeePassXCError):
    """Aun no hay vinculacion (o ya no es valida)."""


def _require_nacl() -> None:
    if Box is None:
        raise KeePassXCError("Falta la librería pynacl. Instálala con:  pip install pynacl")


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.b64decode(text)


def increment_nonce(nonce: bytes) -> bytes:
    """+1 en little-endian (igual que sodium_increment); KeePassXC responde con el nonce incrementado."""
    out, carry = bytearray(nonce), 1
    for i in range(len(out)):
        carry += out[i]
        out[i] = carry & 0xFF
        carry >>= 8
    return bytes(out)


def socket_candidates() -> list[str]:
    """Rutas posibles del socket de KeePassXC en Linux (nativo, Flatpak, Snap y versiones viejas)."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    paths = [
        os.environ.get("EAGLE_FOX_KPXC_SOCKET", ""),  # para forzar una ruta propia
        f"{runtime}/app/org.keepassxc.KeePassXC/org.keepassxc.KeePassXC.BrowserServer",
        f"{runtime}/org.keepassxc.KeePassXC.BrowserServer",
        f"{runtime}/snap.keepassxc/org.keepassxc.KeePassXC.BrowserServer",
        "/tmp/kpxc_server",
    ]
    return [p for p in paths if p]


def find_socket() -> str:
    for p in socket_candidates():
        if os.path.exists(p):
            return p
    raise KeePassXCError(
        "No encuentro KeePassXC. Ábrelo y activa en Herramientas → Configuración → "
        "Integración con el navegador la casilla «Activar integración con el navegador»."
    )


def _parse_code(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _raise_if_error(obj: dict) -> None:
    """Errores de KeePassXC: vienen como errorCode/error, a nivel externo o dentro del mensaje cifrado."""
    code = _parse_code(obj.get("errorCode"))
    failed = str(obj.get("success", "true")).lower() == "false"
    if code or failed:
        text = str(obj.get("error") or "")
        msg = _ES.get(code) or (f"KeePassXC respondió con un error: {text}" if text else "KeePassXC rechazó la petición.")
        raise KeePassXCError(msg, code, text)


class _Conn:
    """Socket con lectura de JSON por trozos (un mensaje puede llegar partido o pegado a otro)."""

    def __init__(self, path: str, timeout: float) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(path)
        except OSError as exc:
            self.sock.close()
            raise KeePassXCError(
                "KeePassXC no responde. Comprueba que está abierto y que la integración con el navegador está activada."
            ) from exc
        self._buf = ""
        self._dec = json.JSONDecoder()
        self._utf8 = codecs.getincrementaldecoder("utf-8")()

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def send(self, obj: dict) -> None:
        self.sock.sendall(json.dumps(obj).encode("utf-8"))

    def recv(self, timeout: float | None = None) -> dict:
        if timeout is not None:
            self.sock.settimeout(timeout)
        while True:
            text = self._buf.lstrip()
            if text:
                try:
                    obj, end = self._dec.raw_decode(text)
                    self._buf = text[end:]
                    return obj
                except json.JSONDecodeError:
                    pass  # mensaje incompleto: leer mas
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout as exc:
                raise KeePassXCError(
                    "KeePassXC no respondió a tiempo. Mira si está esperando una confirmación en su ventana."
                ) from exc
            if not chunk:
                raise KeePassXCError("KeePassXC cerró la conexión.")
            self._buf += self._utf8.decode(chunk)


class _Session:
    """Una conexion con las claves de sesion ya intercambiadas (change-public-keys)."""

    def __init__(self, conn: _Conn, timeout: float) -> None:
        self.conn, self.timeout = conn, timeout
        self.client_id = _b64e(_random(NONCE_SIZE))
        self._key = PrivateKey.generate()
        self.client_pub = _b64e(self._key.public_key.encode())
        nonce = _random(NONCE_SIZE)
        conn.send({"action": "change-public-keys", "publicKey": self.client_pub,
                   "nonce": _b64e(nonce), "clientID": self.client_id})
        resp = self._wait("change-public-keys", timeout)
        if str(resp.get("success", "")).lower() != "true" or not resp.get("publicKey"):
            raise KeePassXCError("KeePassXC no aceptó el intercambio de claves.")
        self._box = Box(self._key, PublicKey(_b64d(resp["publicKey"])))

    def _wait(self, action: str, timeout: float | None) -> dict:
        """Espera la respuesta a `action`; ignora avisos como database-locked/unlocked."""
        while True:
            resp = self.conn.recv(timeout)
            if resp.get("action") == action:
                _raise_if_error(resp)
                return resp
            if resp.get("errorCode") is not None:
                _raise_if_error(resp)

    def call(self, action: str, payload: dict | None = None, timeout: float | None = None) -> dict:
        nonce = _random(NONCE_SIZE)
        inner = dict(payload or {}, action=action)
        cipher = self._box.encrypt(json.dumps(inner).encode("utf-8"), nonce).ciphertext
        self.conn.send({"action": action, "message": _b64e(cipher), "nonce": _b64e(nonce), "clientID": self.client_id})
        resp = self._wait(action, timeout or self.timeout)
        if not resp.get("message") or not resp.get("nonce"):
            raise KeePassXCError("Respuesta vacía de KeePassXC.")
        reply_nonce = _b64d(resp["nonce"])
        if reply_nonce != increment_nonce(nonce):
            raise KeePassXCError("KeePassXC devolvió un nonce inesperado; se descartó la respuesta por seguridad.")
        try:
            plain = self._box.decrypt(_b64d(resp["message"]), reply_nonce)
        except Exception as exc:  # noqa: BLE001 - nacl.exceptions.CryptoError u otros
            raise KeePassXCError("No se pudo descifrar la respuesta de KeePassXC.") from exc
        data = json.loads(plain.decode("utf-8"))
        _raise_if_error(data)
        return data


def _normalize(entries) -> list[dict]:
    out = []
    for e in entries or []:
        out.append({
            "login": str(e.get("login", "")),
            "name": str(e.get("name", "")),
            "password": str(e.get("password", "")),
            "uuid": str(e.get("uuid", "")),
            "group": str(e.get("group", "")),
            "expired": str(e.get("expired", "")).lower() == "true",
        })
    return out


class KeePassXCClient:
    """Cada operacion abre su propia conexion: no hay estado que se pueda quedar colgado."""

    def __init__(self, state_dir: Path, timeout: float = 20.0) -> None:
        self.state_path = Path(state_dir) / STATE_FILE
        self.timeout = timeout

    # ------------------------------------------------------------ vinculacion guardada
    def _load(self) -> dict | None:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if data.get("id") and data.get("idKey") else None

    def _save(self, state: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # solo tu usuario
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, self.state_path)

    def is_associated(self) -> bool:
        return self._load() is not None

    def forget(self) -> None:
        try:
            self.state_path.unlink()
        except OSError:
            pass

    def _need_state(self) -> dict:
        st = self._load()
        if st is None:
            raise NotAssociated(_ES[11], 11)
        return st

    @contextmanager
    def _session(self, timeout: float | None = None):
        _require_nacl()
        t = timeout or self.timeout
        conn = _Conn(find_socket(), t)
        try:
            yield _Session(conn, t)
        finally:
            conn.close()

    def _test_associate(self, s: _Session, st: dict) -> None:
        try:
            s.call("test-associate", {"id": st["id"], "key": st["idKey"]})
        except KeePassXCError as exc:
            # Solo es "vinculacion invalida" si KeePassXC lo dijo con un codigo de error.
            # Sin codigo (nonce raro, descifrado fallido, socket) o con 1 (base bloqueada): se deja tal cual.
            if exc.code is None or exc.code == 1:
                raise
            raise NotAssociated(_ES[10], exc.code, exc.server_text) from exc

    # ------------------------------------------------------------ operaciones
    def associate(self) -> None:
        """KeePassXC mostrara un cuadro para que le pongas nombre a la conexion."""
        with self._session(timeout=180) as s:
            id_key = PrivateKey.generate().public_key.encode()  # solo se usa la parte publica
            data = s.call("associate", {"key": s.client_pub, "idKey": _b64e(id_key)}, timeout=180)
            if not data.get("id"):
                raise KeePassXCError("KeePassXC no devolvió el identificador de la vinculación.")
            self._save({"id": data["id"], "idKey": _b64e(id_key), "hash": data.get("hash", "")})

    def get_logins(self, url: str) -> list[dict]:
        st = self._need_state()
        with self._session() as s:
            self._test_associate(s, st)
            return self._logins(s, st, url)

    def _logins(self, s: _Session, st: dict, url: str) -> list[dict]:
        try:
            # timeout largo: KeePassXC puede pedirte permiso para entregar la entrada
            data = s.call("get-logins", {"url": url, "keys": [{"id": st["id"], "key": st["idKey"]}]}, timeout=120)
        except KeePassXCError as exc:
            if exc.code == 15 or "no logins" in exc.server_text:
                return []
            raise
        return _normalize(data.get("entries"))

    @staticmethod
    def _plan(entries: list[dict], login: str, password: str) -> dict:
        for e in entries:
            if e["login"] == login:
                same = e["password"] == password
                return {"state": "unchanged" if same else "update", "uuid": "" if same else e["uuid"]}
        return {"state": "new", "uuid": ""}

    @staticmethod
    def _write(s: _Session, st: dict, url: str, login: str, password: str, uuid: str) -> str:
        payload = {"id": st["id"], "url": url, "submitUrl": url, "login": login, "password": password}
        if uuid:
            payload["uuid"] = uuid
        s.call("set-login", payload)
        return "updated" if uuid else "created"

    def plan_login(self, url: str, login: str, password: str) -> dict:
        """Solo consulta: {'state': 'new'|'update'|'unchanged', 'uuid': ...}. No escribe nada."""
        st = self._need_state()
        with self._session() as s:
            self._test_associate(s, st)
            return self._plan(self._logins(s, st, url), login, password)

    def write_login(self, url: str, login: str, password: str, uuid: str = "") -> str:
        """Escribe sin volver a consultar. Devuelve 'created' o 'updated'."""
        st = self._need_state()
        with self._session() as s:
            self._test_associate(s, st)
            return self._write(s, st, url, login, password, uuid)

    def save_login(self, url: str, login: str, password: str) -> str:
        """Consulta y escribe en una sola conexion. Devuelve 'created', 'updated' o 'unchanged'."""
        st = self._need_state()
        with self._session() as s:
            self._test_associate(s, st)
            plan = self._plan(self._logins(s, st, url), login, password)
            if plan["state"] == "unchanged":
                return "unchanged"
            return self._write(s, st, url, login, password, plan["uuid"])
