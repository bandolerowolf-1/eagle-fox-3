import json, os, struct, glob
from pathlib import Path
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

CONFIG_PATH = Path.home() / ".eaglefox/gamepad.json"
EVENT_FMT = "IhBB"
EVENT_SIZE = struct.calcsize(EVENT_FMT)

# Mapa respaldo mientras no se calibre
DEFAULT_BINDINGS = {
    "btn:0": "B", "btn:1": "A", "btn:2": "Y", "btn:3": "X",
    "btn:4": "L", "btn:5": "R", "btn:6": "L2", "btn:7": "R2",
    "btn:8": "SELECT", "btn:9": "START",
    "axis:0:-": "LEFT", "axis:0:+": "RIGHT",
    "axis:1:-": "UP", "axis:1:+": "DOWN",
    "axis:6:-": "LEFT", "axis:6:+": "RIGHT",
    "axis:7:-": "UP", "axis:7:+": "DOWN",
}


def load_bindings() -> dict[str, str]:
    if CONFIG_PATH.is_file():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data:
                return data
        except Exception:
            pass
    return dict(DEFAULT_BINDINGS)


def save_bindings(bindings: dict[str, str]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(bindings, indent=2), encoding="utf-8")


class GamepadReader(QObject):
    # Compatibilidad: se emite para CUALQUIER mando (lo usan los menus).
    button_changed = pyqtSignal(str, bool)
    # Nuevo: (jugador 0-based, boton, pulsado). El primer mando conectado es el
    # jugador 0, el segundo el jugador 1. Lo usan las ventanas de juego.
    player_button = pyqtSignal(int, str, bool)
    raw_input = pyqtSignal(str)  # emite "btn:N" o "axis:N:+" para el asistente de mapeo
    combo_quit = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._fds: dict[str, int] = {}
        self._players: dict[str, int] = {}          # ruta del mando -> jugador
        self._held: dict[int, set[str]] = {}        # botones pulsados, por jugador
        self._axes: dict[tuple[str, int], str | None] = {}
        self.bindings: dict[str, str] = load_bindings()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(8)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()

        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(1500)
        self._scan_timer.timeout.connect(self._scan_devices)
        self._scan_timer.start()
        self._scan_devices()

    def reload_bindings(self) -> None:
        self.bindings = load_bindings()
        self._held.clear()

    @property
    def connected_devices(self) -> list[str]:
        return sorted(self._fds.keys())

    @property
    def player_devices(self) -> dict[int, str]:
        """jugador -> ruta del mando (para mostrar en pantalla quien es quien)."""
        return {p: path for path, p in sorted(self._players.items(), key=lambda kv: kv[1])}

    def _free_player(self) -> int:
        used = set(self._players.values())
        n = 0
        while n in used:
            n += 1
        return n

    def _scan_devices(self) -> None:
        found = set(glob.glob("/dev/input/js*"))
        for path in sorted(found):
            if path not in self._fds:
                try:
                    self._fds[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    self._players[path] = self._free_player()
                except OSError:
                    pass
        for path in list(self._fds.keys()):
            if path not in found:
                self._close_dev(path)

    def _close_dev(self, path: str) -> None:
        player = self._players.pop(path, None)
        fd = self._fds.pop(path, None)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        for key in [k for k in self._axes if k[0] == path]:
            del self._axes[key]
        # al desconectar, se sueltan sus botones para que no queden "pegados"
        if player is not None:
            for name in sorted(self._held.get(player, set())):
                self._emit_btn(player, name, False)

    def _emit_btn(self, player: int, name: str, pressed: bool) -> None:
        held = self._held.setdefault(player, set())
        if pressed:
            if name not in held:
                held.add(name)
                self.button_changed.emit(name, True)
                self.player_button.emit(player, name, True)
                if "SELECT" in held and "START" in held:
                    self.combo_quit.emit()
        else:
            if name in held:
                held.discard(name)
                self.button_changed.emit(name, False)
                self.player_button.emit(player, name, False)

    def _poll(self) -> None:
        for path, fd in list(self._fds.items()):
            player = self._players.get(path, 0)
            while True:
                try:
                    data = os.read(fd, EVENT_SIZE)
                except BlockingIOError:
                    break
                except OSError:
                    self._close_dev(path)
                    break
                if len(data) < EVENT_SIZE:
                    break
                _ts, val, etype, num = struct.unpack(EVENT_FMT, data)
                if etype & 0x80:
                    continue  # ignora estado inicial al conectar
                if etype == 1:
                    code = f"btn:{num}"
                    if val:
                        self.raw_input.emit(code)
                    name = self.bindings.get(code)
                    if name:
                        self._emit_btn(player, name, bool(val))
                elif etype == 2:
                    self._handle_axis(path, player, num, val)

    def _handle_axis(self, path: str, player: int, num: int, val: int) -> None:
        key = (path, num)
        prev_code = self._axes.get(key)
        dead = 16000
        curr_code = None
        if val < -dead:
            curr_code = f"axis:{num}:-"
        elif val > dead:
            curr_code = f"axis:{num}:+"

        if curr_code != prev_code:
            if prev_code:
                old_name = self.bindings.get(prev_code)
                if old_name:
                    self._emit_btn(player, old_name, False)
            if curr_code:
                self.raw_input.emit(curr_code)
                new_name = self.bindings.get(curr_code)
                if new_name:
                    self._emit_btn(player, new_name, True)
            self._axes[key] = curr_code

    def close(self) -> None:
        self._poll_timer.stop()
        self._scan_timer.stop()
        for path in list(self._fds.keys()):
            self._close_dev(path)
