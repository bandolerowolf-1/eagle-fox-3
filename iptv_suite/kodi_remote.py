from __future__ import annotations
import base64, errno, json, shutil, socket, struct, subprocess, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RC_USER = "kodi"
RC_PASS = "1"
DEFAULT_PORT = 8080
TCP_PORT = 9090
EVENT_PORT = 9777

_LOCK = threading.Lock()
_RUNNING = False
_SERVER: ThreadingHTTPServer | None = None
_TCP_SOCK: socket.socket | None = None
_UDP_SOCK: socket.socket | None = None
_AVAHI_PROC: subprocess.Popen | None = None
_SEQ = 0
_CMDS: list[dict] = []

_STATE = {"title": "EAGLE FOX IPTV", "channel_no": 1, "volume": 100, "muted": False, "paused": False, "playing": False}
_CHANNELS: list[dict] = []

def get_local_ips() -> list[str]:
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    return sorted(ips) or ["127.0.0.1"]

def push_cmd(action: str, value=None) -> None:
    global _SEQ
    with _LOCK:
        _SEQ += 1
        _CMDS.append({"seq": _SEQ, "act": action, "val": value})
        if len(_CMDS) > 80:
            del _CMDS[:-40]

def poll_cmds(after: int) -> tuple[list[dict], int]:
    with _LOCK:
        return [c for c in _CMDS if c["seq"] > after], _SEQ

def update_state(data: dict) -> None:
    with _LOCK:
        _STATE.update(data)

def update_channels(channels: list[dict]) -> None:
    with _LOCK:
        _CHANNELS.clear()
        _CHANNELS.extend(channels[:500])

def _only(obj: dict, props) -> dict:
    return {k: obj[k] for k in props if k in obj} if isinstance(props, list) else obj

