# TAREA: integrar el descargador de APKs en Eagle Fox (browser.py) y generar el .deb

Haz primero `git status --short` y, si hay algo sin guardar, `git add -A && git commit -m "respaldo antes de integrar descargador y compilar deb"`.
Lee COMPLETOS: browser.py, apk_downloader.py, apk_packages.py, web_apk_downloader.py, build_deb.sh, build_windows.bat, main.py y los tests.

## Reglas generales
- Sin dependencias nuevas. Sin abrir puertos nuevos.
- NO modifiques interceptor.py, eagleclaw.py, tvremote.py, chatnet.py ni nada del puente IPTV. En browser.py haz SOLO los cambios mínimos de la Parte A, sin tocar lo demás.
- No inventes nada: comprueba con grep/lectura y muéstrame la salida real. Lo que no puedas probar, dilo.
- Usa ~/qt-codecs/venv/bin/python y QT_QPA_PLATFORM=offscreen para las pruebas.
- Haz `git commit` al terminar cada parte, solo si la suite pasa.

## PARTE A: integrar en el navegador
1. Añade en browser.py una acción para abrir la ventana EagleFoxAPKDownloader (de apk_downloader.py) como ventana aparte NO modal, con importación perezosa (solo al usarla) y guardando una referencia para que no la recoja el recolector de basura. Si ya está abierta, tráela al frente en vez de crear otra.
2. Ponla en el menú que corresponda (revisa cómo se organizan las demás acciones) y asígnale un atajo que NO esté en uso: haz grep de todos los act("...") y QShortcut en browser.py y elige uno libre; muéstrame la lista que revisaste. No cambies ningún atajo existente.
3. Elimina el efecto secundario al importar: apk_downloader.py hace CARPETA_DESCARGAS.mkdir(...) a nivel de módulo; muévelo al momento de descargar (crear la carpeta cuando haga falta), para que importar el módulo desde el navegador no cree carpetas. Verifica que web_apk_downloader.py y apk_packages.py no tengan efectos secundarios al importarse.
4. Al cerrar la ventana principal del navegador, la ventana del descargador y su modo Web se cierran limpios (cancelan hilos y llaman a dl.cerrar()).
5. Comprueba que apk_downloader.py sigue funcionando suelto: `~/qt-codecs/venv/bin/python apk_downloader.py` debe abrir la ventana (prueba con offscreen y que no lance excepciones al importar).
6. Pruebas: abrir la acción dos veces no crea dos ventanas, importar el módulo no crea carpetas (HOME temporal), cierre limpio. Suite completa: "Ran N tests" y "OK" reales. Commit.

## PARTE B: empaquetado
1. En build_deb.sh y build_windows.bat asegúrate de que PyInstaller incluya apk_downloader, apk_packages y web_apk_downloader (la importación perezosa no la detecta el análisis automático: usa --hidden-import o equivalente) y los archivos de listas que usa el interceptor del modo Web aislado (blocklist_hosts.txt, dominios_bloqueados.txt, popup_estricto.txt; revisa de dónde los lee con app_dir()/sys._MEIPASS y que existan en el paquete).
2. En el control del .deb añade `Recommends: apksigner` (sin quitar los Recommends existentes: tor, qemu-system-x86, etc.). Es recomendado y no obligatorio: sin apksigner el descargador avisa y rechaza los APK que no pueda verificar.
3. Sube un número de versión menor (patch) en build_deb.sh y dime la anterior y la nueva. Deja el campo Maintainer como está y recuérdame que sigue siendo provisional (wolf@example.com).
4. No metas en el paquete los archivos prompt_*.md, respaldos (*.bak*, *.funcionando), el .git, tests ni llaves. Muéstrame qué incluye.
5. Ejecuta `bash build_deb.sh` y dime el nombre exacto del .deb resultante y su tamaño. NO lo instales en el sistema. Comprueba el contenido con `dpkg-deb -I` y `dpkg-deb -c` (busca en la lista: los tres módulos o su equivalente dentro del binario empaquetado, y las listas de bloqueo).
6. Prueba de humo del binario construido (el que está en dist o dentro del paquete extraído a una carpeta temporal con `dpkg-deb -x`): arráncalo con QT_QPA_PLATFORM=offscreen unos segundos y comprueba que no hay ImportError ni ModuleNotFoundError (en especial de apk_downloader, apk_packages, web_apk_downloader, PyQt6.QtWebEngineWidgets). Si no se puede probar sin pantalla, dímelo.
7. Que dist/*.deb y los directorios de compilación estén en .gitignore (sin tocar otras líneas). Commit solo de los scripts y cambios de código.

## Al final
Muéstrame: `git status --short`, `git log --oneline -4`, `git show --stat HEAD | tail -12`, el nombre y tamaño del .deb, `dpkg-deb -I` del .deb, la suite ("Ran N tests"/"OK"), y una lista de lo que NO pudiste probar (por ejemplo, instalarlo en otra PC, Windows, la descarga real desde el binario empaquetado).
