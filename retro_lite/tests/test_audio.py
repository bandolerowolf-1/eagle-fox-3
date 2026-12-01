import os, sys, types, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from retro_lite.audio import RingBuffer, AudioOutput

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    print(("  OK   " if cond else "  FALLA"), name, extra); ok += cond; fail += (not cond)

print("== RingBuffer")
r = RingBuffer(100)
r.write(b"A" * 60); r.write(b"B" * 60)
check("tope: se descarta lo mas viejo", len(r) == 100)
out = r.read(100)
check("lo que queda es lo mas nuevo (40 A + 60 B)", out == b"A" * 40 + b"B" * 60)
check("lectura con buffer vacio rellena con silencio", r.read(8) == b"\x00" * 8)
r.write(b"xy"); out = r.read(5)
check("lectura parcial: datos + silencio, siempre n bytes", out == b"xy\x00\x00\x00" and len(out) == 5)

print("== hilos (productor/consumidor)")
r = RingBuffer(1 << 20); stop = False
def prod():
    for _ in range(2000): r.write(b"z" * 100)
t = threading.Thread(target=prod); t.start()
got = 0
while t.is_alive() or len(r):
    got += len(r.read(257).rstrip(b"\x00"))
t.join()
check("sin perdida ni corrupcion entre hilos", got == 2000 * 100, str(got))

print("== sin ningun backend")
a = AudioOutput(44100)
check("backend None y 2 errores explicados", a.backend is None and len(a.errors) == 2, str(a.errors))
a.write(b"\x00" * 100); a.close()
check("write/close sin backend no fallan", True)

print("== miniaudio simulado")
class FakeDev:
    def __init__(self, **kw): self.kw = kw; self.closed = False
    def start(self, gen):
        self.gen = gen
        self.pulled = [gen.send(n) for n in (512, 1024, 256)]  # como haria el hilo de audio
    def close(self): self.closed = True
fake = types.ModuleType("miniaudio")
fake.PlaybackDevice = FakeDev
fake.SampleFormat = types.SimpleNamespace(SIGNED16="s16")
sys.modules["miniaudio"] = fake
a = AudioOutput(44100)
check("elige miniaudio", a.backend == "miniaudio", str(a.errors))
check("pide 16 bits estereo a 44100", a._dev.kw == dict(output_format="s16", nchannels=2, sample_rate=44100), str(a._dev.kw))
check("sin datos: entrega silencio del tamano exacto (frames*4)",
      [len(x) for x in a._dev.pulled] == [2048, 4096, 1024] and all(set(x) == {0} for x in a._dev.pulled))
a.write(bytes([7]) * 4000)
chunk = a._dev.gen.send(500)
check("con datos: entrega 500 frames = 2000 bytes reales", len(chunk) == 2000 and set(chunk) == {7})
chunk = a._dev.gen.send(1000)
check("lo que falta se rellena con silencio (2000 reales + 2000 ceros)",
      len(chunk) == 4000 and chunk[:2000] == bytes([7]) * 2000 and set(chunk[2000:]) == {0})
dev = a._dev; a.close()
check("close cierra el dispositivo", dev.closed and a.backend is None)

print(f"\n{ok} bien, {fail} mal"); sys.exit(1 if fail else 0)
