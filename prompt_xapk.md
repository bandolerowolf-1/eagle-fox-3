# TAREA: soporte de .xapk (extraer, verificar, fusionar y firmar) en el descargador de APKs

Haz primero `git add -A && git commit -m "respaldo antes de soporte xapk"`.
Lee COMPLETOS apk_downloader.py, web_apk_downloader.py y tests/test_apk_downloader_local.py. Reutiliza sus helpers (verificar_apk, sha256_archivo, nombre_seguro, clases de error). No reescribas lo que funciona.

## Reglas generales
- No añadas dependencias de Python (nada de curl_cffi, Playwright, requests, bs4).
- No toques tvremote.py, chatnet.py, interceptor.py, eagleclaw.py, browser.py ni nada del puente IPTV. No abras puertos ni escuches en 127.0.0.1.
- No inventes comandos ni opciones de herramientas externas: comprueba su `--help` real y su licencia antes de usarlas, y dime lo que encontraste. Lo no verificado va como constante con comentario "sin verificar".
- Textos honestos: "firma comprobada con apksigner", nunca "oficial" ni "verificado por el desarrollador".

## 1. Aceptar .xapk
- web_apk_downloader.py hoy rechaza .xapk/.apks/.apkm. Cambia SOLO .xapk: se acepta y se procesa con el flujo de abajo. .apks y .apkm siguen rechazados con explicación.
- La descarga debe validar que el archivo es un ZIP (PK\x03\x04) antes de procesarlo.

## 2. Extracción segura (en una carpeta temporal que se borra al terminar)
- Protección zip-slip: rechaza rutas absolutas, rutas con "..", enlaces simbólicos y nombres con caracteres raros.
- Topes: número máximo de archivos y tamaño total descomprimido (constantes); si se superan, error claro.
- Lee manifest.json si existe (solo como información). Identifica el APK base y las partes (splits). Rechaza si no hay un APK base o si algún .apk no empieza con PK\x03\x04.
- Si hay datos extra (carpeta Android/obb u otros), NO los copies a ningún lado: avisa que no se soportan y detén el proceso.

## 3. Verificación de las partes (antes de fusionar)
- Verifica con apksigner CADA APK (base y splits).
- Comprueba que TODAS comparten la misma huella de certificado SHA-256. Si difieren o alguna falla, borra todo y avisa.
- Muestra la huella ORIGINAL en el log. Si apksigner no está instalado, el proceso se detiene con "firma SIN verificar" (no se fusiona nada sin verificar).

## 4. Conservar las partes verificadas
- Guarda las partes verificadas en CARPETA_DESCARGAS/<paquete>/<version>/partes/ con nombres seguros, siempre, aunque la fusión falle después.

## 5. Fusión en un solo APK firmado (flujo por defecto para .xapk)
a. Solo si el paso 3 pasó completo.
b. Fusiona con una herramienta externa que el usuario YA tenga instalada (detecta con shutil.which; NO la descargues ni la incluyas en el proyecto ni en el .deb). Antes de integrarla comprueba su licencia y su interfaz real de línea de comandos y dime qué encontraste. Si no está instalada, no falles: deja las partes verificadas y explica cómo instalarla.
c. Firma el APK resultante con apksigner y una llave local de Eagle Fox:
   - Créala una sola vez con keytool en ~/.config/eaglefox/apk_signing.jks (directorio con permisos 700, archivo 600).
   - Contraseña generada al azar (secrets), guardada solo en ese directorio con permisos 600. Nunca en el repositorio, en el log, ni en el .deb. Añade ese directorio y *.jks a .gitignore.
   - Pasa la contraseña a apksigner/keytool sin ponerla en la línea de comandos si es posible (variable de entorno o archivo temporal con permisos 600 que se borra). Sin shell=True, siempre lista de argumentos.
   - Si falta keytool o apksigner: mensaje claro con `sudo apt install apksigner default-jre-headless`.
d. Verifica el resultado con apksigner verify y muestra la huella de la NUEVA firma junto a la huella ORIGINAL de las partes.
e. Avisos visibles al terminar: "Esta firma es de Eagle Fox, no del desarrollador. No se podrá actualizar encima de la versión de Play y algunas apps pueden fallar."
f. Nombre de salida: <paquete>_<version>_fusionado.apk en CARPETA_DESCARGAS/<paquete>/<version>/.
g. Si la fusión o la firma fallan: borra el resultado parcial y conserva las partes originales del paso 4.
h. Cancelación: si el usuario cancela, no deja archivos parciales ni la carpeta temporal.

## 6. UI
- Un interruptor "Fusionar y firmar .xapk" (activado por defecto). Si está desactivado, solo se guardan las partes verificadas.
- Mensajes de estado claros en la consola de la ventana: qué paso va, qué falló y qué quedó guardado. No cambies el tamaño ni el estilo de la ventana.

## 7. Pruebas (obligatorias)
Con .xapk falsos creados en el test (sin red), apksigner falso y herramienta de fusión falsa en el PATH, QT_QPA_PLATFORM=offscreen, HOME temporal:
- zip-slip, ruta absoluta, enlace simbólico, demasiados archivos, tamaño excesivo;
- sin APK base, APK corrupto, archivo que no es ZIP;
- partes con huellas de certificado distintas (se borra todo);
- apksigner ausente (se detiene, "firma SIN verificar");
- caso válido completo (extrae, verifica, fusiona, firma, verifica, nombre de salida);
- herramienta de fusión ausente (quedan las partes verificadas);
- fusión que falla (se limpia lo parcial);
- keytool ausente;
- permisos 700/600 de la llave y que la contraseña nunca aparezca en el log, en la línea de comandos ni dentro del repositorio;
- cancelación sin parciales.
Ejecuta TODA la suite y reporta resultados reales. Al final lista qué NO se pudo probar sin un .xapk real y sin la herramienta de fusión real.