def _handle_rpc_call(call: dict) -> dict:
    rpc_id = call.get("id", 1)
    method = str(call.get("method", ""))
    params = call.get("params") or {}

    if method == "JSONRPC.Ping":
        res = "pong"
    elif method == "JSONRPC.Version":
        res = {"version": {"major": 13, "minor": 0, "patch": 0}}
    elif method == "JSONRPC.Introspect":
        res = {"methods": {}, "notifications": {}, "types": {}}
    elif method == "Application.GetProperties":
        with _LOCK:
            full = {"volume": _STATE["volume"], "muted": bool(_STATE["muted"]), "name": "Eagle Fox IPTV", "version": {"major": 19, "minor": 0, "revision": "", "tag": "stable"}}
        res = _only(full, params.get("properties"))
    elif method == "Application.SetVolume":
        v = params.get("volume", 100)
        if v == "increment": push_cmd("volup")
        elif v == "decrement": push_cmd("voldn")
        else: push_cmd("vol", v)
        with _LOCK: res = _STATE["volume"]
    elif method == "Application.SetMute":
        push_cmd("mute")
        with _LOCK: res = not _STATE["muted"]
    elif method.startswith("Input."):
        sub = method[6:]
        inp = {"Up": "chdn", "Down": "chup", "Left": "voldn", "Right": "volup", "Select": "pp", "Back": "last", "Home": "stop"}
        if sub == "ButtonEvent":
            b = str(params.get("button", "")).lower()
            bm = {"up": "chdn", "down": "chup", "left": "voldn", "right": "volup", "select": "pp", "enter": "pp", "back": "last"}
            if b in bm: push_cmd(bm[b])
            return {"id": rpc_id, "jsonrpc": "2.0", "result": "OK"}
        if sub in inp:
            push_cmd(inp[sub])
        elif sub == "ExecuteAction":
            act = str(params.get("action", "")).lower()
            m = {"up": "chdn", "channelup": "chup", "down": "chup", "channeldown": "chdn", "left": "voldn", "volumedown": "voldn", "right": "volup", "volumeup": "volup", "mute": "mute", "pause": "pp", "playpause": "pp", "stop": "stop", "fullscreen": "fs", "togglefullscreen": "fs"}
            if act in m: push_cmd(m[act])
            elif act.startswith("number") and act[6:].isdigit(): push_cmd("goto", int(act[6:]))
        res = "OK"
    elif method == "Player.GetActivePlayers":
        with _LOCK: res = [{"playerid": 1, "playertype": "internal", "type": "video"}] if _STATE["playing"] else []
    elif method == "Player.GetProperties":
        zero = {"hours": 0, "minutes": 0, "seconds": 0, "milliseconds": 0}
        with _LOCK:
            full = {"speed": 0 if _STATE["paused"] else 1, "percentage": 0.0, "time": zero, "totaltime": dict(zero), "position": _STATE["channel_no"], "repeat": "off", "shuffled": False, "canseek": False, "playlistid": 1, "type": "video", "partymode": False}
        res = _only(full, params.get("properties"))
    elif method == "Player.GetItem":
        with _LOCK:
            t = _STATE["title"] if _STATE["playing"] else ""
            res = {"item": {"label": t, "title": t, "type": "unknown"}}
    elif method == "Player.PlayPause":
        push_cmd("pp")
        with _LOCK: res = {"speed": 1 if _STATE["paused"] else 0}
    elif method == "Player.Stop":
        push_cmd("stop"); res = "OK"
    elif method == "Player.GoTo":
        to = params.get("to")
        if to == "next": push_cmd("chup")
        elif to == "previous": push_cmd("chdn")
        elif isinstance(to, int): push_cmd("goto", to + 1)
        res = "OK"
    elif method == "Player.Open":
        item = params.get("item") or {}
        if item.get("channelid") is not None: push_cmd("goto", int(item["channelid"]))
        res = "OK"
    elif method == "GUI.ShowNotification":
        res = "OK"
    elif method == "GUI.GetProperties":
        res = _only({"currentwindow": {"id": 10000, "label": "Home"}, "fullscreen": False}, params.get("properties"))
    elif method == "System.GetProperties":
        res = _only({"canshutdown": False, "canreboot": False, "cansuspend": False, "canhibernate": False}, params.get("properties"))
    elif method in ("XBMC.GetInfoLabels", "XBMC.GetInfoBooleans"):
        labels = params.get("labels") or params.get("booleans") or []
        if method == "XBMC.GetInfoBooleans":
            res = {str(k): False for k in labels}
        else:
            with _LOCK: t = _STATE["title"] if _STATE["playing"] else ""
            known = {"System.BuildVersion": "19.0", "System.FriendlyName": "Eagle Fox IPTV", "Player.Title": t}
            res = {str(k): known.get(str(k), "") for k in labels}
    elif method == "Settings.GetSettingValue":
        known = {
            "services.esenabled": True, "services.esport": EVENT_PORT,
            "services.esportrange": 10, "services.esallinterfaces": True,
            "services.esinitialdelay": 750, "services.escontinuousdelay": 25,
            "services.webserver": True, "services.webserverport": DEFAULT_PORT,
            "services.webserverusername": RC_USER, "services.webserverauthentication": True,
            "services.zeroconf": True,
        }
        print("Settings.Get:", params, flush=True)
        res = {"value": known.get(str(params.get("setting", "")), False)}
    elif method == "Settings.SetSettingValue":
        res = True
    elif method == "JSONRPC.SetConfiguration":
        res = {"notifications": params.get("notifications", {})}
    elif method == "JSONRPC.GetConfiguration":
        res = {"notifications": {}}
    elif method == "Files.GetSources":
        res = {"sources": [], "limits": {"start": 0, "end": 0, "total": 0}}
    elif method.startswith(("VideoLibrary.Get", "AudioLibrary.Get")):
        res = {method.split(".")[1][3:].lower(): [], "limits": {"start": 0, "end": 0, "total": 0}}
    elif method == "PVR.GetChannelGroups":
        res = {"channelgroups": [{"channelgroupid": 1, "label": "Todos los canales"}], "limits": {"start": 0, "end": 1, "total": 1}}
    elif method == "PVR.GetChannels":
        with _LOCK:
            chans = [{"channelid": c["chno"], "channelnumber": c["chno"], "label": c["name"], "thumbnail": c.get("logo", "")} for c in _CHANNELS]
        res = {"channels": chans, "limits": {"start": 0, "end": len(chans), "total": len(chans)}}
    else:
        print("RPC no soportado:", method, params, flush=True)
        return {"id": rpc_id, "jsonrpc": "2.0", "error": {"code": -32601, "message": "Method not found."}}
    return {"id": rpc_id, "jsonrpc": "2.0", "result": res}

