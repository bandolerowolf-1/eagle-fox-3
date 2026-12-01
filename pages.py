"""Paginas internas (nueva pestana y aviso de sitio bloqueado).

Los colores salen de theme.C, asi que si cambias la paleta aqui tambien cambia.
Funciona con el theme.py viejo y con el nuevo (las claves que falten tienen valor por defecto).
"""
from __future__ import annotations

import base64
import html
import json
from string import Template
from urllib.parse import quote, urlparse

from theme import C
from util import app_dir


def _rgb(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return f"{int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)}"


def _palette() -> dict[str, str]:
    p = dict(C)
    p.setdefault("tabstrip", p["bg"])
    p.setdefault("omnibox", p["surface2"])
    p["red_rgb"] = _rgb(p["red"])
    p["cyan_rgb"] = _rgb(p["cyan"])
    return p


_BASE_CSS = """
:root { --bg:$bg; --surface:$surface; --surface2:$surface2; --surface3:$surface3; --border:$border;
        --text:$text; --muted:$muted; --red:$red; --cyan:$cyan; --omnibox:$omnibox; }
* { box-sizing: border-box; }
html { color-scheme: dark; }
body { margin:0; min-height:100vh; background:
        radial-gradient(900px 500px at 15% -10%, rgba($red_rgb,.16), transparent 60%),
        radial-gradient(900px 500px at 90% 110%, rgba($cyan_rgb,.14), transparent 60%), var(--bg);
      color:var(--text); font-family: "Segoe UI","Inter","Noto Sans",sans-serif;
      display:flex; flex-direction:column; align-items:center; justify-content:center; }
@media (prefers-reduced-motion: reduce) { * { transition:none !important; } }
"""


def _logo_b64() -> str:
    # primero el de 256 px: se ve nitido en pantallas HiDPI
    for name in ("eagle-fox-256.png", "eagle-fox.png"):
        p = app_dir() / name
        if p.exists():
            return base64.b64encode(p.read_bytes()).decode()
    return ""


def _safe_http(url: str) -> bool:
    return urlparse(url).scheme in ("http", "https")


def newtab_html(engine_template: str, tiles: list[tuple[str, str]], blocked_total: int, mode_label: str) -> str:
    tiles = [t for t in (tiles or []) if _safe_http(t[1])] or [
        ("YouTube", "https://www.youtube.com"),
        ("Wikipedia", "https://www.wikipedia.org"),
        ("GitHub", "https://github.com"),
        ("DuckDuckGo", "https://duckduckgo.com"),
    ]
    tiles_html = "".join(
        f'<a class="tile" href="{html.escape(u, quote=True)}"><span class="dot c{i % 2}">'
        f'{html.escape((t[:1] or "?").upper())}</span><span class="tn">{html.escape(t)}</span></a>'
        for i, (t, u) in enumerate(tiles[:8])
    )
    # json dentro de <script>: evita que "</script>" en la plantilla rompa la pagina
    engine_js = json.dumps(engine_template).replace("</", "<\\/")
    tpl = Template(
        """<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Nueva pestaña</title>
<link rel="icon" href="data:image/png;base64,$logo"><style>"""
        + _BASE_CSS
        + """
.logo { width:96px; height:96px; border-radius:24px; object-fit:cover;
        box-shadow:0 0 36px rgba($red_rgb,.35), 0 0 64px rgba($cyan_rgb,.22); border:1px solid var(--border); }
h1 { margin:18px 0 2px; font-size:28px; letter-spacing:6px; font-weight:800;
     background:linear-gradient(90deg,var(--red),var(--cyan)); -webkit-background-clip:text; background-clip:text; color:transparent; }
.clock { color:var(--muted); margin-bottom:26px; font-size:15px; }
form { width:min(640px,88vw); position:relative; }
form svg { position:absolute; left:20px; top:50%; transform:translateY(-50%); width:18px; height:18px;
           stroke:var(--muted); fill:none; stroke-width:2; stroke-linecap:round; }
input { width:100%; padding:14px 22px 14px 50px; font-size:16px; color:var(--text); background:var(--omnibox);
        border:1px solid transparent; border-radius:30px; outline:none; transition:.15s; }
input:hover { border-color:var(--border); }
input:focus { border-color:var(--cyan); background:var(--bg); box-shadow:0 0 0 3px rgba($cyan_rgb,.15); }
.tiles { display:flex; gap:10px; margin-top:34px; flex-wrap:wrap; justify-content:center; max-width:760px; }
.tile { width:96px; display:flex; flex-direction:column; align-items:center; gap:8px; padding:14px 6px;
        border-radius:14px; text-decoration:none; color:var(--text); font-size:12px; transition:.15s; }
.tile:hover { background:rgba(255,255,255,.07); }
.tile:focus-visible { outline:2px solid var(--cyan); }
.tn { max-width:88px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.dot { width:46px; height:46px; border-radius:50%; display:flex; align-items:center; justify-content:center;
       font-weight:700; font-size:19px; background:var(--surface2); border:1px solid var(--border); }
.dot.c0 { color:var(--cyan); } .dot.c1 { color:var(--red); }
.stats { position:fixed; bottom:18px; display:flex; gap:10px; align-items:center; color:var(--muted); font-size:13px; }
.stats b { color:var(--cyan); font-size:15px; }
.pill { padding:3px 10px; border-radius:12px; border:1px solid var(--border); background:var(--surface); }

</style></head><body>
<img class="logo" src="data:image/png;base64,$logo" alt="EAGLE FOX">
<h1>EAGLE FOX</h1>
<div class="clock" id="clock"></div>
<form id="f"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
<input id="q" autofocus autocomplete="off" placeholder="Busca o escribe una dirección"></form>

<div class="tiles">$tiles</div>
<div class="stats"><span>Eagle Claw ha bloqueado</span> <b>$blocked</b> <span>amenazas y rastreadores</span>
<span class="pill">$mode</span></div>
<script>
var ENGINE = $engine;
document.getElementById('f').addEventListener('submit', function(e){
  e.preventDefault(); var v = document.getElementById('q').value.trim(); if(!v) return;
  if (/^[^\s\/]+\.[a-zA-Z]{2,}(\S*)$/.test(v) || /^https?:\/\//.test(v)) {
    location.href = /^https?:/.test(v) ? v : 'https://' + v;
  } else {
    location.href = ENGINE.replace('{}', encodeURIComponent(v));
  }
});
function tick(){ var d=new Date(); var h=d.getHours();
  var g = h<6?'Buenas noches':h<12?'Buenos días':h<19?'Buenas tardes':'Buenas noches';
  document.getElementById('clock').textContent = g + ' · ' + d.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}); }
tick(); setInterval(tick, 20000);
</script></body></html>"""
    )
    return tpl.safe_substitute(
        {**_palette(), "logo": _logo_b64(), "tiles": tiles_html, "blocked": blocked_total,
         "engine": engine_js, "mode": html.escape(mode_label)}
    )


def blocked_html(url: str, reason: str, source: str) -> str:
    allow = "eaglefox-allow://go?u=" + quote(url, safe="")
    tpl = Template(
        """<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Sitio bloqueado</title>
<link rel="icon" href="data:image/png;base64,$logo"><style>"""
        + _BASE_CSS
        + """
.card { width:min(620px,90vw); background:var(--surface); border:1px solid var(--border); border-radius:20px;
        padding:34px 36px; box-shadow:0 0 60px rgba($red_rgb,.18); }
.icon { width:62px; height:62px; border-radius:18px; display:flex; align-items:center; justify-content:center;
        background:rgba($red_rgb,.14); border:1px solid var(--red); margin-bottom:16px; }
.icon svg { width:30px; height:30px; stroke:var(--red); fill:none; stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round; }
h1 { margin:0 0 8px; font-size:24px; }
p { color:var(--muted); line-height:1.5; margin:6px 0; }
code { background:var(--bg); padding:3px 8px; border-radius:6px; color:var(--cyan); word-break:break-all; }
.row { display:flex; gap:12px; margin-top:26px; flex-wrap:wrap; }
a.btn { padding:11px 20px; border-radius:11px; text-decoration:none; font-weight:600; font-size:14px; }
a.main { background:var(--red); color:white; }
a.main:hover { filter:brightness(1.12); }
a.sec { border:1px solid var(--border); color:var(--muted); }
a.sec:hover { border-color:var(--cyan); color:var(--text); }
a:focus-visible { outline:2px solid var(--cyan); outline-offset:2px; }
</style></head><body><div class="card">
<div class="icon"><svg viewBox="0 0 24 24"><path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/></svg></div>
<h1>Eagle Claw bloqueó este sitio</h1>
<p>$reason</p>
<p>Dirección: <code>$url</code></p>
<p>Detectado por: $source</p>
<div class="row"><a class="btn main" href="javascript:history.back()">Volver a un lugar seguro</a>
<a class="btn sec" href="$allow">Continuar bajo mi riesgo</a></div>
</div></body></html>"""
    )
    return tpl.safe_substitute(
        {**_palette(), "logo": _logo_b64(), "reason": html.escape(reason), "url": html.escape(url),
         "source": html.escape(source), "allow": html.escape(allow, quote=True)}
    )

# ===== GESTOR DE SKINS (centralizado en skins.py) =====
_base_newtab_html = newtab_html

def newtab_html(*args, **kwargs) -> str:
    html = _base_newtab_html(*args, **kwargs)
    try:
        import skins
        return skins.aplicar_newtab(html)
    except Exception:
        return html


# ===== HOOK VISUAL ROBOCOP OCP EN NUEVA PESTANA =====
_newtab_html_orig_ocp = newtab_html

def newtab_html(engine_template: str, tiles: list[tuple[str, str]], blocked_total: int, mode_label: str) -> str:
    html_out = _newtab_html_orig_ocp(engine_template, tiles, blocked_total, mode_label)
    try:
        from pathlib import Path
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        if not (f.is_file() and f.read_text(encoding="utf-8").strip().lower() == "robocop_ocp"):
            return html_out

        bg_b64 = ""
        mime = "image/png"
        for fname in ("robocopocp.png", "robocopocp.jpg", "robocop_ocp_bg.png", "robocop_ocp_bg.jpg"):
            for base_dir in (app_dir(), Path(__file__).resolve().parent):
                img_p = base_dir / fname
                if img_p.exists():
                    bg_b64 = base64.b64encode(img_p.read_bytes()).decode()
                    mime = "image/jpeg" if fname.endswith(".jpg") else "image/png"
                    break
            if bg_b64:
                break

        if not bg_b64:
            return html_out

        ocp_override_css = (
            '<style id="robocop-ocp-style">'
            'body {'
            f"  background: radial-gradient(circle at center, rgba(10, 18, 26, 0.35) 0%, rgba(6, 10, 15, 0.85) 100%), url('data:{mime};base64,{bg_b64}') no-repeat center center fixed !important;"
            '  background-size: cover !important;'
            '}'
            'img.logo {'
            '  border-radius: 18px !important;'
            '  border: 2px solid #00e5ff !important;'
            '  box-shadow: 0 0 22px rgba(0, 229, 255, 0.55) !important;'
            '}'
            'input, .search, .search-box, form {'
            '  background: rgba(12, 20, 28, 0.72) !important;'
            '  backdrop-filter: blur(10px) !important;'
            '  border: 1px solid rgba(0, 229, 255, 0.6) !important;'
            '  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.65) !important;'
            '  color: #ffffff !important;'
            '}'
            '.tile, .shortcut, a.card {'
            '  background: rgba(14, 24, 34, 0.72) !important;'
            '  backdrop-filter: blur(8px) !important;'
            '  border: 1px solid rgba(0, 229, 255, 0.4) !important;'
            '  transition: all 0.22s ease !important;'
            '}'
            '.tile:hover, .shortcut:hover, a.card:hover {'
            '  border-color: #ff1744 !important;'
            '  box-shadow: 0 0 16px rgba(255, 23, 68, 0.65) !important;'
            '  transform: translateY(-3px) !important;'
            '}'
            '</style>'
        )
        if "</head>" in html_out:
            html_out = html_out.replace("</head>", ocp_override_css + "\n</head>", 1)
    except Exception:
        pass
# === OVERRIDE DEFINITIVO DECEPTICON + BATMAN V1/V2/V3 ===
    try:
        import base64 as _b64
        _t_file = Path.home() / ".config" / "eaglefox" / "tema.txt"
        _t_act = _t_file.read_text(encoding="utf-8").strip().lower() if _t_file.is_file() else ""
        _paletas = {
            "decepticon": ("#090612", "#261747", "#e9d5ff", "#c084fc", "#7e22ce", "rgba(192,132,252,0.45)", "#9333ea"),
            "batman":     ("#070b14", "#1e293b", "#e0f2fe", "#38bdf8", "#0284c7", "rgba(56,189,248,0.45)",  "#0369a1"),
            "batman_v2":  ("#0c0903", "#2e230a", "#fef08a", "#facc15", "#a16207", "rgba(250,204,21,0.45)",  "#ca8a04"),
            "batman_v3":  ("#0d0406", "#361017", "#fecaca", "#ef4444", "#991b1b", "rgba(239,68,68,0.48)",   "#dc2626"),
        }
        if _t_act in _paletas:
            _wp = Path.home() / ".config" / "eaglefox" / "wallpapers" / f"{_t_act}.jpg"
            if _wp.is_file():
                _b64_data = _b64.b64encode(_wp.read_bytes()).decode("ascii")
                bg_dark, bg_panel, borde_claro, acento, acento_oscuro, glow_rgba, h1_glow = _paletas[_t_act]
                _css_final = f"""<style id="eaglefox-custom-override">
#robocop-hud, #robo-hud, #decepticon-bg, #megatron-chassis, #batman-hud, #batman1-hud, .batman-bg { display: none !important; }
body {
  background-color: {bg_dark} !important;
  background-image: radial-gradient(circle at 50% 45%, rgba(4,8,14,0.28) 0%, rgba(2,4,8,0.80) 90%), url("data:image/jpeg;base64,{_b64_data}") !important;
  background-size: cover !important; background-position: center 15% !important; background-attachment: fixed !important;
}
body > *:not(#ef-custom-hud) { position: relative; z-index: 3; }
#ef-custom-hud {
  position: fixed; inset: 8px; border-radius: 10px; pointer-events: none; z-index: 1;
  border-top: 2px solid {borde_claro}; border-left: 2px solid {acento_oscuro};
  border-right: 2px solid {bg_panel}; border-bottom: 2px solid {acento};
  box-shadow: inset 0 0 60px rgba(0,0,0,0.9), 0 0 18px {glow_rgba};
}
.tiles, .grid, #tiles, .shortcuts, .container {
  background: transparent !important; border: none !important; box-shadow: none !important; backdrop-filter: none !important;
}
input {
  background: linear-gradient(180deg, rgba(6,11,20,0.92) 0%, rgba(15,23,42,0.95) 100%) !important;
  border-top: 2px solid {borde_claro} !important; border-bottom: 2px solid {acento} !important;
  border-radius: 18px !important; color: #f8fafc !important;
  box-shadow: 0 0 16px {glow_rgba}, 0 6px 18px #000 !important;
}
.tile, .tiles a { background: transparent !important; border: none !important; box-shadow: none !important; }
.tile .icon, .tiles a .icon, .tile span:first-child {
  border-radius: 12px !important;
  background: linear-gradient(145deg, {bg_panel}, {bg_dark}) !important;
  border: 2px solid {borde_claro} !important;
  box-shadow: 0 0 0 2px {acento_oscuro}, 0 0 14px {glow_rgba}, 0 6px 12px #000 !important;
}
.tile span, .tiles a span { color: #ffffff !important; text-shadow: 0 1px 3px #000, 0 0 6px #000 !important; font-weight: 700 !important; }
h1 {
  color: #f8fafc !important;
  text-shadow: 0 2px 4px #000, 0 0 14px {acento}, 0 0 28px {h1_glow} !important;
}
.greeting, .clock, #clock, #greeting, h1 + p, h1 + div, .subtitle {
  color: {borde_claro} !important; font-weight: 700 !important;
  text-shadow: 0 2px 4px #000, 0 0 10px {h1_glow} !important;
}
</style><div id="ef-custom-hud"></div>"""
                if "</body>" in html_out:
                    html_out = html_out.replace("</body>", _css_final + "</body>", 1)
    except Exception:
        pass
    return html_out
