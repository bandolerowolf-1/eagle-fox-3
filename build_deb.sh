#!/usr/bin/env bash
# Construye eagle-fox_VERSION_ARCH.deb
#
#   ./build_deb.sh [version] [bundle|system]
#
#   bundle (por defecto): empaqueta Python + PyQt6 + Chromium con PyInstaller dentro del .deb.
#                          No depende del Qt de la distro (asi tienes PyQt6 6.10+ y extensiones).
#                          Requisitos para construir: pip install -r requirements.txt pyinstaller
#   system:                 .deb ligero que usa los paquetes python3-pyqt6 de la distro.
#                          Ojo: Ubuntu/Debian suelen traer Qt < 6.10 => sin extensiones de Chromium.
set -euo pipefail
cd "$(dirname "$0")"

VERSION="${1:-0.2.1}"
MODE="${2:-bundle}"
PKG="eagle-fox"
ARCH="$(dpkg --print-architecture)"
[ "$MODE" = "system" ] && ARCH="all"
WORK="$(mktemp -d)"
ROOT="$WORK/${PKG}_${VERSION}_${ARCH}"
SRC_FILES="main.py browser.py obs_bridge.py eagleclaw.py interceptor.py addons.py netproxy.py pages.py settings_dialog.py store.py theme.py icons.py util.py widgets.py apk_downloader.py apk_packages.py web_apk_downloader.py android_launcher.py retro_launcher.py"

mkdir -p "$ROOT"/{DEBIAN,usr/bin,usr/share/applications,usr/share/icons/hicolor/128x128/apps,usr/share/icons/hicolor/256x256/apps,usr/share/doc/$PKG/examples}

