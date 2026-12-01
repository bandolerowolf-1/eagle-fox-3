"""Complementos de EAGLE FOX.

1) Extensiones de Chromium (Manifest V3) con QWebEngineExtensionManager (Qt >= 6.10).
   Es un soporte parcial: Qt implementa solo una parte de las APIs `chrome.*`.
2) Addons propios: archivos .js / .user.js / .css en la carpeta `addons` del usuario.
   Cabecera opcional estilo Greasemonkey (@name, @match, @include, @exclude, @run-at).
   No hay APIs GM_*; el codigo corre en la pagina como JavaScript normal.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineScript

from util import app_dir, data_dir, glob_to_regex, parse_userscript_meta

SCRIPT_PREFIX = "eaglefox-addon:"



@dataclass
class UserAddon:
    path: Path
    name: str
    kind: str  # "js" | "css"
    source: str
    matches: list[str] = field(default_factory=list)
    excludes: list[str] = field(default_factory=list)
    run_at: str = "document-end"
    enabled: bool = True


def addons_folder() -> Path:
    d = data_dir() / "addons"
    d.mkdir(exist_ok=True)
    return d


class UserAddonManager:
    """Carga los archivos de la carpeta de addons y los inyecta en un perfil."""

    def __init__(self, store) -> None:
        self.store = store
        self.addons: list[UserAddon] = []

    def disabled_set(self) -> set[str]:
        return set(self.store.get("disabled_addons", []))

    def set_enabled(self, name: str, enabled: bool) -> None:
        s = self.disabled_set()
        (s.discard if enabled else s.add)(name)
        self.store.set("disabled_addons", sorted(s))

    def scan(self) -> list[UserAddon]:
        found: list[UserAddon] = []
        folders = [addons_folder(), app_dir() / "addons", app_dir() / "addons_catalogo"]
        disabled = self.disabled_set()
        for folder in folders:
            if not folder.is_dir():
                continue
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() not in (".js", ".css"):
                    continue
                try:
                    src = p.read_text(encoding="utf-8")
                except OSError:
                    continue
                if p.suffix.lower() == ".css":
                    meta = {"name": p.stem, "match": ["*"], "exclude": [], "run-at": "document-start"}
                    kind = "css"
                else:
                    meta = parse_userscript_meta(src)
                    kind = "js"
                name = meta.get("name") or p.stem
                found.append(UserAddon(
                    path=p, name=name, kind=kind, source=src,
                    matches=meta.get("match") or ["*"], excludes=meta.get("exclude") or [],
                    run_at=meta.get("run-at", "document-end"), enabled=name not in disabled,
                ))
        self.addons = found
        return found

    @staticmethod
    def _wrap(a: UserAddon) -> str:
        inc = json.dumps([glob_to_regex(m) for m in a.matches])
        exc = json.dumps([glob_to_regex(m) for m in a.excludes])
        if a.kind == "css":
            body = (
                "var s=document.createElement('style');s.textContent=" + json.dumps(a.source) + ";"
                "(document.head||document.documentElement).appendChild(s);"
            )
        else:
            body = a.source
        return (
            "(function(){var u=location.href;"
            f"var inc={inc},exc={exc};"
            "if(!inc.some(function(r){return new RegExp(r).test(u)}))return;"
            "if(exc.some(function(r){return new RegExp(r).test(u)}))return;"
            f"try{{{body}\n}}catch(e){{console.error('[EAGLE FOX addon]',{json.dumps(a.name)},e)}}"
            "})();"
        )

    def install_into(self, profile) -> int:
        coll = profile.scripts()
        for old in [s for s in coll.toList() if s.name().startswith(SCRIPT_PREFIX)]:
            coll.remove(old)
        n = 0
        for a in self.addons:
            if not a.enabled:
                continue
            s = QWebEngineScript()
            s.setName(SCRIPT_PREFIX + a.name)
            s.setSourceCode(self._wrap(a))
            s.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            s.setRunsOnSubFrames(False)
            point = {
                "document-start": QWebEngineScript.InjectionPoint.DocumentCreation,
                "document-idle": QWebEngineScript.InjectionPoint.Deferred,
            }.get(a.run_at, QWebEngineScript.InjectionPoint.DocumentReady)
            s.setInjectionPoint(point)
            coll.insert(s)
            n += 1
        return n


# ----------------------------------------------------------------- extensiones MV3
def _call(obj, name: str, default=None):
    fn = getattr(obj, name, None)
    try:
        return fn() if callable(fn) else default
    except Exception:  # noqa: BLE001 - API variable segun la version de Qt
        return default


class ExtensionHub(QObject):
    """Envoltorio tolerante alrededor de QWebEngineExtensionManager."""

    changed = pyqtSignal()
    message = pyqtSignal(str)

    def __init__(self, profile, eagle, parent=None, store=None) -> None:
        super().__init__(parent)
        self.profile = profile
        self.eagle = eagle
        self.store = store
        self._expect_install = 0   # instalaciones que EAGLE FOX pidio en esta sesion
        self._enable_slot = 0      # para activar las extensiones de una en una
        self._setting_enabled = False  # guarda contra llamadas reentrantes a setExtensionEnabled
        self.mgr = None
        getter = getattr(profile, "extensionManager", None)
        safe = os.environ.get("EAGLE_FOX_SAFE") == "1" or os.environ.get("EAGLE_FOX_NO_EXTENSIONS") == "1"
        if safe:
            getter = None  # modo seguro: no toca el motor de extensiones de Qt (evita cierres por setExtensionEnabled)
        if callable(getter):
            try:
                self.mgr = getter()
            except Exception:  # noqa: BLE001
                self.mgr = None
        self._recover_from_crash()
        # Si hubo cierres previos al activar extensiones, desactivar el motor MV3 para no volver a crashear.
        if self.mgr is not None:
            self._connect("installFinished", self._on_installed)
            self._connect("loadFinished", self._on_loaded)
            self._connect("uninstallFinished", self._on_event)
            self._connect("unloadFinished", self._on_event)
            QTimer.singleShot(2500, self.install_bundled)

    @property
    def supported(self) -> bool:
        return self.mgr is not None

    def _connect(self, signal_name: str, slot) -> None:
        signal = getattr(self.mgr, signal_name, None)
        if signal is not None:
            signal.connect(slot)

    # -- extensiones activadas por el usuario (Qt las carga SIEMPRE desactivadas al instalar y al arrancar)
    @staticmethod
    def _key(info) -> str:
        return str(_call(info, "id", "") or _call(info, "path", "") or _call(info, "name", ""))

    def _enabled_keys(self) -> set[str]:
        return set(self.store.get("enabled_extensions", [])) if self.store is not None else set()

    def _remember(self, info, on: bool) -> None:
        if self.store is None:
            return
        keys = self._enabled_keys()
        (keys.add if on else keys.discard)(self._key(info))
        self.store.set("enabled_extensions", sorted(k for k in keys if k))
        self.store.flush()

    # -- proteccion: una extension que tumba Qt/Chromium no debe tumbarlo en cada arranque
    def _blocked_keys(self) -> set[str]:
        return set(self.store.get("blocked_extensions", [])) if self.store is not None else set()

    def _recover_from_crash(self) -> None:
        if self.store is None:
            return
        pending = str(self.store.get("enabling_extension", "") or "")
        if not pending:
            return
        blocked = self._blocked_keys() | {pending}
        self.store.set("blocked_extensions", sorted(blocked))
        self.store.set("enabled_extensions", sorted(self._enabled_keys() - {pending}))
        self.store.set("enabling_extension", "")
        self.store.flush()
        QTimer.singleShot(3000, lambda: self.message.emit(
            "El navegador se cerro al activar una extension; se dejo desactivada para que no vuelva a pasar."))

    def _guard_start(self, key: str) -> None:
        if self.store is None:
            return
        self.store.set("enabling_extension", key)
        self.store.flush()
        QTimer.singleShot(10000, self._guard_clear)  # si sigue vivo tras 10 s, la activacion fue segura

    def _guard_clear(self) -> None:
        if self.store is not None:
            self.store.set("enabling_extension", "")
            self.store.flush()

    # IMPORTANTE: el `info` que Qt entrega en una senal es una referencia a un objeto temporal.
    # Si se guarda y se usa despues (por ejemplo dentro de un QTimer) apunta a memoria liberada y
    # cierra el programa (bad_alloc / segfault). Por eso aqui solo se guardan la clave y el nombre
    # (texto), y al activar se vuelve a pedir a Qt un `info` vigente.
    def _fresh_info(self, key: str):
        for cand in _call(self.mgr, "extensions", []) or []:
            if self._key(cand) == key:
                return cand
        return None

    def _enable_by_key(self, key: str, name: str) -> None:
        if self.mgr is None:
            return
        if key in self._blocked_keys():
            self.message.emit(f"'{name}' cerro el navegador antes y esta bloqueada. "
                              "Activala a mano desde Complementos si quieres reintentarlo.")
            return
        info = self._fresh_info(key)
        if info is None:
            self.message.emit(f"No encontre '{name}' para activarla.")
            return
        if _call(info, "isEnabled", False):
            return
        self._guard_start(key)
        try:
            self.mgr.setExtensionEnabled(info, True)
        except Exception as exc:  # noqa: BLE001
            self.message.emit(f"No se pudo activar '{name}': {exc}")
            return
        self.changed.emit()

    def _enable_later(self, key: str, name: str) -> None:
        """Activa fuera del manejador de la senal, de una en una."""
        self._enable_slot += 1
        delay = 400 * (1 + min(self._enable_slot, 10))
        QTimer.singleShot(delay, lambda: self._enable_by_key(key, name))

    def _on_installed(self, info=None) -> None:
        if self._expect_install <= 0:
            # Qt tambien avisa de extensiones que ya estaban instaladas: eso no es una instalacion nueva
            self.changed.emit()
            return
        self._expect_install -= 1
        if info is not None:
            name = str(_call(info, "name", "?") or "?")
            err = _call(info, "error", "")
            if err:
                self.message.emit(f"No se pudo instalar '{name}': {err}")
            else:
                # No se activa automaticamente: setExtensionEnabled justo despues de instalar
                # puede cerrar Qt WebEngine en algunas versiones. El usuario la activa desde Complementos.
                self.message.emit(f"Extension '{name}' instalada. "
                                  "Activala desde Complementos > Extensiones si quieres usarla.")
        self.changed.emit()

    def _on_loaded(self, info=None) -> None:
        self._on_event(info)

    # -- eventos
    def _on_event(self, info=None) -> None:
        if info is not None and self.mgr is not None:
            if _call(info, "isLoaded", True) and not _call(info, "isEnabled", True):
                pass  # el usuario decide; Qt carga las extensiones deshabilitadas
            err = _call(info, "error", "")
            if err:
                self.message.emit(f"Extension '{_call(info, 'name', '?')}': {err}")
        self.changed.emit()

    # -- consultas
    def entries(self) -> list[dict]:
        if self.mgr is None:
            return []
        items = _call(self.mgr, "extensions", []) or []
        out = []
        for info in items:
            out.append({
                "info": info,
                "id": _call(info, "id", ""),
                "name": _call(info, "name", "?") or "?",
                "enabled": bool(_call(info, "isEnabled", False)),
                "loaded": bool(_call(info, "isLoaded", False)),
                "popup": _call(info, "actionPopupUrl", None),
                "path": _call(info, "path", ""),
            })
        return out

    # -- acciones
    def install(self, path: str) -> None:
        if self.mgr is None:
            self.message.emit("Esta version de Qt no soporta extensiones (necesitas PyQt6 >= 6.10).")
            return
        try:
            self._report_to_eagle(path)
            self._expect_install += 1
            self.mgr.installExtension(path)  # asincrono: el resultado llega por installFinished
        except Exception as exc:  # noqa: BLE001
            self._expect_install = max(0, self._expect_install - 1)
            self.message.emit(f"No se pudo instalar: {exc}")

    def set_enabled(self, entry: dict, enabled: bool) -> None:
        if self.mgr is None or self._setting_enabled:
            return
        self._setting_enabled = True
        try:
            key = self._key(entry["info"])
            info = self._fresh_info(key) or entry["info"]  # nunca usar un info viejo
            if enabled and self.store is not None:
                self.store.set("blocked_extensions", sorted(self._blocked_keys() - {key}))
                self._guard_start(key)
            self.mgr.setExtensionEnabled(info, enabled)
            self._remember(info, enabled)
        except Exception as exc:  # noqa: BLE001
            self.message.emit(f"No se pudo cambiar la extension: {exc}")
        finally:
            self._setting_enabled = False
        self.changed.emit()

    def uninstall(self, entry: dict) -> None:
        if self.mgr is not None:
            info = self._fresh_info(self._key(entry["info"])) or entry["info"]
            self._remember(info, False)
            self.mgr.uninstallExtension(info)

    def install_bundled(self) -> None:
        """Instala las extensiones que vengan en la carpeta `extensions` (por ejemplo Eagle Claw)."""
        if self.mgr is None:
            return
        known = {e["name"] for e in self.entries()}
        for folder in (app_dir() / "extensions", data_dir() / "extensions"):
            if not folder.is_dir():
                continue
            for sub in folder.iterdir():
                mf = sub / "manifest.json"
                if not mf.is_file():
                    continue
                try:
                    name = json.loads(mf.read_text(encoding="utf-8")).get("name", "")
                except (OSError, ValueError):
                    continue
                if name and name not in known:
                    self.install(str(sub))

    def _report_to_eagle(self, path: str) -> None:
        """Avisa a Eagle Claw de la extension nueva (como hacia tu extension con `management`)."""
        p = Path(path)
        try:
            if p.suffix.lower() == ".zip" and p.is_file():
                import zipfile
                with zipfile.ZipFile(p) as z:
                    data = json.loads(z.read("manifest.json").decode("utf-8-sig"))
            else:
                data = json.loads((p / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError):
            return
        try:
            verdict = self.eagle.report_extension({
                "id": p.name, "name": data.get("name", ""), "version": data.get("version", ""),
                "permissions": data.get("permissions", []),
            })
            if verdict.blocked:
                self.message.emit(f"Eagle Claw advierte sobre esta extension: {verdict.reason}")
        except Exception:  # noqa: BLE001 - Eagle Claw no debe bloquear la instalacion
            pass
