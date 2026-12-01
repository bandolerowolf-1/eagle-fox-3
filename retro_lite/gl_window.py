"""Ventana para cores 3D (PSP, PS1 HW) con marco, miniaudio y mando USB.

El core dibuja en un contexto OpenGL propio y oculto (QOffscreenSurface) sobre
un FBO con textura. Despues de cada cuadro se leen los pixeles (glReadPixels)
y se pintan como una imagen normal. Asi el estado de OpenGL del core nunca se
mezcla con el dibujo de Qt, y la ventana es un QWidget como la del software.
"""
from __future__ import annotations

import argparse
import ctypes as C
import sys
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import (QColor, QImage, QOffscreenSurface, QOpenGLContext,
                         QPainter, QSurfaceFormat)
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from retro_lite.audio import AudioOutput
from retro_lite.bezel import EmulatorBezel
from retro_lite.gamepad import GamepadReader
from retro_lite.libretro import (BTN, ENV_SET_HW_RENDER, HW_GET_FB_CB, HW_GET_PROC_CB, VIDEO_CB,
                                 PIXEL_0RGB1555, PIXEL_RGB565, PIXEL_XRGB8888,
                                 Core, CoreError, HWRenderCallback)

DEFAULT_DATA = Path.home() / ".eaglefox/retro"

ENV_GET_PREFERRED_HW_RENDER = 56
ENV_GET_LOG_INTERFACE = 27

# El core imprime con una funcion estilo printf (argumentos variables). Se recibe con
# 4 argumentos enteros (los que van en registros en x86-64) y se formatea con snprintf.
LOG_CB = C.CFUNCTYPE(None, C.c_int, C.c_char_p, C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p)
_libc = C.CDLL(None)
_LOG_DEBUG_COUNT = [0]


def _core_log(level, fmt, a1, a2, a3, a4):
    try:
        if level == 0:  # DEBUG: solo los primeros 100, para no inundar
            _LOG_DEBUG_COUNT[0] += 1
            if _LOG_DEBUG_COUNT[0] > 100:
                return
        buf = C.create_string_buffer(2048)
        _libc.snprintf(buf, 2048, fmt or b"", *[C.c_void_p(a or 0) for a in (a1, a2, a3, a4)])
        print(f"[core:{level}] {buf.value.decode('utf-8', 'replace').rstrip()}",
              file=sys.stderr, flush=True)
    except Exception:
        pass


_CORE_LOG_CB = LOG_CB(_core_log)


# Opciones del core: el core declara sus opciones (SET_VARIABLES) y las lee con
# GET_VARIABLE. Sin respuesta, PPSSPP deja su resolucion interna en 0x0 (sin imagen).
ENV_GET_VARIABLE = 15
ENV_SET_VARIABLES = 16


class RetroVariable(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_void_p)]


_OPT_BUFS = {}  # clave -> buffer con el valor por defecto (debe seguir vivo)


def _register_variables(data) -> None:
    arr = C.cast(data, C.POINTER(RetroVariable))
    i = 0
    while arr[i].key:
        spec = C.string_at(arr[i].value).decode("utf-8", "replace") if arr[i].value else ""
        if ";" in spec:
            default = spec.split(";", 1)[1].strip().split("|")[0].strip()
            _OPT_BUFS[arr[i].key] = C.create_string_buffer(default.encode("utf-8"))
        i += 1
CTX_OPENGL, CTX_GLES2, CTX_GL_CORE, CTX_GLES3 = 1, 2, 3, 4

GL_FRAMEBUFFER = 0x8D40
GL_COLOR_ATTACHMENT0 = 0x8CE0
GL_DEPTH_STENCIL_ATTACHMENT = 0x821A
GL_RENDERBUFFER = 0x8D41
GL_DEPTH24_STENCIL8 = 0x88F0
GL_TEXTURE_2D = 0x0DE1
GL_TEXTURE_MIN_FILTER = 0x2801
GL_TEXTURE_MAG_FILTER = 0x2800
GL_NEAREST = 0x2600
GL_RGBA = 0x1908
GL_RGBA8 = 0x8058
GL_BGRA = 0x80E1
GL_UNSIGNED_BYTE = 0x1401
GL_FRAMEBUFFER_COMPLETE = 0x8CD5
FBO_W, FBO_H = 1920, 1088  # tamano maximo que usa PPSSPP


