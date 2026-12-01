"""Cliente local para controlar la grabacion de OBS Studio por obs-websocket v5."""
from __future__ import annotations

from typing import Callable


class ObsBridge:
    def __init__(
        self,
        client_factory: Callable | None = None,
        timeout: float = 1.5,
    ) -> None:
        self._client_factory = client_factory
        self._timeout = timeout
        self._client = None
        self._last_output_path = ""

    def execute(self, action: str, password: str = "") -> dict:
        actions = {
            "connect": lambda: self.connect(password),
            "disconnect": self.disconnect,
            "start": self.start,
            "stop": self.stop,
            "pause": self.pause,
            "resume": self.resume,
            "status": self.status,
        }
        operation = actions.get(action)
        if operation is None:
            return self._result_error("Acción de OBS no reconocida.")
        return operation()

    def connect(self, password: str = "") -> dict:
        self._discard_client()
        factory = self._client_factory
        if factory is None:
            try:
                import obsws_python
            except ImportError:
                return self._result_error(
                    "Falta obsws-python. Instala las dependencias de Eagle Fox."
                )
            factory = obsws_python.ReqClient
        try:
            if not isinstance(password, str):
                raise TypeError("La contraseña debe ser texto.")
            self._client = factory(
                host="127.0.0.1",
                port=4455,
                password=password,
                timeout=self._timeout,
            )
            return {
                "ok": True,
                "connected": True,
                "message": "Conectado con OBS.",
            }
        except Exception as exc:
            self._discard_client()
            return self._failure("connect", exc)

    def disconnect(self) -> dict:
        client = self._client
        self._client = None
        if client is None:
            return {"ok": True, "connected": False, "message": "Desconectado de OBS."}
        try:
            client.disconnect()
            return {"ok": True, "connected": False, "message": "Desconectado de OBS."}
        except Exception as exc:
            return self._failure("disconnect", exc)

    def start(self) -> dict:
        return self._request("start", "start_record")

    def stop(self) -> dict:
        try:
            response = self._require_client().stop_record()
            path = self._field(response, "output_path", "")
            if isinstance(path, str) and path:
                self._last_output_path = path
            return {
                "ok": True,
                "connected": True,
                "recording": False,
                "paused": False,
                "output_path": self._last_output_path,
                "message": "Grabación detenida.",
            }
        except Exception as exc:
            return self._failure("stop", exc)

    def pause(self) -> dict:
        return self._request("pause", "pause_record")

    def resume(self) -> dict:
        return self._request("resume", "resume_record")

    def status(self) -> dict:
        if self._client is None:
            return self._result_error("Conecta primero con OBS.")
        try:
            response = self._require_client().get_record_status()
            duration = self._field(response, "output_duration", 0)
            try:
                duration = int(duration)
            except (TypeError, ValueError):
                duration = 0
            return {
                "ok": True,
                "connected": True,
                "recording": bool(self._field(response, "output_active", False)),
                "paused": bool(self._field(response, "output_paused", False)),
                "duration_ms": duration,
                "timecode": str(self._field(response, "output_timecode", "") or ""),
                "last_output_path": self._last_output_path,
            }
        except Exception as exc:
            if self._client is not None and self._connection_lost(exc):
                self._discard_client()
            return self._failure("status", exc)

    def _request(self, action: str, method: str) -> dict:
        try:
            getattr(self._require_client(), method)()
            return {
                "ok": True,
                "connected": True,
                "message": {
                    "start": "Grabación iniciada.",
                    "pause": "Grabación pausada.",
                    "resume": "Grabación reanudada.",
                }[action],
            }
        except Exception as exc:
            if self._client is not None and self._connection_lost(exc):
                self._discard_client()
            return self._failure(action, exc)

    def _require_client(self):
        if self._client is None:
            raise ConnectionError("OBS no está conectado.")
        return self._client

    def _discard_client(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            try:
                client.disconnect()
            except Exception:
                pass

    @staticmethod
    def _field(response, name: str, default=None):
        if isinstance(response, dict):
            return response.get(name, default)
        return getattr(response, name, default)

    @staticmethod
    def _connection_lost(exc: Exception) -> bool:
        text = str(exc).lower()
        return isinstance(exc, (ConnectionError, TimeoutError, OSError)) or any(
            word in text for word in ("connection", "closed", "timed out", "timeout", "refused")
        )

    def _failure(self, action: str, exc: Exception) -> dict:
        text = str(exc).lower()
        if isinstance(exc, ConnectionError) and "no está conectado" in text:
            error = "Conecta primero con OBS."
        elif "auth" in text or "password" in text or "identify" in text:
            error = "OBS rechazó la contraseña o la autenticación WebSocket."
        elif action == "connect":
            error = (
                "No se pudo conectar con OBS en 127.0.0.1:4455. "
                "Abre OBS y activa el servidor WebSocket v5."
            )
        elif self._connection_lost(exc):
            error = "Se perdió la conexión con OBS. Comprueba que OBS siga abierto."
        else:
            label = {
                "disconnect": "desconectar",
                "start": "iniciar la grabación",
                "stop": "detener la grabación",
                "pause": "pausar la grabación",
                "resume": "reanudar la grabación",
                "status": "consultar el estado",
            }.get(action, "comunicarse con OBS")
            error = f"No se pudo {label} (error {type(exc).__name__})."
        return {
            "ok": False,
            "connected": self._client is not None,
            "error": error,
        }

    @staticmethod
    def _result_error(message: str) -> dict:
        return {"ok": False, "connected": False, "error": message}
