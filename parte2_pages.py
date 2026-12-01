from pathlib import Path
import shutil, py_compile

p = Path(__file__).resolve().parent / "pages.py"
shutil.copy2(p, p.with_suffix(".py.bak_ocp"))
txt = p.read_text(encoding="utf-8")

hook = '''
# ===== HOOK VISUAL ROBOCOP OCP EN NUEVA PESTANA =====
_newtab_html_orig_ocp = newtab_html
def newtab_html(engine_template: str, tiles: list[tuple[str, str]], blocked_total: int, mode_label: str) -> str:
    html_out = _newtab_html_orig_ocp(engine_template, tiles, blocked_total, mode_label)
    try:
        f = Path.home() / ".config" / "eaglefox" / "tema.txt"
        if not (f.is_file() and f.read_text(encoding="utf-8").strip().lower() == "robocop_ocp"):
            return html_out
        bg_b64, mime = "", "image/png"
        for fname in ("robocopocp.png", "robocopocp.jpg", "robocop_ocp_bg.png", "robocop_ocp_bg.jpg"):
            for d in (app_dir(), Path(__file__).resolve().parent):
                img_p = d / fname
                if img_p.exists():
                    bg_b64 = base64.b64encode(img_p.read_bytes()).decode()
                    mime = "image/jpeg" if fname.endswith(".jpg") else "image/png"
                    break
            if bg_b64:
                break
        if not bg_b64:
            return html_out
        ocp_css = (
            '<style id="robocop-ocp-style">'
            f"body {{ background: radial-gradient(circle at center, rgba(8,14,20,0.25) 0%, rgba(5,9,13,0.78) 100%), url('data:{mime};base64,{bg_b64}') no-repeat center top fixed !important; background-size: cover !important; }}"
            '.logo { border-radius: 20px !important; border: 2px solid #00e5ff !important; box-shadow: 0 0 28px rgba(0,229,255,0.65) !important; }'
            'h1 { background: linear-gradient(180deg, #ffffff 0%, #80deea 55%, #00acc1 100%) !important; -webkit-background-clip: text !important; background-clip: text !important; color: transparent !important; filter: drop-shadow(0 2px 6px rgba(0,0,0,0.95)) !important; }'
            'input#q { background: linear-gradient(180deg, rgba(16,26,36,0.82), rgba(9,15,22,0.88)) !important; backdrop-filter: blur(10px) !important; border-top: 1px solid #4dd0e1 !important; border-bottom: 2px solid #006064 !important; border-radius: 10px !important; color: #fff !important; }'
            '.tile { background: transparent !important; border: none !important; }'
            '.dot { width: 52px !important; height: 52px !important; border-radius: 50% !important; background: radial-gradient(circle at 30% 30%, rgba(36,54,68,0.88), rgba(11,18,25,0.92)) !important; backdrop-filter: blur(8px) !important; border-top: 1px solid #4dd0e1 !important; border-bottom: 2px solid #05090d !important; color: #00e5ff !important; }'
            '.tile:hover .dot { border-color: #ff1744 !important; box-shadow: 0 0 18px rgba(255,23,68,0.75) !important; color: #fff !important; }'
            '.stats { background: linear-gradient(180deg, rgba(20,31,41,0.88), rgba(10,16,22,0.94)) !important; border-top: 1px solid #3c586e !important; border-bottom: 2px solid #05080c !important; padding: 6px 18px !important; border-radius: 20px !important; }'
            '.stats b { color: #ff1744 !important; }'
            '.pill { background: linear-gradient(180deg, #9c1926, #540b12) !important; border-top: 1px solid #ff5252 !important; border-bottom: 2px solid #2e0508 !important; color: #fff !important; font-weight: 700 !important; }'
            '</style>'
        )
        if "</head>" in html_out:
            html_out = html_out.replace("</head>", ocp_css + "\n</head>", 1)
    except Exception:
        pass
    return html_out
'''
if "robocop-ocp-style" not in txt:
    p.write_text(txt + hook, encoding="utf-8")
py_compile.compile(str(p), doraise=True)
flag = Path.home() / ".config" / "eaglefox" / "tema.txt"
flag.parent.mkdir(parents=True, exist_ok=True)
flag.write_text("robocop_ocp", encoding="utf-8")
print("PARTE 2 OK - TEMA ACTIVADO")