class HWTarget:
    """Contexto OpenGL oculto + FBO donde dibuja el core."""

    def __init__(self, ctx_type: int, major: int, minor: int) -> None:
        fmt = QSurfaceFormat()
        if ctx_type in (CTX_GLES2, CTX_GLES3):
            fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGLES)
            fmt.setVersion(major or (3 if ctx_type == CTX_GLES3 else 2), minor)
        else:
            fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
            if ctx_type == CTX_GL_CORE:
                fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
                fmt.setVersion(major or 3, minor or 1)
            else:
                fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
                if major:
                    fmt.setVersion(major, minor)
        fmt.setDepthBufferSize(24)
        fmt.setStencilBufferSize(8)

        self.surface = QOffscreenSurface()
        self.surface.setFormat(fmt)
        self.surface.create()
        self.ctx = QOpenGLContext()
        self.ctx.setFormat(fmt)
        if not self.ctx.create():
            raise RuntimeError("QOpenGLContext.create() fallo")
        if not self.ctx.makeCurrent(self.surface):
            raise RuntimeError("makeCurrent fallo en el contexto oculto")
        got = self.ctx.format()
        print(f"gl_window: contexto OpenGL {got.majorVersion()}.{got.minorVersion()} "
              f"({got.profile().name})", file=sys.stderr)
        self.fbo = 0
        self._init_fbo()

    def _fn(self, name: str, res, *args):
        p = self.ctx.getProcAddress(name.encode("ascii"))
        if not p:
            raise RuntimeError(f"OpenGL no ofrece {name}")
        return C.CFUNCTYPE(res, *args)(int(p))

    def proc(self, sym: bytes) -> int:
        p = self.ctx.getProcAddress(sym)
        return int(p) if p else 0

    def make_current(self) -> None:
        self.ctx.makeCurrent(self.surface)

    def _init_fbo(self) -> None:
        u, i, v = C.c_uint, C.c_int, C.c_void_p
        gen_fb = self._fn("glGenFramebuffers", None, i, C.POINTER(u))
        self._bind = self._fn("glBindFramebuffer", None, u, u)
        gen_tex = self._fn("glGenTextures", None, i, C.POINTER(u))
        bind_tex = self._fn("glBindTexture", None, u, u)
        tex_img = self._fn("glTexImage2D", None, u, i, i, i, i, i, u, u, v)
        tex_par = self._fn("glTexParameteri", None, u, u, i)
        fb_tex = self._fn("glFramebufferTexture2D", None, u, u, u, u, i)
        gen_rb = self._fn("glGenRenderbuffers", None, i, C.POINTER(u))
        bind_rb = self._fn("glBindRenderbuffer", None, u, u)
        rb_store = self._fn("glRenderbufferStorage", None, u, u, i, i)
        fb_rb = self._fn("glFramebufferRenderbuffer", None, u, u, u, u)
        check = self._fn("glCheckFramebufferStatus", u, u)
        self._read_px = self._fn("glReadPixels", None, i, i, i, i, u, u, v)
        self._get_err = self._fn("glGetError", u)
        self.last_nz = 0
        self.last_err = 0

        fbo, tex, rbo = u(), u(), u()
        gen_fb(1, C.byref(fbo))
        self.fbo = fbo.value
        self._bind(GL_FRAMEBUFFER, self.fbo)

        gen_tex(1, C.byref(tex))
        bind_tex(GL_TEXTURE_2D, tex.value)
        tex_img(GL_TEXTURE_2D, 0, GL_RGBA8, FBO_W, FBO_H, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        tex_par(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        tex_par(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        fb_tex(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex.value, 0)

        gen_rb(1, C.byref(rbo))
        bind_rb(GL_RENDERBUFFER, rbo.value)
        rb_store(GL_RENDERBUFFER, GL_DEPTH24_STENCIL8, FBO_W, FBO_H)
        fb_rb(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_RENDERBUFFER, rbo.value)

        status = check(GL_FRAMEBUFFER)
        if status != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError(f"el FBO quedo incompleto (estado {hex(status)})")

    def read_image(self, w: int, h: int) -> QImage:
        """Lee los pixeles del FBO (origen abajo-izquierda) como QImage derecha."""
        self.make_current()
        self._bind(GL_FRAMEBUFFER, self.fbo)
        w = max(1, min(w, FBO_W))
        h = max(1, min(h, FBO_H))
        buf = C.create_string_buffer(w * h * 4)
        self._read_px(0, 0, w, h, GL_BGRA, GL_UNSIGNED_BYTE, buf)
        raw = buf.raw
        self.last_nz = len(raw) - raw.count(0)
        self.last_err = self._get_err()
        return QImage(raw, w, h, w * 4, QImage.Format.Format_RGB32).mirrored(False, True)

    def close(self) -> None:
        try:
            self.ctx.doneCurrent()
            self.surface.destroy()
        except Exception:
            pass


class GLRetroWindow(QWidget):
    """Ventana para cores 3D con marco, miniaudio y mando USB."""

    def __init__(self, core_path: str, rom_path: str, data_dir: Path = DEFAULT_DATA,
                 theme: str = "batocera_hyper") -> None:
        super().__init__(None)
        self.setStyleSheet("background:#000;")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._closed = False
        self._fast_forward = False
        self._hw: HWTarget | None = None
        self._hw_cb = None
        self._frame: QImage | None = None
        self._audio: AudioOutput | None = None

        self.core = Core(core_path, data_dir / "system", data_dir / "saves")
        self._vsize = None   # tamano real del cuadro que declara el core
        self._vframes = 0    # veces que el core entrego un cuadro
        self._fb_calls = 0   # veces que el core pidio el FBO
        self._caps = 0
        orig_video = self.core._video

        def video(data, w, h, pitch):
            self._vframes += 1
            self._vsize = (w, h)
            orig_video(data, w, h, pitch)

        self._cb_video2 = VIDEO_CB(video)
        self.core.lib.retro_set_video_refresh(self._cb_video2)
        orig_env = self.core._environment

        def hw_env(cmd: int, data) -> bool:
            base = cmd & 0xFFFF
            if base == ENV_SET_HW_RENDER:
                cb = C.cast(data, C.POINTER(HWRenderCallback)).contents
                try:
                    self._hw = HWTarget(cb.context_type, cb.version_major, cb.version_minor)
                except Exception as e:
                    print("gl_window: no se pudo preparar OpenGL:", e, file=sys.stderr)
                    return False
                self._hw_get_fb = HW_GET_FB_CB(self._get_fb)
                self._hw_get_proc = HW_GET_PROC_CB(lambda s: self._hw.proc(s))
                cb.get_current_framebuffer = self._hw_get_fb
                cb.get_proc_address = self._hw_get_proc
                self._hw_cb = cb
                return True
            if base == ENV_SET_VARIABLES:
                _register_variables(data)
                return True
            if base == ENV_GET_VARIABLE:
                var = C.cast(data, C.POINTER(RetroVariable)).contents
                buf = _OPT_BUFS.get(var.key)
                if buf is None:
                    return False
                var.value = C.addressof(buf)
                return True
            if base == ENV_GET_LOG_INTERFACE:
                C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(_CORE_LOG_CB, C.c_void_p).value
                return True
            if base == ENV_GET_PREFERRED_HW_RENDER:
                C.cast(data, C.POINTER(C.c_uint))[0] = CTX_GL_CORE
                return True
            return orig_env(cmd, data)

        self.core._cb_env = type(self.core._cb_env)(hw_env)
        self.core.lib.retro_set_environment(self.core._cb_env)
        self.core.load_game(rom_path)

        if self._hw_cb is not None and self._hw_cb.context_reset:
            self._hw.make_current()
            self._hw_cb.context_reset()
        geo = self.core.av.geometry
        print(f"gl_window: HW={'si' if self._hw else 'no'} geometria "
              f"{geo.base_width}x{geo.base_height}", file=sys.stderr)

        self.setWindowTitle(f"{self.core.name} — {Path(rom_path).name} — EAGLE FOX 2")
        self.resize(960, 600)
        self._bezel = EmulatorBezel(theme, self.core.name)
        self._audio = AudioOutput(self.core.sample_rate)

        self._pad = GamepadReader(self)
        self._pad.player_button.connect(self._on_pad_player)
        self._pad.combo_quit.connect(self.close)

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(4)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ------------------------------------------------------------------ bucle
    def _get_fb(self) -> int:
        self._fb_calls += 1
        return self._hw.fbo

    def _capture(self) -> None:
        """Guarda el ultimo cuadro: de OpenGL si el core es 3D, o el de software."""
        if self._hw is not None:
            geo = self.core.av.geometry
            if self._vsize and self._vsize[0] > 0 and self._vsize[1] > 0:
                w, h = self._vsize
            else:
                w, h = geo.base_width or 480, geo.base_height or 272
            self._frame = self._hw.read_image(w, h)
            self._caps += 1
            if self._caps % 120 == 1:
                print(f"gl_window: cuadros del core={self._vframes} tam={self._vsize} "
                      f"FBO pedido={self._fb_calls} veces | leido {w}x{h}: "
                      f"bytes no cero={self._hw.last_nz} glError={hex(self._hw.last_err)}",
                      file=sys.stderr, flush=True)
            return
        fr = self.core.frame
        if not fr:
            return
        data, w, h, pitch = fr
        fmt = {PIXEL_XRGB8888: QImage.Format.Format_RGB32,
               PIXEL_RGB565: QImage.Format.Format_RGB16,
               PIXEL_0RGB1555: QImage.Format.Format_RGB555}[self.core.pixel_format]
        self._frame = QImage(data, w, h, pitch, fmt).copy()

    def _tick(self) -> None:
        if self._closed or self._audio is None:
            return
        a = self._audio
        if self._hw is not None:
            self._hw.make_current()
        target = a.rate * a.FRAME * 100 // 1000
        ran = 0
        if self._fast_forward:
            for _ in range(3):
                self.core.run()
            pcm = self.core.pop_audio()
            if pcm and a.buffered() < target:
                a.write(pcm)
            ran = 3
        else:
            while a.buffered() < target and ran < 4:
                self.core.run()
                pcm = self.core.pop_audio()
                if pcm:
                    a.write(pcm)
                ran += 1
        if ran:
            self._capture()
            self.update()

    # ----------------------------------------------------------------- pintado
    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        img = self._frame
        if img is not None and not img.isNull():
            ar = self.core.aspect if self.core and self.core.aspect > 0 else img.width() / img.height()
            W, H = self.width(), self.height()
            tw, th = W, int(W / ar)
            if th > H:
                th, tw = H, int(H * ar)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(QRectF((W - tw) / 2, (H - th) / 2, tw, th), img)
        self._bezel.paint_overlay(p, self.width(), self.height())
        p.end()

    # ------------------------------------------------------------------ entrada
    def _on_pad_player(self, player: int, name: str, pressed: bool) -> None:
        """Jugador 1 usa la logica de siempre; el jugador 2 va a core.buttons2."""
        if player == 0:
            self._on_pad_btn(name, pressed)
        elif player == 1 and name in BTN:
            if pressed:
                self.core.buttons2.add(BTN[name])
            else:
                self.core.buttons2.discard(BTN[name])

    def _on_pad_btn(self, name: str, pressed: bool) -> None:
        if name == "R2":
            self._fast_forward = pressed
            return
        if name in BTN:
            if pressed:
                self.core.buttons.add(BTN[name])
            else:
                self.core.buttons.discard(BTN[name])

    def keyPressEvent(self, ev) -> None:
        k = ev.key()
        if k == Qt.Key.Key_Space:
            self._fast_forward = True
        elif k == Qt.Key.Key_Tab:
            self._bezel.cycle_mode()
            self.update()
        elif k == Qt.Key.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif k == Qt.Key.Key_Escape:
            self.showNormal() if self.isFullScreen() else self.close()

    def keyReleaseEvent(self, ev) -> None:
        if ev.key() == Qt.Key.Key_Space:
            self._fast_forward = False

    def closeEvent(self, ev) -> None:
        if not self._closed:
            self._closed = True
            self._timer.stop()
            self._pad.close()
            if self._audio:
                self._audio.close()
            self.core.close()
            if self._hw:
                self._hw.close()
        super().closeEvent(ev)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("core")
    ap.add_argument("rom")
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--theme", default="batocera_hyper")
    a, _ = ap.parse_known_args()
    app = QApplication(sys.argv)
    try:
        w = GLRetroWindow(a.core, a.rom, Path(a.data), a.theme)
    except CoreError as e:
        QMessageBox.critical(None, "Retro", str(e))
        return 1
    w.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
