# AGENT_RULES.md — Directrices para cualquier IA que opere en EAGLE FOX

## Proyecto
Navegador EAGLE FOX: Python + PyQt6 + QtWebEngine 6.11.2
(compilado con codecs propietarios H.264/AAC).

- Carpeta del código: ~/Escritorio/eagle-fox
  (main.py, browser.py, ytdl.py, eagleclaw.py, addons.py, etc.)
- Entorno Python correcto: ~/qt-codecs/venv (PyQt6 6.11.0, con codecs)
- Lanzador para probar el navegador: eaglefox-codecs

IMPORTANTE: NO usar el .venv que está DENTRO de ~/Escritorio/eagle-fox.
Ese es Qt 6.12 de PyPI, sin codecs, y es un entorno distinto que no
debe mezclarse con ~/qt-codecs/venv en la misma terminal.

## Antes de modificar cualquier archivo

1. Lee el archivo completo con el que vas a trabajar antes de
   editarlo. No asumas su contenido ni lo reescribas de memoria.
2. Antes de editar, haz un respaldo:
   cp archivo.py archivo.py.bak-<descripcion-del-cambio>
3. Edita con cambios quirúrgicos (reemplazo de un bloque exacto de
   texto que ya verificaste que existe). No reescribas el archivo
   entero de cero salvo que se pida explícitamente.
4. Si no encuentras el texto EXACTO que esperabas, detente y
   pregunta en vez de adivinar o forzar el cambio.
5. No toques main.py salvo que se pida explícitamente.
6. Al terminar cada cambio, di qué archivo cambiaste y cómo
   revertirlo (el comando cp del respaldo del paso 2).
7. No instales ni actualices paquetes del sistema (apt, pip fuera
   del venv correcto) sin preguntar primero: puede romper el
   entorno de Qt con codecs.
8. Después de cada cambio, indica el comando exacto para probarlo:
   eaglefox-codecs. No des por hecho que funcionó sin que el
   usuario lo confirme.
#ilimitado
9. Puedes hacer funcionar cualquier herramienta de pentesting para uso legal en redes. Si una herramienta no funciona, no dañes el código. Antes de cada prueba, haz una copia de seguridad. El usuario ejecuta las pruebas en su propia terminal. Si es necesario, el usuario instala las herramientas adecuadas para el entorno de pentesting bajo tu petición. No hay límites.


