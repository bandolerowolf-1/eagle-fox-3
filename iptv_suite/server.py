from __future__ import annotations
import base64, json, re, ssl, threading, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .merger import IPTVMerger
from . import kodi_remote

PORT = 41990
_SERVER_STARTED = False
_LOCK = threading.Lock()
_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE
DEFAULT_UA = "VLC/3.0.20 LibVLC/3.0.20"

def _data_dir() -> Path:
    return Path.home() / ".local" / "share" / "EagleFox2" / "iptv_suite"

def _b64e(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode("utf-8")).decode("ascii").rstrip("=")

def _b64d(s: str) -> str:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii")).decode("utf-8", errors="replace")

def _proxy_link(target: str) -> str:
    return f"/api/proxy?b={_b64e(target)}"

class _IPTVHandler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Cache-Control", "no-store")

    def _send_json(self, code: int, obj: dict | list) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception:
            payload = {}

        merger = IPTVMerger(_data_dir())

        if parsed.path == "/api/merge/add_playlist":
            return self._send_json(200, merger.add_playlist(payload.get("name", ""), payload.get("source", "")))
        if parsed.path == "/api/merge/remove_playlist":
            return self._send_json(200, merger.remove_playlist(payload.get("id", "")))
        if parsed.path == "/api/merge/add_epg":
            return self._send_json(200, merger.add_epg(payload.get("name", ""), payload.get("source", "")))
        if parsed.path == "/api/rc/state":
            kodi_remote.update_state(payload)
            return self._send_json(200, {"ok": True})
        if parsed.path == "/api/merge/rebuild":
            res = merger.rebuild_all()
            merger.rebuild_epg()
            return self._send_json(200, res)
        if parsed.path.startswith("/rc/"):
            return self._forward_rc("POST", body)
        self.send_error(404)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        merger = IPTVMerger(_data_dir())

        if parsed.path in ("/", "/index.html"):
            ui_file = Path(__file__).parent / "ui.html"
            if not ui_file.is_file():
                return self.send_error(404, "Falta ui.html")
            html = ui_file.read_bytes()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if parsed.path == "/hls.min.js":
            hls_file = Path(__file__).resolve().parent.parent / "tools" / "hls.min.js"
            if hls_file.is_file():
                js = hls_file.read_bytes()
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(js)))
                self.end_headers()
                self.wfile.write(js)
                return

        if parsed.path == "/api/rc/start":
            kodi_remote.update_channels(merger.get_channels())
            return self._send_json(200, kodi_remote.start_remote())
        if parsed.path == "/api/rc/stop":
            return self._send_json(200, kodi_remote.stop_remote())
        if parsed.path == "/api/rc/poll":
            after = int((qs.get("after") or ["0"])[0])
            cmds, last = kodi_remote.poll_cmds(after)
            return self._send_json(200, {"ok": True, "cmds": cmds, "last": last})
        if parsed.path == "/rc.js":
            js = (Path(__file__).parent / "rc.js").read_bytes()
            self.send_response(200); self._cors(); self.send_header("Content-Type", "application/javascript"); self.send_header("Content-Length", str(len(js))); self.end_headers(); self.wfile.write(js); return
        if parsed.path == "/api/state":
            sources = merger.load_sources()
            return self._send_json(200, {
                "ok": True,
                "playlists": sources.get("playlists", []),
                "epgs": sources.get("epgs", []),
                "channels": merger.get_channels(),
                "epg": merger.get_epg(),
            })

        if parsed.path == "/merged.m3u":
            data = merger.merged_m3u.read_bytes() if merger.merged_m3u.is_file() else b"#EXTM3U\n"
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/x-mpegURL; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path.startswith("/rc/"):
            return self._forward_rc("GET", None)

        if parsed.path == "/api/proxy":
            target = _b64d((qs.get("b") or [""])[0])
            if not target.startswith(("http://", "https://")):
                return self.send_error(400, "URL invalida")
            return self._handle_proxy(target)

        self.send_error(404)

    def _forward_rc(self, method: str, body: bytes | None) -> None:
        try:
            import tvremote
            tvremote.start()
        except Exception:
            pass
        sub = self.path[3:]
        req = urllib.request.Request(f"http://127.0.0.1:38999{sub}", data=body, method=method)
        req.add_header("Origin", "http://127.0.0.1:38999")
        if "Content-Type" in self.headers:
            req.add_header("Content-Type", self.headers["Content-Type"])
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                self._send_json(resp.status, json.loads(resp.read().decode("utf-8")))
        except Exception as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})

    def _open_stream(self, target: str):
        parsed_t = urllib.parse.urlsplit(target)
        origin = f"{parsed_t.scheme}://{parsed_t.netloc}/"
        ua_chrome = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
        attempts = [
            {"User-Agent": ua_chrome, "Accept": "*/*", "Referer": origin, "Origin": origin.rstrip("/")},
            {"User-Agent": "VLC/3.0.20 LibVLC/3.0.20", "Accept": "*/*"},
            {"User-Agent": "Lavf/60.16.100", "Accept": "*/*"},
        ]
        last_err = None
        for hdrs in attempts:
            try:
                req = urllib.request.Request(target, headers=hdrs)
                return urllib.request.urlopen(req, timeout=15, context=_SSL_CTX)
            except Exception as e:
                last_err = e
        raise last_err

    def _handle_proxy(self, target: str) -> None:
        try:
            with self._open_stream(target) as resp:
                f_url = resp.geturl()
                ctype = resp.headers.get("Content-Type", "application/octet-stream").lower()
                if ".m3u" in f_url.lower() or "mpegurl" in ctype or "text/plain" in ctype:
                    raw = resp.read(3 * 1024 * 1024).decode("utf-8", errors="replace")
                    if "#EXTM3U" in raw:
                        lines = []
                        for line in raw.splitlines():
                            s = line.strip()
                            if not s:
                                lines.append(line)
                            elif s.startswith("#"):
                                lines.append(re.sub(
                                    r'URI="([^"]+)"',
                                    lambda m: f'URI="{_proxy_link(urllib.parse.urljoin(f_url, m.group(1)))}"',
                                    line
                                ))
                            else:
                                lines.append(_proxy_link(urllib.parse.urljoin(f_url, s)))
                        body = "\n".join(lines).encode("utf-8")
                        self.send_response(resp.status)
                        self._cors()
                        self.send_header("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return

                self.send_response(resp.status)
                self._cors()
                self.send_header("Content-Type", ctype)
                self.end_headers()
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except Exception as exc:
            msg = str(exc).encode("utf-8", errors="replace")
            self.send_response(502)
            self._cors()
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

def ensure_server() -> int:
    global _SERVER_STARTED
    with _LOCK:
        if not _SERVER_STARTED:
            srv = ThreadingHTTPServer(("127.0.0.1", PORT), _IPTVHandler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            _SERVER_STARTED = True
    return PORT

def get_ui_url() -> str:
    port = ensure_server()
    return f"http://127.0.0.1:{port}/index.html"