if [ "$MODE" = "bundle" ]; then
  echo ">> Compilando con PyInstaller (puede tardar)..."
  # imagenes de skins sueltas en la carpeta del proyecto (junto a eagle-fox.png)
  SKIN_ARGS=()
  for f in "$PWD"/*.png "$PWD"/*.jpg; do
    [ -e "$f" ] || continue
    case "$(basename "$f")" in eagle-fox*) continue ;; esac
    SKIN_ARGS+=(--add-data "$f:.")
  done
  echo ">> imagenes de skins incluidas: $(( ${#SKIN_ARGS[@]} / 2 ))"
  RETRO_DATA=""
  if [ -d "$PWD/retro_lite/themes" ]; then
    RETRO_DATA="--add-data $PWD/retro_lite/themes:retro_lite/themes"
    echo ">> retro_lite/themes incluido: $(du -shL retro_lite/themes | cut -f1)"
  fi
  python3 -m PyInstaller --noconfirm --clean --name "$PKG" --windowed \
    --distpath "$WORK/dist" --workpath "$WORK/build" --specpath "$WORK" \
    --paths "$PWD" \
    --hidden-import=obsws_python --hidden-import=websocket \
    --hidden-import=apk_downloader --hidden-import=apk_packages \
    --hidden-import=web_apk_downloader --hidden-import=radio_player \
    --hidden-import=android_launcher \
    --hidden-import=retro_launcher --collect-submodules retro_lite $RETRO_DATA \
    --add-data "$PWD/iptv_suite:iptv_suite" --collect-submodules iptv_suite \
    "${SKIN_ARGS[@]}" \
    --add-data "$PWD/retro_cores:retro_cores" \
    --add-data "$PWD/eagle-fox.png:." --add-data "$PWD/eagle-fox-256.png:." \
    --add-data "$PWD/dominios_bloqueados.txt:." --add-data "$PWD/blocklist_hosts.txt:." \
    --add-data "$PWD/LICENSE-blocklist.txt:." --add-data "$PWD/popup_estricto.txt:." \
    --add-data "$PWD/addons:addons" \
    --add-data "$PWD/extensions:extensions" --add-data "$PWD/xterm:xterm" --add-data "$PWD/svgedit:svgedit" --add-data "$PWD/office:office" --add-data "$PWD/tools:tools" --add-data "$PWD/vm:vm" --add-data "$PWD/addons_catalogo:addons_catalogo" \
    main.py
  mkdir -p "$ROOT/opt"
  cp -r "$WORK/dist/$PKG" "$ROOT/opt/$PKG"
  cat > "$ROOT/usr/bin/$PKG" << 'LAUNCH'
#!/bin/sh
exec /opt/eagle-fox/eagle-fox "$@"
LAUNCH
  DEPENDS="libc6, libnss3, libxkbcommon-x11-0, libxcb-cursor0"
else
  mkdir -p "$ROOT/usr/lib/$PKG"
  for f in $SRC_FILES; do install -m 644 "$f" "$ROOT/usr/lib/$PKG/"; done
  install -m 644 eagle-fox.png eagle-fox-256.png dominios_bloqueados.txt blocklist_hosts.txt LICENSE-blocklist.txt popup_estricto.txt "$ROOT/usr/lib/$PKG/"
  for f in *.png *.jpg; do
    case "$f" in eagle-fox*) continue ;; esac
    if [ -e "$f" ]; then install -m 644 "$f" "$ROOT/usr/lib/$PKG/"; fi
  done
  cp -r addons "$ROOT/usr/lib/$PKG/addons"
  cp -r extensions "$ROOT/usr/lib/$PKG/extensions"
  cp -r iptv_suite "$ROOT/usr/lib/$PKG/iptv_suite"
  cp -r retro_cores "$ROOT/usr/lib/$PKG/retro_cores"
  cp -r retro_lite "$ROOT/usr/lib/$PKG/retro_lite"
  cat > "$ROOT/usr/bin/$PKG" << 'LAUNCH'
#!/bin/sh
exec python3 /usr/lib/eagle-fox/main.py "$@"
LAUNCH
  DEPENDS="python3 (>= 3.9), python3-pyqt6, python3-pyqt6.qtwebengine, python3-pyqt6.qtsvg"
fi

# Exclude development repositories, test trees, backups, prompts, and private keys.
find "$ROOT" -type d \( -name .git -o -name tests \) -prune -exec rm -rf -- {} +
find "$ROOT" -type f \( \
  -name 'prompt_*.md' -o -name '*.bak*' -o -name '*.funcionando' \
  -o -name '*.jks' -o -name '*.keystore' -o -name '*.pem' \
  -o -name '*.key' -o -name '*.p12' -o -name '*.pfx' -o -name '*.p8' \
  \) -delete

chmod 755 "$ROOT/usr/bin/$PKG"

# documentacion y utilidades de prueba
install -m 644 mock_service.py dominios_bloqueados.txt "$ROOT/usr/share/doc/$PKG/examples/"
install -m 644 README.md "$ROOT/usr/share/doc/$PKG/"

# menu + iconos
install -m 644 eagle-fox.png "$ROOT/usr/share/icons/hicolor/128x128/apps/$PKG.png"
install -m 644 eagle-fox-256.png "$ROOT/usr/share/icons/hicolor/256x256/apps/$PKG.png"
cat > "$ROOT/usr/share/applications/$PKG.desktop" << 'DESK'
[Desktop Entry]
Type=Application
Name=EAGLE FOX
GenericName=Navegador web
Comment=Navegador en Python protegido por Eagle Claw Antivirus
Exec=eagle-fox %U
Icon=eagle-fox
Terminal=false
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
StartupWMClass=eagle-fox
DESK
chmod 644 "$ROOT/usr/share/applications/$PKG.desktop"

# metadatos
SIZE=$(du -sk "$ROOT" | cut -f1)
cat > "$ROOT/DEBIAN/control" << CTRL
Package: $PKG
Version: $VERSION
Section: web
Priority: optional
Architecture: $ARCH
Depends: $DEPENDS
Recommends: tor, qemu-system-x86, apksigner
Installed-Size: $SIZE
Maintainer: Wolf <wolf@example.com>
Description: EAGLE FOX - navegador web en Python
 Navegador en Python (PyQt6 + Chromium) con proteccion integrada de
 Eagle Claw Antivirus, soporte de addons, Tor y proxy personalizado.
CTRL

for s in postinst postrm; do
cat > "$ROOT/DEBIAN/$s" << 'HOOK'
#!/bin/sh
set -e
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor 2>/dev/null || true
command -v update-desktop-database >/dev/null && update-desktop-database -q 2>/dev/null || true
exit 0
HOOK
chmod 755 "$ROOT/DEBIAN/$s"
done

dpkg-deb --build --root-owner-group "$ROOT" "$PWD/${PKG}_${VERSION}_${ARCH}.deb"
rm -rf "$WORK"
echo "Listo: ${PKG}_${VERSION}_${ARCH}.deb"
