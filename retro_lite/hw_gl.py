import ctypes as C
from PyQt6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat

GL_FRAMEBUFFER = 0x8D40
GL_COLOR_ATTACHMENT0 = 0x8CE0
GL_DEPTH_ATTACHMENT = 0x8D00
GL_RENDERBUFFER = 0x8D41
GL_DEPTH24_STENCIL8 = 0x88F0
GL_DEPTH_STENCIL_ATTACHMENT = 0x821A
GL_TEXTURE_2D = 0x0DE1
GL_RGBA = 0x1908
GL_BGRA = 0x80E1
GL_UNSIGNED_BYTE = 0x1401
GL_TEXTURE_MIN_FILTER = 0x2801
GL_TEXTURE_MAG_FILTER = 0x2800
GL_LINEAR = 0x2601


class HWRenderContext:
    """Contexto OpenGL offscreen + FBO para cores libretro con HW_RENDER (PSP / PS1 HW)."""

    def __init__(self, width: int = 960, height: int = 544) -> None:
        self.width = width
        self.height = height
        self.fbo = 0
        self.tex = 0
        self.rbo = 0
        self._gl = None

        fmt = QSurfaceFormat()
        fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
        fmt.setVersion(3, 2)
        fmt.setDepthBufferSize(24)
        fmt.setStencilBufferSize(8)

        self.surface = QOffscreenSurface()
        self.surface.setFormat(fmt)
        self.surface.create()

        self.ctx = QOpenGLContext()
        self.ctx.setFormat(fmt)
        if not self.ctx.create():
            raise RuntimeError("No se pudo crear QOpenGLContext")
        self.make_current()
        self._init_fbo()

    def make_current(self) -> None:
        if self.ctx and self.surface:
            self.ctx.makeCurrent(self.surface)

    def get_proc_address(self, sym: bytes) -> int:
        addr = self.ctx.getProcAddress(sym)
        return int(addr) if addr else 0

    def _fn(self, name: str, restype, *argtypes):
        ptr = self.get_proc_address(name.encode("ascii"))
        if not ptr:
            return None
        return C.CFUNCTYPE(restype, *argtypes)(ptr)

    def _init_fbo(self) -> None:
        glGenFramebuffers = self._fn("glGenFramebuffers", None, C.c_int, C.POINTER(C.c_uint))
        glBindFramebuffer = self._fn("glBindFramebuffer", None, C.c_uint, C.c_uint)
        glGenTextures = self._fn("glGenTextures", None, C.c_int, C.POINTER(C.c_uint))
        glBindTexture = self._fn("glBindTexture", None, C.c_uint, C.c_uint)
        glTexImage2D = self._fn("glTexImage2D", None, C.c_uint, C.c_int, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint, C.c_uint, C.c_void_p)
        glTexParameteri = self._fn("glTexParameteri", None, C.c_uint, C.c_uint, C.c_int)
        glFramebufferTexture2D = self._fn("glFramebufferTexture2D", None, C.c_uint, C.c_uint, C.c_uint, C.c_uint, C.c_int)
        glGenRenderbuffers = self._fn("glGenRenderbuffers", None, C.c_int, C.POINTER(C.c_uint))
        glBindRenderbuffer = self._fn("glBindRenderbuffer", None, C.c_uint, C.c_uint)
        glRenderbufferStorage = self._fn("glRenderbufferStorage", None, C.c_uint, C.c_uint, C.c_int, C.c_int)
        glFramebufferRenderbuffer = self._fn("glFramebufferRenderbuffer", None, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
        self._glReadPixels = self._fn("glReadPixels", None, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint, C.c_uint, C.c_void_p)
        self._glBindFramebuffer = glBindFramebuffer

        fbo = C.c_uint()
        glGenFramebuffers(1, C.byref(fbo))
        self.fbo = fbo.value
        glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)

        tex = C.c_uint()
        glGenTextures(1, C.byref(tex))
        self.tex = tex.value
        glBindTexture(GL_TEXTURE_2D, self.tex)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, self.width, self.height, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, self.tex, 0)

        rbo = C.c_uint()
        glGenRenderbuffers(1, C.byref(rbo))
        self.rbo = rbo.value
        glBindRenderbuffer(GL_RENDERBUFFER, self.rbo)
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH24_STENCIL8, self.width, self.height)
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_RENDERBUFFER, self.rbo)

    def read_bgra_flipped(self, w: int, h: int) -> bytes:
        self.make_current()
        self._glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        w = min(w, self.width)
        h = min(h, self.height)
        stride = w * 4
        buf = C.create_string_buffer(stride * h)
        self._glReadPixels(0, 0, w, h, GL_BGRA, GL_UNSIGNED_BYTE, buf)
        raw = buf.raw
        # OpenGL entrega origen abajo-izquierda; voltear filas para QImage
        rows = [raw[i * stride:(i + 1) * stride] for i in range(h - 1, -1, -1)]
        return b"".join(rows)

    def close(self) -> None:
        if self.ctx:
            self.ctx.doneCurrent()
        if self.surface:
            self.surface.destroy()
