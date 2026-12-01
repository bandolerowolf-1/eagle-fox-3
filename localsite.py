"""Servidor local (127.0.0.1) para herramientas internas y Control Remoto (/rc/)."""
from __future__ import annotations
import functools, json, threading, urllib.request, zlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

_servers: dict[str, int] = {}

class _Quiet(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript"}

    def end_headers(self):
        if not any(b"cache-control" in h.lower() for h in getattr(self, "_headers_buffer", [])):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a) -> None:
        pass

    def _send_json(self, code: int, payload: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


    def do_POST(self) -> None:
        self.send_error(404)

    def do_GET(self) -> None:
        return super().do_GET()

def serve(directory) -> int:
    key = str(directory)
    if key in _servers:
        return _servers[key]
    handler = functools.partial(_Quiet, directory=key)
    pref = 41000 + zlib.crc32(key.encode()) % 1000
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", pref), handler)
    except OSError:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _servers[key] = srv.server_address[1]
    return _servers[key]