def _start_udp_9777() -> None:
    global _UDP_SOCK
    btn_map = {
        "up": "chdn", "down": "chup", "left": "voldn", "right": "volup",
        "select": "pp", "enter": "pp", "return": "pp", "back": "last", "escape": "last",
        "volume_up": "volup", "volumeplus": "volup", "volume_down": "voldn", "volumeminus": "voldn",
        "mute": "mute", "play": "pp", "pause": "pp", "playpause": "pp", "stop": "stop",
        "fullscreen": "fs", "channelup": "chup", "pageup": "chup", "channeldown": "chdn", "pagedown": "chdn",
    }
    try:
        u = _dual_socket(socket.SOCK_DGRAM, EVENT_PORT)
        _UDP_SOCK = u
        def _loop():
            while _RUNNING and _UDP_SOCK:
                try:
                    data, _addr = u.recvfrom(2048)
                except OSError:
                    break
                try:
                    print("UDP9777", _addr, len(data), data[:12], flush=True)
                    if len(data) < 32 or data[:4] != b"XBMC":
                        continue
                    ptype = struct.unpack(">H", data[6:8])[0]
                    size = struct.unpack(">H", data[16:18])[0]
                    payload = data[32:32 + size]
                    if ptype == 0x03 and len(payload) >= 6:      # BUTTON
                        code, flags, _amt = struct.unpack(">HHH", payload[:6])
                        if not (flags & 0x02):                   # solo "down"
                            continue
                        parts = payload[6:].split(b"\0")
                        button = (parts[1].decode("latin-1") if len(parts) > 1 else "").lower()
                        if button in btn_map:
                            push_cmd(btn_map[button])
                    elif ptype == 0x0A and payload:              # ACTION
                        msg = payload[1:].split(b"\0")[0].decode("utf-8", "replace").lower().split(":")[-1]
                        if msg in btn_map:
                            push_cmd(btn_map[msg])
                except Exception:
                    continue
        threading.Thread(target=_loop, daemon=True).start()
    except Exception:
        pass

def _tcp_client_loop(conn: socket.socket) -> None:
    buf = ""
    try:
        while _RUNNING:
            chunk = conn.recv(4096)
            if not chunk: break
            buf += chunk.decode("utf-8", errors="ignore")
            while buf.strip():
                try:
                    obj, idx = json.JSONDecoder().raw_decode(buf.lstrip())
                    buf = buf.lstrip()[idx:].lstrip()
                    resp = [_handle_rpc_call(c) for c in obj] if isinstance(obj, list) else _handle_rpc_call(obj)
                    conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
                except json.JSONDecodeError:
                    break
    except Exception:
        pass
    finally:
        try: conn.close()
        except Exception: pass

def _start_tcp_9090() -> None:
    global _TCP_SOCK
    try:
        s = _dual_socket(socket.SOCK_STREAM, TCP_PORT)
        s.listen(8)
        _TCP_SOCK = s
        def _accept():
            while _RUNNING and _TCP_SOCK:
                try:
                    c, _ = s.accept()
                    threading.Thread(target=_tcp_client_loop, args=(c,), daemon=True).start()
                except Exception:
                    break
        threading.Thread(target=_accept, daemon=True).start()
    except Exception:
        pass

