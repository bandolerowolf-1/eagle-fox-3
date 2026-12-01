#!/usr/bin/env python3
"""Parche para el Omnibox de widgets.py (barra de direcciones que se borra al escribir).

Uso:  python patch_omnibox.py            (parchea ./widgets.py y deja widgets.py.bak)
      python patch_omnibox.py ruta.py    (parchea otro archivo)

Si algún bloque no coincide EXACTO, no toca nada y te dice cuál falló.
"""
import shutil
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "widgets.py")
text = path.read_text(encoding="utf-8")

REPLACEMENTS = [
    # 1) el completer: usar el texto elegido y guardar referencias
    (
        """        comp.activated.connect(lambda _t: self.submitted.emit(self.edit.text()))
        self.edit.setCompleter(comp)
""",
        """        comp.activated.connect(lambda t: self.submitted.emit(t if isinstance(t, str) else self.edit.text()))
        self.edit.setCompleter(comp)
        self._comp = comp
        self._pending_suggestions = None
""",
    ),
    # 2) no seleccionar todo cuando el foco vuelve del popup; vaciar sugerencias pendientes al salir
    (
        """                if ev.reason() != Qt.FocusReason.MouseFocusReason:
                    self.edit.selectAll()
            elif ev.type() == QEvent.Type.FocusOut:
                self._set_focused(False)
""",
        """                if ev.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                   Qt.FocusReason.ShortcutFocusReason):
                    self.edit.selectAll()
            elif ev.type() == QEvent.Type.FocusOut:
                self._set_focused(False)
                self._flush_suggestions()
""",
    ),
    # 3) no tocar el modelo mientras el usuario escribe
    (
        """    def set_suggestions(self, items: list[str]) -> None:
        self._model.setStringList(items)
""",
        """    def _typing(self) -> bool:
        comp = getattr(self, "_comp", None)
        return self.edit.hasFocus() or (comp is not None and comp.popup().isVisible())

    def set_suggestions(self, items: list[str]) -> None:
        if self._typing():
            self._pending_suggestions = items  # no reiniciar el modelo mientras se escribe
            return
        self._model.setStringList(items)

    def _flush_suggestions(self) -> None:
        pending = getattr(self, "_pending_suggestions", None)
        comp = getattr(self, "_comp", None)
        if pending is not None and not (comp is not None and comp.popup().isVisible()):
            self._model.setStringList(pending)
            self._pending_suggestions = None
""",
    ),
    # 4) set_url: no pisar lo que el usuario esta escribiendo
    (
        """        if not self.edit.hasFocus():
            self.edit.setText(url)
""",
        """        if not self._typing():
            self.edit.setText(url)
""",
    ),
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
