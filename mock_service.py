"""Servicio Eagle Claw de PRUEBA (reemplaza a tu antivirus real mientras desarrollas).

    python mock_service.py

Escucha en 127.0.0.1:47831 con el protocolo descrito en eagleclaw.py.
- Bloquea cualquier URL cuyo host contenga "malware" o termine en "evil.test".
- Bloquea descargas cuyo nombre contenga "virus".
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

PORT = 47831


class Handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/v1/status":
            self._send({"ok": True})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send({"error": "bad json"}, 400)
        if self.path == "/v1/check-url":
            host = (urlparse(data.get("url", "")).hostname or "").lower()
            if "malware" in host or host.endswith("evil.test"):
                return self._send({"blocked": True, "reason": "Sitio malicioso (prueba)"})
            return self._send({"blocked": False})
        if self.path == "/v1/download":
            if "virus" in data.get("filename", "").lower():
                return self._send({"blocked": True, "reason": "Archivo infectado (prueba)"})
            return self._send({"blocked": False})
        if self.path == "/v1/extension":
            return self._send({"blocked": False})
        self._send({"error": "not found"}, 404)

    def log_message(self, fmt, *args):
        print("[mock Eagle Claw]", fmt % args)


if __name__ == "__main__":
    print(f"Eagle Claw (mock) escuchando en http://127.0.0.1:{PORT}")
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
