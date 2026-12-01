"""Salida de audio del frontend, independiente de que Qt traiga QtMultimedia.

Orden de intento:
  1. QtMultimedia (QAudioSink), si el Qt instalado lo trae.
  2. miniaudio (pip install miniaudio): wheel con el codigo incluido, sin
     librerias del sistema, para Linux, Windows y macOS.
  3. Sin audio. `AudioOutput.errors` dice por que no hubo ninguno.

El core entrega PCM estereo de 16 bits (little endian).
"""
from __future__ import annotations

import threading


class RingBuffer:
    """Cola de bytes con tope. Segura entre hilos (miniaudio lee desde otro hilo)."""

    def __init__(self, max_bytes: int) -> None:
        self.max = max_bytes
        self._buf = bytearray()
        self._lock = threading.Lock()

    def write(self, data: bytes) -> None:
        with self._lock:
            self._buf += data
            extra = len(self._buf) - self.max
            if extra > 0:
                extra = (extra + 3) // 4 * 4  # no partir un cuadro estereo
                del self._buf[:extra]  # se descarta lo MAS VIEJO: menos retraso

    def read(self, n: int) -> bytes:
        """Devuelve exactamente n bytes; si faltan, rellena con silencio."""
        with self._lock:
            out = bytes(self._buf[:n])
            del self._buf[:n]
        if len(out) < n:
            out += b"\x00" * (n - len(out))
        return out

    def __len__(self) -> int:
        with self._lock:
            return len(self._buf)


class AudioOutput:
    FRAME = 4  # 2 canales x 2 bytes

    def __init__(self, sample_rate: float, latency_ms: int = 200) -> None:
        self.rate = int(sample_rate)
        self.backend: str | None = None
        self.errors: list[str] = []
        self._sink = None
        self._io = None
        self._dev = None
        self._ring = RingBuffer(self.rate * self.FRAME * latency_ms // 1000)
        self._latency_ms = latency_ms
        for name, start in (("miniaudio", self._start_miniaudio),):
            try:
                start()
                self.backend = name
                break
            except Exception as e:
                self.errors.append(f"{name}: {e}")

    # --------------------------------------------------------------- miniaudio
    def _start_miniaudio(self) -> None:
        import miniaudio

        ring = self._ring
        frame = self.FRAME

        def stream():
            required = yield b""  # el primer valor enviado es cuantos frames pide
            while True:
                required = yield ring.read(required * frame)

        gen = stream()
        next(gen)  # prepara el generador
        dev = miniaudio.PlaybackDevice(
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=2,
            sample_rate=self._device_rate(),
            buffersize_msec=50,
        )
        dev.start(gen)
        self._dev = dev

    def _device_rate(self) -> int:
        """Frecuencia estandar mas cercana (<=1%): miniaudio falla con 47994 Hz."""
        std = (8000, 11025, 16000, 22050, 32000, 44100, 48000, 88200, 96000)
        best = min(std, key=lambda r: abs(r - self.rate))
        return best if abs(best - self.rate) / self.rate <= 0.01 else self.rate

    # --------------------------------------------------------------------- uso
    def write(self, pcm: bytes) -> None:
        if not pcm:
            return
        if self.backend == "QtMultimedia":
            if self._sink.bytesFree() >= len(pcm):  # si va lleno, se descarta
                self._io.write(pcm)
        elif self.backend == "miniaudio":
            self._ring.write(pcm)

    def buffered(self) -> int:
        """Bytes de audio que aun no se han reproducido."""
        if self.backend == "miniaudio":
            return len(self._ring)
        if self.backend == "QtMultimedia":
            return max(0, self._sink.bufferSize() - self._sink.bytesFree())
        return 0

    def close(self) -> None:
        try:
            if self._sink is not None:
                self._sink.stop()
            if self._dev is not None:
                self._dev.close()
        except Exception:
            pass
        self._sink = self._io = self._dev = None
        self.backend = None
