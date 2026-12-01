# EAGLE FOX

Navegador en Python (PyQt6 + Chromium real) con la interfaz inspirada en Brave Nightly y la paleta
de Eagle Claw (negro azulado con neón rojo y cian). Incluye pestañas, marcadores, historial, descargas,
DevTools (F12), HTML5/YouTube, protección de Eagle Claw, addons, extensiones de Chromium, Tor y proxy.

> Este código no se pudo ejecutar en el entorno donde se escribió (no había PyQt6). La lógica sin interfaz
> tiene pruebas automáticas que pasan; la interfaz hay que probarla en tu máquina. Si algo falla, copia el
> error y lo corregimos.

## Ejecutar (Linux / macOS)

```bash
cd eagle-fox
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python main.py                 # o: python main.py https://youtube.com
```

## Ejecutar (Windows, PowerShell)

```powershell
cd eagle-fox
py -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Si ya tienes tu entorno con PyQt6, solo comprueba la versión: `pip show PyQt6` (para extensiones
de Chromium necesitas **6.10 o superior**; actualiza con `pip install -U PyQt6 PyQt6-WebEngine`).

## Probar Eagle Claw sin el antivirus real

```bash
python mock_service.py        # simula el servicio en 127.0.0.1:47831
python main.py
```

Con el mock, `http://malware.test` y cualquier host con "malware" salen bloqueados, y las descargas
con "virus" en el nombre se cancelan. Pruebas de la lógica: `python -m unittest discover -s tests -v`.

### Protocolo asumido con tu servicio

Tu `manifest.json` solo indica que la extensión habla con `http://127.0.0.1:47831/*`. Las rutas de abajo
son una suposición mía (están en `eagleclaw.py`, clase `ServiceClient`). Si tu servicio usa otras, pásame
tu `background.js` y las ajusto:

| Ruta | Envía | Responde |
|---|---|---|
| `GET /v1/status` | — | `{"ok": true}` |
| `POST /v1/check-url` | `{"url"}` | `{"blocked": bool, "reason"}` |
| `POST /v1/download` | `{"url","filename"}` | `{"blocked": bool, "reason"}` |
| `POST /v1/extension` | `{"id","name","version","permissions"}` | `{"blocked": bool, "reason"}` |

Si el servicio no responde, el navegador sigue con `dominios_bloqueados.txt` y no bloquea nada por error.

## Atajos

Ctrl+T nueva pestaña · Ctrl+W cerrar · Ctrl+Shift+T reabrir · Ctrl+L barra de direcciones · Ctrl+D marcador ·
Ctrl+F buscar · F12 DevTools · Ctrl+U código fuente · Ctrl+H historial · Ctrl+J descargas · Ctrl+Shift+O marcadores ·
Ctrl+N / Ctrl+Shift+N ventana / ventana privada · F11 pantalla completa · Ctrl+, configuración · Ctrl+1…9 saltar de pestaña.

## Complementos

- **Extensiones de Chromium (Manifest V3):** Configuración > Complementos > *Instalar carpeta…* o *.zip*.
  También se instalan solas las que pongas en `extensions/<nombre>/manifest.json` (ahí puedes copiar tu
  extensión de Eagle Claw). Qt implementa solo parte de `chrome.*`: `webNavigation`, `downloads` y
  `management` pueden no estar disponibles, por eso la protección de Eagle Claw ya viene integrada de forma
  nativa en el navegador y no depende de la extensión.
- **Addons propios:** archivos `.js`, `.user.js` o `.css` en la carpeta `addons` del usuario
  (`~/.local/share/eagle-fox/addons` o `%APPDATA%\EagleFox\addons`). Cabecera opcional estilo Greasemonkey
  (`@name`, `@match`, `@exclude`, `@run-at`). Ver `addons/ejemplo.user.js`. No incluye APIs `GM_*`.

## Tor y Psiphon (Configuración > Conexión)

- **Tor:** instala `tor` (`sudo apt install tor`) o descarga el *Tor Expert Bundle* y pon su ruta (o déjalo en
  `tor/tor` o `tor\tor.exe` junto al programa). EAGLE FOX lo inicia con un SocksPort local (9150 por defecto) y
  manda todo por SOCKS5. Protege tu IP, pero **no equivale al Tor Browser** (no combate el fingerprinting).
- **Psiphon:** su cliente necesita un archivo de configuración que Psiphon entrega a socios, así que no va
  embebido. Abre la aplicación de Psiphon y en *Proxy personalizado* pon el servidor y puerto del proxy
  local que ella muestre (SOCKS5 o HTTP).
- Si el cambio de conexión no se aplica de inmediato, reinicia el navegador.

## Empaquetar

- **Linux (.deb):** `pip install -r requirements.txt pyinstaller && ./build_deb.sh 0.2.0` (autocontenido, con
  Qt 6.10+). Modo ligero con paquetes del sistema: `./build_deb.sh 0.2.0 system`.
- **Windows:** `build_windows.bat` crea `dist\EAGLE-FOX\`; con Inno Setup 6 instalado, `iscc installer.iss`
  genera el instalador.

## Límites conocidos

- Los servicios con DRM (Netflix, Disney+…) no funcionan: QtWebEngine no trae Widevine.
- Si algún video no se reproduce suele ser un códec propietario (H.264/AAC) que no traen los paquetes de pip;
  YouTube normalmente usa VP9/AV1 y funciona.
- Soporte de extensiones de Chromium parcial (depende de Qt).
- Tor aquí es solo enrutamiento del tráfico, no un navegador anti-fingerprinting.

## Licencias
Ver [LICENSE](LICENSE) y [THIRD_PARTY.md](THIRD_PARTY.md).

## Licencias
Ver [LICENSE](LICENSE) y [THIRD_PARTY.md](THIRD_PARTY.md).
