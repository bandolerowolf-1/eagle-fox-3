@echo off
REM Construye EAGLE FOX para Windows (carpeta dist\EAGLE-FOX). Requiere Python 3.10+ en el PATH.
REM Para crear ademas el instalador .exe: instala Inno Setup 6 y corre al final: iscc installer.iss
setlocal
cd /d "%~dp0"

if not exist .venv ( python -m venv .venv )
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller || goto :error

pyinstaller --noconfirm --clean --name EAGLE-FOX --windowed --icon eagle-fox.ico ^
  --hidden-import=apk_downloader --hidden-import=apk_packages --hidden-import=web_apk_downloader --hidden-import=radio_player --hidden-import=android_launcher ^
  --add-data "eagle-fox.png;." --add-data "eagle-fox-256.png;." ^
  --add-data "dominios_bloqueados.txt;." --add-data "blocklist_hosts.txt;." --add-data "LICENSE-blocklist.txt;." --add-data "popup_estricto.txt;." ^
  --add-data "addons;addons" --add-data "extensions;extensions" --add-data "xterm;xterm" --add-data "svgedit;svgedit" --add-data "office;office" --add-data "tools;tools" --add-data "vm;vm" --add-data "addons_catalogo;addons_catalogo" ^
  main.py || goto :error

echo.
echo Listo: dist\EAGLE-FOX\EAGLE-FOX.exe
echo (Si quieres Tor integrado: copia el Tor Expert Bundle a dist\EAGLE-FOX\tor\ de modo que exista dist\EAGLE-FOX\tor\tor.exe)
exit /b 0

:error
echo Algo fallo. Revisa los mensajes de arriba.
exit /b 1
