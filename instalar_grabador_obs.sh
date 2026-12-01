#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"

python3 - "$ROOT" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1])
updates = {}


def patch(relative_path, old, new, marker=None):
    path = root / relative_path
    text = updates.get(path)
    if text is None:
        text = path.read_text(encoding="utf-8")
    if new in text or (marker is not None and marker in text):
        updates[path] = text
        return
    count = text.count(old)
    assert count == 1, f"Ancla inesperada en {relative_path}: se encontro {count} veces"
    updates[path] = text.replace(old, new, 1)


patch(
    "browser.py",
    "import os\nfrom pathlib import Path\n",
    "from concurrent.futures import ThreadPoolExecutor\nimport os\nfrom pathlib import Path\n",
)
patch(
    "browser.py",
    "from PyQt6.QtCore import QObject, QStandardPaths, Qt, QTimer, QUrl\n",
    "from PyQt6.QtCore import QObject, QStandardPaths, Qt, QTimer, QUrl, pyqtSignal\n",
)
patch(
    "browser.py",
    "from netproxy import TorProcess, apply_application_proxy\n",
    "from netproxy import TorProcess, apply_application_proxy\nfrom obs_bridge import ObsBridge\n",
)
patch(
    "browser.py",
    '''        if message.startswith("EFLIST:"):
            import json
''',
    '''        if message.startswith("EFOBS:"):
            self.win.handle_obs_recorder_message(self, message[7:])
            return

        if message.startswith("EFLIST:"):
            import json
''',
)
patch(
    "browser.py",
    "class BrowserWindow(QMainWindow):\n    def __init__(self, ctx: AppContext, private: bool = False) -> None:\n",
    "class BrowserWindow(QMainWindow):\n"
    "    obs_result = pyqtSignal(object, object, object)\n\n"
    "    def __init__(self, ctx: AppContext, private: bool = False) -> None:\n",
)
patch(
    "browser.py",
    "        self.private = private\n        self.profile = ctx.new_private_profile() if private else ctx.profile\n",
    "        self.private = private\n"
    "        self._obs_bridge = ObsBridge()\n"
    "        self._obs_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=\"eaglefox-obs\")\n"
    "        self.obs_result.connect(self._deliver_obs_result)\n"
    "        self.profile = ctx.new_private_profile() if private else ctx.profile\n",
)
patch(
    "browser.py",
    '        act("Ctrl+Shift+F", lambda: self.open_local_page("tools", "iptv.html"))\n',
    '        act("Ctrl+Shift+F", lambda: self.open_local_page("tools", "iptv.html"))\n'
    '        act("Ctrl+Shift+Q", lambda: self.open_local_page("tools", "recorder.html"), "Grabador OBS")\n',
)
patch(
    "browser.py",
    '        m.addAction("IPTV (listas M3U)\\tCtrl+Shift+F").triggered.connect(lambda: self.open_local_page("tools", "iptv.html"))\n',
    '        m.addAction("IPTV (listas M3U)\\tCtrl+Shift+F").triggered.connect(lambda: self.open_local_page("tools", "iptv.html"))\n'
    '        m.addAction("Grabador OBS\\tCtrl+Shift+Q").triggered.connect(lambda: self.open_local_page("tools", "recorder.html"))\n',
)
patch(
    "browser.py",
    "    def open_local_page(self, folder: str, page: str) -> None:\n",
    '''    def _is_obs_recorder_page(self, page) -> bool:
        url = page.url()
        port = localsite._servers.get(str(app_dir() / "tools"))
        return bool(
            port
            and url.scheme() == "http"
            and url.host() == "127.0.0.1"
            and url.port() == port
            and url.path() == "/recorder.html"
        )

    def handle_obs_recorder_message(self, page, payload_text: str) -> None:
        if not self._is_obs_recorder_page(page) or len(payload_text) > 8192:
            return
        import json

        try:
            request = json.loads(payload_text)
        except (TypeError, ValueError):
            return
        if not isinstance(request, dict):
            return
        request_id = request.get("id")
        if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
            return
        if len(str(request_id)) > 80:
            return
        action = request.get("action")
        if not isinstance(action, str):
            return
        if action not in {"connect", "disconnect", "start", "stop", "pause", "resume", "status"}:
            self._deliver_obs_result(
                page, request_id, {"ok": False, "error": "Acción de OBS no reconocida."}
            )
            return
        password = request.get("password", "") if action == "connect" else ""
        if not isinstance(password, str) or len(password) > 512:
            self._deliver_obs_result(
                page, request_id, {"ok": False, "error": "La contraseña de OBS no es válida."}
            )
            return
        try:
            future = self._obs_executor.submit(self._obs_bridge.execute, action, password)
        except RuntimeError:
            self._deliver_obs_result(
                page, request_id, {"ok": False, "error": "El control de OBS ya está cerrado."}
            )
            return
        future.add_done_callback(
            lambda result, target=page, rid=request_id: self._emit_obs_result(target, rid, result)
        )

    def _emit_obs_result(self, page, request_id, future) -> None:
        try:
            result = future.result()
        except Exception:
            result = {
                "ok": False,
                "connected": False,
                "error": "Error interno al comunicarse con OBS.",
            }
        try:
            self.obs_result.emit(page, request_id, result)
        except RuntimeError:
            pass

    def _deliver_obs_result(self, page, request_id, result) -> None:
        if not self._is_obs_recorder_page(page):
            return
        import json

        script = "window.efObsResponse&&window.efObsResponse(%s,%s);" % (
            json.dumps(str(request_id)),
            json.dumps(result, ensure_ascii=False),
        )
        try:
            page.runJavaScript(script)
        except RuntimeError:
            pass

    def open_local_page(self, folder: str, page: str) -> None:
''',
    marker="    def _is_obs_recorder_page(self, page) -> bool:",
)
patch(
    "browser.py",
    '''        if not self._is_obs_recorder_page(page):
            return
        import json

        try:
            request = json.loads(payload_text)
''',
    '''        if not self._is_obs_recorder_page(page) or len(payload_text) > 8192:
            return
        import json

        try:
            request = json.loads(payload_text)
''',
)
patch(
    "browser.py",
    '''        action = request.get("action")
        if action not in {"connect", "disconnect", "start", "stop", "pause", "resume", "status"}:
''',
    '''        action = request.get("action")
        if not isinstance(action, str):
            return
        if action not in {"connect", "disconnect", "start", "stop", "pause", "resume", "status"}:
''',
)
patch(
    "browser.py",
    '"Accion de OBS no reconocida."',
    '"Acción de OBS no reconocida."',
)
patch(
    "browser.py",
    '"La contraseña de OBS no es valida."',
    '"La contraseña de OBS no es válida."',
)
patch(
    "browser.py",
    '"El control de OBS ya esta cerrado."',
    '"El control de OBS ya está cerrado."',
)
patch(
    "browser.py",
    "        if self.terminal_dock:\n            self.terminal_dock.shutdown()\n",
    "        if self.terminal_dock:\n            self.terminal_dock.shutdown()\n"
    "        self._obs_executor.submit(self._obs_bridge.disconnect)\n"
    "        self._obs_executor.shutdown(wait=False)\n",
)
patch(
    "requirements.txt",
    "PyQt6-WebEngine>=6.10\n",
    "PyQt6-WebEngine>=6.10\nobsws-python\n",
)
patch(
    "build_deb.sh",
    'SRC_FILES="main.py browser.py eagleclaw.py interceptor.py addons.py netproxy.py pages.py settings_dialog.py store.py theme.py icons.py util.py widgets.py"',
    'SRC_FILES="main.py browser.py obs_bridge.py eagleclaw.py interceptor.py addons.py netproxy.py pages.py settings_dialog.py store.py theme.py icons.py util.py widgets.py"',
)
patch(
    "build_deb.sh",
    '    --paths "$PWD" \\\n',
    '    --paths "$PWD" \\\n'
    '    --hidden-import=obsws_python --hidden-import=websocket \\\n',
)

browser_path = root / "browser.py"
browser_text = updates.get(browser_path, browser_path.read_text(encoding="utf-8"))
recorder_marker = "    def _is_obs_recorder_page(self, page) -> bool:\n"
marker_count = browser_text.count(recorder_marker)
if marker_count == 2:
    first = browser_text.index(recorder_marker)
    second = browser_text.index(recorder_marker, first + len(recorder_marker))
    duplicate_block = browser_text[first:second]
    assert browser_text.count(duplicate_block) == 1
    browser_text = browser_text.replace(duplicate_block, "", 1)
elif marker_count != 1:
    raise AssertionError(f"Se esperaba una integración del grabador; se encontraron {marker_count}")
updates[browser_path] = browser_text

required_assets = (
    "obs_bridge.py",
    "tools/recorder.html",
    "tests/test_obs_bridge.py",
)
for asset in required_assets:
    assert (root / asset).is_file(), f"Falta el archivo requerido: {asset}"

for path, text in updates.items():
    path.write_text(text, encoding="utf-8")

print("Grabador OBS integrado. Atajo: Ctrl+Shift+Q.")
PY