def _dual_socket(kind, port):
    s = None
    try:
        s = socket.socket(socket.AF_INET6, kind)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        s.bind(("::", port))
        return s
    except OSError:
        if s:
            try: s.close()
            except Exception: pass
        s = socket.socket(socket.AF_INET, kind)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", port))
        return s

class _ReusableHTTPServer4(ThreadingHTTPServer):
    allow_reuse_address = True

class _ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    address_family = socket.AF_INET6
    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except Exception:
            pass
        super().server_bind()

class _KodiRPCHandler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None: pass
    def _check_auth(self) -> bool:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Basic "): return False
        try:
            u, p = base64.b64decode(auth[6:].strip()).decode("utf-8", errors="ignore").split(":", 1)
            return u == RC_USER and p == RC_PASS
        except Exception:
            return False
    def _send_json(self, obj) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def do_OPTIONS(self) -> None:
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.end_headers()
    def do_GET(self) -> None:
        if not self._check_auth():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Kodi"')
            self.end_headers()
            return
        from urllib.parse import parse_qs, urlparse
        qs = parse_qs(urlparse(self.path).query)
        if "request" in qs:
            try:
                data = json.loads(qs["request"])
                return self._send_json([_handle_rpc_call(c) for c in data] if isinstance(data, list) else _handle_rpc_call(data))
            except Exception:
                pass
        self._send_json({"jsonrpc": "2.0", "result": "OK"})
    def do_POST(self) -> None:
        if not self._check_auth():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Kodi"')
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length) if length > 0 else b"{}"
        try: data = json.loads(body.decode("utf-8"))
        except Exception: return self._send_json({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        self._send_json([_handle_rpc_call(c) for c in data] if isinstance(data, list) else _handle_rpc_call(data))

def start_remote() -> dict:
    global _RUNNING, _SERVER, _AVAHI_PROC
    with _LOCK:
        if _RUNNING and _SERVER is not None:
            return {"ok": True, "running": True, "ips": get_local_ips(), "port": DEFAULT_PORT, "user": RC_USER, "pass": RC_PASS}
        try:
            try:
                srv = _ReusableHTTPServer(("::", DEFAULT_PORT), _KodiRPCHandler)
            except OSError as e6:
                if e6.errno == errno.EADDRINUSE:
                    raise
                srv = _ReusableHTTPServer4(("0.0.0.0", DEFAULT_PORT), _KodiRPCHandler)
        except OSError as e:
            return {"ok": False, "error": f"Puerto {DEFAULT_PORT} ocupado: {e}"}
        _SERVER = srv
        _RUNNING = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        _start_tcp_9090()
        _start_udp_9777()
        avahi = shutil.which("avahi-publish-service")
        if avahi:
            try:
                _AVAHI_PROC = subprocess.Popen([avahi, "EAGLE-FOX-IPTV", "_xbmc-jsonrpc-h._tcp", str(DEFAULT_PORT), "txtvers=1", "uuid=eaglefox-iptv-01"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        return {"ok": True, "running": True, "ips": get_local_ips(), "port": DEFAULT_PORT, "user": RC_USER, "pass": RC_PASS}

def stop_remote() -> dict:
    global _RUNNING, _SERVER, _TCP_SOCK, _UDP_SOCK, _AVAHI_PROC
    with _LOCK:
        _RUNNING = False
        srv, tcp, udp, av = _SERVER, _TCP_SOCK, _UDP_SOCK, _AVAHI_PROC
        _SERVER = _TCP_SOCK = _UDP_SOCK = _AVAHI_PROC = None
    if srv:
        def _down():
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        threading.Thread(target=_down, daemon=True).start()
    for sk in (tcp, udp):
        try:
            if sk: sk.close()
        except Exception:
            pass
    try:
        if av: av.terminate()
    except Exception:
        pass
    return {"ok": True, "running": False}
