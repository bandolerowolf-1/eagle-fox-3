import re, sys, urllib.request, zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from PyQt6.QtGui import QPixmap

ES_THEMES_DIR = Path.home() / ".eaglefox/es-themes"

# Mapeo entre IDs de eagle-fox-2 y carpetas estandar de Batocera / EmulationStation
SYS_ALIASES = {
    "ARCADE": ["neogeo", "fba", "fbneo", "mame", "arcade"],
    "SNES":   ["snes", "sfc", "supernintendo"],
    "NES":    ["nes", "famicom"],
    "PS1":    ["psx", "ps1", "playstation"],
    "PSP":    ["psp"],
    "SEGA":   ["megadrive", "genesis", "mastersystem", "sega"],
    "ALL":    ["all", "auto-allgames", "default"],
}

# Catalogo rapido de temas oficiales de batocera.org/themes (GitHub)
FEATURED_BATOCERA_THEMES = {
    "nxe360":        "https://github.com",
    "dynamicbox":    "https://github.com",
    "hyperbat":      "https://github.com",
    "minimal":       "https://github.com",
    "carbonx":       "https://github.com",
    "art-book-next": "https://github.com",
    "iconic-es":     "https://github.com",
    "alekfull-nx":   "https://github.com",
}


@dataclass
class SystemAssets:
    bg: Path | None = None
    logo: Path | None = None
    render: Path | None = None
    accent: str | None = None


@dataclass
class BatoceraThemePack:
    name: str
    root: Path
    systems: dict[str, SystemAssets] = field(default_factory=dict)


def _resolve_var(text: str, variables: dict[str, str]) -> str:
    def repl(m):
        return variables.get(m.group(1), m.group(0))
    return re.sub(r"\$\{([^}]+)\}", repl, text.strip())


def _parse_xml_assets(xml_path: Path, base_dir: Path, variables: dict[str, str], out: SystemAssets) -> None:
    try:
        tree = ET.parse(xml_path)
    except Exception:
        return
    root = tree.getroot()
    for v in root.findall(".//variables/*"):
        if v.text:
            variables[v.tag] = _resolve_var(v.text, variables)

    for img in root.findall(".//view[@name='system']//image"):
        name = (img.attrib.get("name") or "").lower()
        p_el = img.find("path")
        if p_el is None or not p_el.text:
            continue
        rel = _resolve_var(p_el.text, variables).lstrip("./")
        cand = (xml_path.parent / rel).resolve()
        if not cand.is_file():
            cand = (base_dir / rel).resolve()
        if not cand.is_file() or cand.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue
        if "logo" in name and out.logo is None:
            out.logo = cand
        elif any(k in name for k in ("bg", "background", "fanart", "wall")) and out.bg is None:
            out.bg = cand
        elif any(k in name for k in ("char", "render", "art", "hero", "mascot")) and out.render is None:
            out.render = cand

    for col in root.findall(".//selectedColor"):
        if col.text and len(col.text.strip()) in (6, 8):
            out.accent = "#" + col.text.strip()[:6]
            break


def _scan_folder_assets(folder: Path, out: SystemAssets) -> None:
    if not folder.is_dir():
        return
    for f in sorted(folder.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue
        low = f.stem.lower()
        if "logo" in low and out.logo is None:
            out.logo = f
        elif any(k in low for k in ("bg", "background", "fanart", "wall")) and out.bg is None:
            out.bg = f
        elif any(k in low for k in ("char", "render", "art", "system")) and out.render is None:
            out.render = f


def load_es_theme(theme_dir: Path) -> BatoceraThemePack:
    pack = BatoceraThemePack(name=theme_dir.name, root=theme_dir)
    variables: dict[str, str] = {}
    root_xml = theme_dir / "theme.xml"
    default_assets = SystemAssets()
    if root_xml.is_file():
        _parse_xml_assets(root_xml, theme_dir, variables, default_assets)

    for sys_id, aliases in SYS_ALIASES.items():
        assets = SystemAssets(bg=default_assets.bg, accent=default_assets.accent)
        for alias in aliases:
            sub = theme_dir / alias
            if sub.is_dir():
                sub_xml = sub / "theme.xml"
                if sub_xml.is_file():
                    _parse_xml_assets(sub_xml, theme_dir, dict(variables), assets)
                _scan_folder_assets(sub, assets)
                if assets.logo or assets.bg or assets.render:
                    break
        pack.systems[sys_id] = assets
    return pack


def discover_es_themes(base: Path = ES_THEMES_DIR) -> list[BatoceraThemePack]:
    base.mkdir(parents=True, exist_ok=True)
    packs: list[BatoceraThemePack] = []
    for d in sorted(base.iterdir()):
        if d.is_dir():
            packs.append(load_es_theme(d))
    return packs


def install_from_zip_or_url(source: str, dest_base: Path = ES_THEMES_DIR) -> Path:
    dest_base.mkdir(parents=True, exist_ok=True)
    if source.lower() in FEATURED_BATOCERA_THEMES:
        source = FEATURED_BATOCERA_THEMES[source.lower()]
    if source.startswith(("http://", "https://")):
        if "github.com" in source and not source.endswith(".zip"):
            source = source.rstrip("/") + "/archive/refs/heads/main.zip"
        tmp = dest_base / "_download.zip"
        print("Descargando tema Batocera:", source)
        urllib.request.urlretrieve(source, tmp)
        zip_path = tmp
    else:
        zip_path = Path(source).expanduser()

    with zipfile.ZipFile(zip_path, "r") as zf:
        top_names = {n.split("/")[0] for n in zf.namelist() if "/" in n}
        zf.extractall(dest_base)
    if zip_path.name == "_download.zip":
        zip_path.unlink(missing_ok=True)
    folder_name = next(iter(top_names)) if len(top_names) == 1 else zip_path.stem
    return dest_base / folder_name


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Temas listos para instalar con un comando:")
        for k in FEATURED_BATOCERA_THEMES:
            print("  python -m retro_lite.es_theme_bridge", k)
        print("\nO pasa cualquier URL de GitHub o archivo .zip de https://batocera.org/themes")
    else:
        out = install_from_zip_or_url(sys.argv[1])
        print("Tema instalado en:", out)
