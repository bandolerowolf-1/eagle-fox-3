# TAREA: dejar apk_downloader.py como descargador potente con fuentes oficiales y open source

Lee apk_downloader.py y tests/test_apk_downloader_local.py COMPLETOS. Antes: `git add -A && git commit -m "respaldo antes de v2 descargador"`. Reutiliza los helpers existentes (_abrir, _trozos, _guardar, _verificar, verificar_apk, nombre_seguro, sha256_archivo, clases de error). No reescribas lo que funciona. Solo https, sin redirecciones a http, destino CARPETA_DESCARGAS/<paquete>/, cancelación sin dejar .part. No inventes URLs ni campos: lo no verificado va como constante con comentario "sin verificar". No afirmes que probaste contra servidores reales si no lo hiciste. NO agregues adb, emuladores ni nada de Android.

## 1. Quitar
- Modo Web (WebApkDownloader, combos web-apkpure y web-apkmirror, CHROME_USER_AGENT, imports de QtWebEngine que solo ese modo usaba) y sus pruebas.
- La fuente "Aurora Store (oficial)" (descargar_aurora_store, AURORA_STORE_REPO) y su botón de Play Store web.
- No agregar APKMirror, APKPure, Uptodown, Accrescent ni Aptoide.

## 2. Quitar F-Droid (decisión del usuario)
Elimina del combo, del Automático, de los textos y de las pruebas toda la ruta de F-Droid directo: descargar_fdroid, version_fdroid, _pagina_fdroid, _seleccionar_datos_api, _EnlacesApk, FDROID_API_URL, FDROID_PAGE_URL, FDROID_REPO_URL y su validación de entrada (extraer_package_id puede seguir aceptando enlaces de f-droid.org/packages/<id> solo para extraer el ID, que luego se busca en IzzyOnDroid). CONSERVA la función genérica de repos tipo F-Droid (_leer_indice_fdroid, descargar_repo_fdroid, _descargar_apk_indice, _seleccionar_datos_indice) porque IzzyOnDroid la usa. Antes de borrar nada, confirma con grep qué otras funciones usan lo que vas a quitar.

IzzyOnDroid es ahora la fuente principal de repositorio. Como nunca se ha probado contra el servidor real, haz con curl una comprobación real de https://apt.izzysoft.de/fdroid/repo/index-v1.jar (descarga, abre con unzip -l y mira las claves de primer nivel de index-v1.json y los campos de un paquete real como org.fdroid.fdroid o similar). Basa el código en lo observado y muestra la salida real en tu reporte. Si el campo apkName no existe o el patrón de URL del APK es distinto, corrígelo según lo observado; no lo supongas.

## 3. Fuentes finales del combo
Automático (default), IzzyOnDroid, GitHub/GitLab Releases, Sitio Web Oficial Directo, Google Play con cuenta propia (manual, nunca en Automático).
Automático: github/gitlab o usuario/proyecto -> Releases; ID de paquete -> IzzyOnDroid. Si falla firma/hash o cancelan, se detiene.

## 4. Sitio Web Oficial Directo
Catálogo SITIOS_OFICIALES como constante ("URLs sin verificar"). Solo URL directa a un .apk (o JSON con la URL). Si el servidor responde HTML, error claro y no se guarda nada. Acepta una URL https directa a .apk pegada por el usuario. Valida PK\x03\x04 y _verificar. Si no estás seguro de una URL oficial, déjala comentada.

## 5. Google Play con cuenta propia
- `playstoreapi` y `gpsoauth` (importación perezosa; si faltan, mensaje con el pip install, sin romper el resto).
- Sin Flask, sin abrir puertos (8080 ya lo usa Eagle Fox).
- Botón "Iniciar sesión Google Play": correo y contraseña (o contraseña de aplicación) con campo oculto (EchoMode.Password). gpsoauth.perform_master_login -> aas_token. Nunca guardar ni mostrar la contraseña.
- Guarda solo email + aas_token + android_id aleatorio (16 hex, generado la primera vez) en ~/.config/eaglefox/play_auth.json con permisos 600 (directorio 700). Botón "Cerrar sesión" que lo borra. Aviso en la ventana: "Usa una cuenta secundaria; Google puede suspender cuentas que usan clientes no oficiales."
- Perfil de dispositivo: antes falló con "No section: 'oriole'". Lee los perfiles que trae realmente el paquete playstoreapi instalado y usa uno que exista; si ninguno, error claro.
- Solo APK único: si hay splits, no los descargues y avisa. Valida PK\x03\x04 y _verificar.
- 403/cuenta bloqueada/login fallido: mensaje claro sin traceback.

## 6. Verificación y mensajes
- Si apksigner no está instalado (verificar_apk devuelve None), el mensaje final debe decir "firma SIN verificar", nunca "verificado".
- Muestra siempre la huella SHA-256 del certificado cuando apksigner la dé.
- Rechaza .xapk, .apks y .apkm con explicación.
- Título y textos sin "anónimo" ni "oficial" donde no sea cierto.
- Mueve CARPETA_DESCARGAS.mkdir fuera del import (créala al usarla).

## 7. UI
Actualiza placeholders, texto de ayuda y validación por fuente. No cambies el estilo.

## 8. Pruebas
Amplía tests/test_apk_downloader_local.py con servidores HTTP locales falsos (apksigner falso en el PATH, QT_QPA_PLATFORM=offscreen, HOME temporal, gpsoauth/playstoreapi simulados). Quita las pruebas del modo web, Aurora y F-Droid. Cubre: Izzy con la estructura real del índice que observaste, paquete ausente en Izzy, Automático (Releases / Izzy / ninguno), hash incorrecto, firma inválida (no pasa a otra fuente), cancelar sin .part, ID con ../, sitio oficial que devuelve HTML, .xapk rechazado, permisos 600, contraseña nunca en log ni en disco, Play con splits, la ventana. Ejecuta TODA la suite y repórtame resultados reales. Haz pruebas REALES con IzzyOnDroid (un paquete que exista en su índice) y un repo de GitHub, y muestra la salida. Al final lista qué NO se probó contra servidores reales.
