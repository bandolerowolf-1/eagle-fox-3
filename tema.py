#!/usr/bin/env python3
import sys
from pathlib import Path
import skins

FLAG = Path.home() / ".config" / "eaglefox" / "tema.txt"

if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "lista"):
    print(f"Tema fijo actual: {skins.obtener_tema_actual()}")
    print("Disponibles:", ", ".join(skins.TEMAS_DISPONIBLES))
    print("Uso: python3 tema.py <nombre_del_tema>")
    sys.exit(0)

nuevo = sys.argv[1].strip().lower()
if nuevo not in skins.TEMAS_DISPONIBLES:
    print(f"Tema '{nuevo}' no existe. Disponibles:", ", ".join(skins.TEMAS_DISPONIBLES))
    sys.exit(1)

FLAG.parent.mkdir(parents=True, exist_ok=True)
FLAG.write_text(nuevo, encoding="utf-8")
print(f"OK: Tema fijado en '{nuevo}'. Reinicia Eagle Fox para aplicarlo.")
