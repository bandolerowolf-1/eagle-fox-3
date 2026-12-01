#!/usr/bin/env python3
"""Parche para addon_store_dialog.py (Tienda de complementos).

Con Qt < 6.10 (sin extensiones de Chromium):
  - Muestra las tarjetas del catalogo de tipo "local" (dark-mode, clear-urls, youtube-adblock),
    que antes quedaban ocultas aunque funcionan.
  - Oculta las secciones "Chrome Web Store" y "archivo .zip/.crx", que en esa version solo
    responden "no se puede", y pone un aviso.
Con Qt >= 6.10 todo queda como antes.

Uso:  python patch_store.py            (parchea ./addon_store_dialog.py y deja .bak)
      python patch_store.py ruta.py

Si algun bloque no coincide EXACTO, no toca nada y te dice cual fallo.
"""
import shutil
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "addon_store_dialog.py")
text = path.read_text(encoding="utf-8")

# Bloque original de las dos secciones que no funcionan sin soporte de Chromium
WS_OLD = '''        lay.addWidget(QLabel("Instalar desde la Chrome Web Store"))
        row = QHBoxLayout()
        self.ws_edit = QLineEdit()
        self.ws_edit.setPlaceholderText("Pega el enlace o el ID de la extensión")
        self.ws_btn = QPushButton("Instalar")
        self.ws_btn.clicked.connect(self._install_webstore)
        self.ws_edit.returnPressed.connect(self._install_webstore)
        row.addWidget(self.ws_edit, 1)
        row.addWidget(self.ws_btn)
        lay.addLayout(row)
        warn = QLabel("Solo funcionan las extensiones Manifest V3, y Qt implementa una parte de la API chrome.*: "
                      "algunas no harán todo lo que hacen en Chrome.")
        warn.setObjectName("muted")
        warn.setWordWrap(True)
        lay.addWidget(warn)

        lay.addWidget(QLabel("O instala desde un archivo .zip / .crx o una carpeta con manifest.json"))
        frow = QHBoxLayout()
        self.file_edit = QLineEdit()
        self.file_edit.setPlaceholderText("Ruta del archivo o de la carpeta de la extensión")
        self.file_edit.returnPressed.connect(self._install_file)
        b_file = QPushButton("Archivo…")
        b_file.clicked.connect(self._browse_file)
        b_dir = QPushButton("Carpeta…")
        b_dir.clicked.connect(self._browse_dir)
        self.file_btn = QPushButton("Instalar")
        self.file_btn.clicked.connect(self._install_file)
        frow.addWidget(self.file_edit, 1)
        for b in (b_file, b_dir, self.file_btn):
            frow.addWidget(b)
        lay.addLayout(frow)
'''

WS_INDENTED = "".join(("    " + ln if ln.strip() else ln) for ln in WS_OLD.splitlines(True))
WS_NEW = (
    "        if hub.supported:\n"
    + WS_INDENTED
    + '''        else:
            note = QLabel("Con esta versión de Qt solo se instalan addons .user.js / .css del catálogo de arriba. "
                          "Para otros, usa Configuración → Complementos → Abrir carpeta de addons.")
            note.setObjectName("muted")
            note.setWordWrap(True)
            lay.addWidget(note)
'''
)

REPLACEMENTS = [
    # 1) constante con los tipos que funcionan sin extensiones de Chromium
    (
        "\n\nclass AddonStoreDialog(QDialog):\n",
        '\n\n_LOCAL_KINDS = ("userscript", "local")  # funcionan sin extensiones de Chromium\n\n\nclass AddonStoreDialog(QDialog):\n',
    ),
    # 2) tarjetas: no esconder los addons "local"
    (
        '            if item.kind != "userscript" and not hub.supported:\n',
        '            if item.kind not in _LOCAL_KINDS and not hub.supported:\n',
    ),
    # 3) instalar: no bloquear los addons "local"
    (
        '        if item.kind != "userscript" and not self.ctx.hub.supported:\n',
        '        if item.kind not in _LOCAL_KINDS and not self.ctx.hub.supported:\n',
    ),
    # 4) al terminar: tratar "local" igual que "userscript"
    (
        '        if kind == "userscript":\n',
        '        if kind in _LOCAL_KINDS:\n',
    ),
    # 5) ocultar las secciones que no funcionan sin soporte de Chromium
    (WS_OLD, WS_NEW),
]

for i, (old, _new) in enumerate(REPLACEMENTS, 1):
    n = text.count(old)
    if n != 1:
        print(f"[ERROR] bloque {i}: se esperaba 1 coincidencia exacta y hay {n}. No se modificó nada.")
        sys.exit(1)

backup = path.with_name(path.name + ".bak")
shutil.copy2(path, backup)
for old, new in REPLACEMENTS:
    text = text.replace(old, new)
path.write_text(text, encoding="utf-8")
print(f"OK: {len(REPLACEMENTS)} bloques parchados en {path}. Respaldo: {backup}")
