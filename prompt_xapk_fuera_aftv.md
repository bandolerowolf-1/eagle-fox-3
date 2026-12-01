# TAREA COMPLETA: quitar el soporte .xapk y agregar la fuente "Código AFTV / URL" a apk_downloader.py

Haz primero `git status --short` y, si hay algo sin guardar, `git add -A && git commit -m "respaldo antes de quitar xapk y agregar codigo AFTV"`.
Lee COMPLETOS: apk_downloader.py, web_apk_downloader.py y todos los tests (tests/test_apk_downloader_local.py, tests/test_xapk_processing.py, tests/test_imgclean_android_packages.py, el resto de tests/).

## Reglas generales
- Sin dependencias nuevas (nada de requests, bs4, curl_cffi, Playwright). Solo urllib y html.parser.
- Sin abrir puertos nuevos. No toques tvremote.py, chatnet.py, interceptor.py, eagleclaw.py ni nada del puente IPTV. NO modifiques browser.py sin avisarme (ver Parte A, punto 3).
- No inventes URLs, campos ni comandos: comprueba con curl y muéstrame la salida real. Lo no verificado va como constante con comentario "sin verificar".
- Textos honestos: "firma comprobada con apksigner", nunca "oficial" ni "verificado por el desarrollador".
- Usa ~/qt-codecs/venv/bin/python con QT_QPA_PLATFORM=offscreen para las pruebas.
- Haz un `git commit` al terminar cada parte (A y B), solo si la suite pasa.

## PARTE A: quitar el soporte de .xapk
1. Elimina de apk_downloader.py: extracción de .xapk, lectura de manifest/OBB, verificación de huellas entre partes, fusión, firma con llave local de Eagle Fox (keytool, apk_signing.jks), el interruptor "Fusionar y firmar .xapk" de la ventana y los textos relacionados.
2. CONSERVA: la verificación de firma (apksigner) de los APK sueltos de todas las fuentes (Automático, IzzyOnDroid, Releases, Aurora Store, MicroG, MicroG Huawei, modo Web); el chequeo PK\x03\x04; los hashes del índice/release; el rechazo de .xapk/.apks/.apkm con un mensaje claro ("no soportado"); y verificar_apk con "firma SIN verificar" si falta apksigner.
3. IMPORTANTE: antes de borrar, `grep` en TODO el repositorio qué usa lo que vas a quitar. browser.py (commit 9d5a1b1, "Verifica paquetes Android descargados en navegador") usa lógica de apk_downloader.py para paquetes divididos. Si depende del código de .xapk/splits, NO lo rompas ni toques browser.py: déjalo en un módulo mínimo aparte o dime qué decisión tomar antes de borrarlo.
4. Quita de .gitignore solo las líneas de la llave (*.jks, .config/eaglefox/) si ya no se usan.
5. Elimina las pruebas que solo cubrían .xapk/fusión/firma local; conserva y ajusta las demás.
6. Suite completa: muéstrame "Ran N tests" y "OK" reales. Commit. Muestra `git status --short`, `git log --oneline -3` y `grep -rn "xapk\|apk_signing\|keytool" --include=*.py --include=*.sh --include=*.bat .` (solo debe quedar el rechazo con mensaje y sus pruebas).

## PARTE B: nueva fuente "Código AFTV / URL"
1. Entrada: solo dígitos (código de go.aftvnews.com) o una URL https. NO inventes el formato: antes de escribir código, con curl desde tu terminal comprueba cómo responde de verdad go.aftvnews.com para un código (con y sin el sufijo "+", y las cabeceras de la respuesta) y muéstrame la salida real. Basa el parser en lo observado; comenta estructura y fecha. User-Agent honesto (el del programa); solo si el servidor lo exige y lo compruebas, dímelo antes de cambiarlo.
2. Resolución: obtén la URL de destino (meta refresh, "Destination URL" o la redirección que observes). Valida: esquema https, sin credenciales en la URL, sin IP privada ni localhost, máximo de redirecciones, sin redirecciones a http.
3. Confirmación obligatoria: antes de descargar, muestra en un diálogo el dominio y la URL de destino completos y espera a que el usuario acepte. Si cancela, no se descarga nada.
4. Descarga: solo si la respuesta es un APK por Content-Type (application/vnd.android.package-archive u octet-stream) o Content-Disposition con .apk, y el archivo empieza con PK\x03\x04. Usa _guardar, verificar_apk y muestra la huella SHA-256 del certificado. Rechaza .xapk/.apks/.apkm con el mismo mensaje.
5. Si el destino devuelve text/html: NO busques enlaces .apk dentro del HTML. Muestra la URL y ofrece abrirla en el modo Web (Chromium aislado) existente.
6. Cancelación sin .part. Errores claros (código inexistente, destino caído, tiempo agotado).
7. En las pruebas NO descargues archivos de códigos reales: solo lee la página de información para comprobar el formato.
8. Pruebas con servidor falso: código válido, código inexistente, destino HTML (se ofrece modo Web), destino APK, destino http (rechazado), IP privada (rechazada), redirección en bucle, el usuario cancela la confirmación, firma inválida, no es APK.
9. Suite completa: "Ran N tests" y "OK" reales. Commit. Muestra `git status --short`, `git log --oneline -3` y `grep -n "aftvnews" apk_downloader.py`.

## Al final
Lista qué NO se pudo probar sin red real, y qué dijo go.aftvnews.com con curl.
