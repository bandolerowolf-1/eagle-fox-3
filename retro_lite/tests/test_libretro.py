import os, struct, sys, tempfile, zipfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from retro_lite.libretro import Core, CoreError, BTN, PIXEL_XRGB8888

here = os.path.dirname(os.path.abspath(__file__))
so = os.path.join(here, "testcore_libretro.so")
tmp = tempfile.mkdtemp()
rom = os.path.join(tmp, "juego.bin")
open(rom, "wb").write(bytes([0x7F]) + b"resto de la rom")

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    print(("  OK   " if cond else "  FALLA"), name, extra)
    ok += cond; fail += (not cond)

def px(core, x, y):
    data, w, h, pitch = core.frame
    return struct.unpack_from("<I", data, y * pitch + x * 4)[0]

print("== carga e info")
c = Core(so, os.path.join(tmp, "sys"), os.path.join(tmp, "saves"))
check("nombre/version", (c.name, c.version) == ("TestCore", "0.1"), f"{c.name} {c.version}")
check("extensiones", c.extensions == ["bin", "zip"], str(c.extensions))
check("formato de pixel XRGB8888 negociado", c.pixel_format == PIXEL_XRGB8888)
c.load_game(rom)
check("geometria 160x144", (c.av.geometry.base_width, c.av.geometry.base_height) == (160, 144))
check("fps 60 / audio 44100", (c.fps, c.sample_rate) == (60.0, 44100.0))
check("aspecto ~1.111", abs(c.aspect - 160/144) < 1e-3, f"{c.aspect:.4f}")

print("== video")
c.run()
data, w, h, pitch = c.frame
check("cuadro recibido", (w, h, pitch, len(data)) == (160, 144, 640, 640 * 144))
check("el core vio el contenido de la ROM (azul=0x7F)", (px(c, 100, 100) & 0xFF) == 0x7F, hex(px(c, 100, 100)))
check("cuadrado blanco en (10,10)", px(c, 12, 12) == 0xFFFFFFFF, hex(px(c, 12, 12)))

print("== audio")
a = c.pop_audio()
check("735 frames estereo int16 = 2940 bytes", len(a) == 735 * 4, str(len(a)))
check("el buffer se vacia", c.pop_audio() == b"")

print("== entrada")
c.buttons = {BTN["RIGHT"], BTN["DOWN"]}
for _ in range(5): c.run()
check("cuadrado se movio a la derecha/abajo (x,y=20)", px(c, 22, 22) == 0xFFFFFFFF and px(c, 12, 12) != 0xFFFFFFFF)
c.buttons = set()
c.run()
check("sin botones, se queda quieto", px(c, 22, 22) == 0xFFFFFFFF)

print("== estados guardados")
c.buttons = {BTN["LEFT"]}
check("save_state", c.save_state(0))
for _ in range(3): c.run()
check("se movio a la izquierda (x=14)", px(c, 16, 22) == 0xFFFFFFFF)
check("load_state", c.load_state(0))
c.buttons = set(); c.run()
check("estado restaurado (x=20)", px(c, 22, 22) == 0xFFFFFFFF)
check("load_state de ranura vacia devuelve False", c.load_state(5) is False)

print("== SRAM")
check("save_sram", c.save_sram())
check("archivo .srm de 8 bytes", os.path.getsize(os.path.join(tmp, "saves", "juego.srm")) == 8)

print("== zip")
zp = os.path.join(tmp, "juego.zip")
with zipfile.ZipFile(zp, "w") as z:
    z.writestr("leeme.txt", "hola"); z.writestr("dentro.bin", bytes([0x11]) + b"x")
c.close()
c2 = Core(so, os.path.join(tmp, "sys"), os.path.join(tmp, "saves"))
c2.load_game(zp); c2.run()
check("zip con core que lo declara: se entrega tal cual (primer byte 'P'=0x50)", (px(c2, 100, 100) & 0xFF) == 0x50, hex(px(c2, 100, 100)))
c2.close()
# el .zip ya figura en las extensiones del core: se pasa tal cual (el core decide)
c2 = Core(so, os.path.join(tmp, "sys"), os.path.join(tmp, "saves"))
c2.extensions = ["bin"]   # simula un core que NO entiende zip
c2.load_game(zp); c2.run()
check("zip con core que no lo entiende: se extrae", (px(c2, 100, 100) & 0xFF) == 0x11)
c2.close()

print("== errores")
try: Core(os.path.join(tmp, "nope.so"), tmp, tmp); check("core inexistente", False)
except CoreError as e: check("core inexistente -> CoreError", True)
bad = os.path.join(tmp, "malo.so"); open(bad, "wb").write(b"no soy una libreria")
try: Core(bad, tmp, tmp); check("core corrupto", False)
except CoreError: check("core corrupto -> CoreError", True)
c3 = Core(so, tmp, tmp)
try: c3.load_game(os.path.join(tmp, "no.bin")); check("rom inexistente", False)
except CoreError: check("rom inexistente -> CoreError", True)
vacio = os.path.join(tmp, "vacio.bin"); open(vacio, "wb").close()
try: c3.load_game(vacio); check("rom vacia", False)
except CoreError: check("rom vacia rechazada por el core -> CoreError", True)

print(f"\n{ok} bien, {fail} mal")
sys.exit(1 if fail else 0)
