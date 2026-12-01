"""Cargador de cores libretro con ctypes. No depende de Qt ni del navegador.

Un core es una libreria nativa (.so / .dll / .dylib). Este modulo la carga,
le entrega los callbacks (video, audio, entrada, entorno) y expone un bucle
`run()` que avanza un cuadro.

Limitaciones de esta etapa:
  * Solo render por software. Los cores que exigen OpenGL/Vulkan (SET_HW_RENDER)
    se rechazan: el core normalmente avisa y no arranca.
  * Un core por proceso: las librerias nativas no se pueden descargar de forma
    fiable, y muchos cores guardan estado global.
  * Las opciones del core (GET_VARIABLE) no se entregan: el core usa sus valores
    por defecto.
"""
from __future__ import annotations

import ctypes as C
import os
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

# --- constantes del API (libretro.h) ---------------------------------------
ENV_GET_CAN_DUPE = 3
ENV_SET_PERFORMANCE_LEVEL = 8
ENV_GET_SYSTEM_DIRECTORY = 9
ENV_SET_PIXEL_FORMAT = 10
ENV_SET_INPUT_DESCRIPTORS = 11
ENV_SET_KEYBOARD_CALLBACK = 12
ENV_SET_HW_RENDER = 14
ENV_GET_VARIABLE = 15
ENV_SET_VARIABLES = 16
ENV_GET_VARIABLE_UPDATE = 17
ENV_SET_SUPPORT_NO_GAME = 18
ENV_GET_SAVE_DIRECTORY = 31
ENV_SET_SYSTEM_AV_INFO = 32
ENV_SET_CONTROLLER_INFO = 35
ENV_SET_GEOMETRY = 37
ENV_GET_LANGUAGE = 39

PIXEL_0RGB1555, PIXEL_XRGB8888, PIXEL_RGB565 = 0, 1, 2
DEVICE_JOYPAD = 1
JOYPAD_MASK = 256
MEMORY_SAVE_RAM = 0

# botones del joypad (RETRO_DEVICE_ID_JOYPAD_*)
BTN = dict(B=0, Y=1, SELECT=2, START=3, UP=4, DOWN=5, LEFT=6, RIGHT=7,
           A=8, X=9, L=10, R=11, L2=12, R2=13, L3=14, R3=15)


HW_RESET_CB = C.CFUNCTYPE(None)
HW_GET_FB_CB = C.CFUNCTYPE(C.c_ulong)
HW_GET_PROC_CB = C.CFUNCTYPE(C.c_void_p, C.c_char_p)


class HWRenderCallback(C.Structure):
    _fields_ = [
        ("context_type", C.c_int),
        ("context_reset", HW_RESET_CB),
        ("get_current_framebuffer", HW_GET_FB_CB),
        ("get_proc_address", HW_GET_PROC_CB),
        ("depth", C.c_bool),
        ("stencil", C.c_bool),
        ("bottom_left_origin", C.c_bool),
        ("version_major", C.c_uint),
        ("version_minor", C.c_uint),
        ("cache_context", C.c_bool),
        ("context_destroy", HW_RESET_CB),
        ("debug_context", C.c_bool),
    ]


class SystemInfo(C.Structure):
    _fields_ = [("library_name", C.c_char_p), ("library_version", C.c_char_p),
                ("valid_extensions", C.c_char_p),
                ("need_fullpath", C.c_bool), ("block_extract", C.c_bool)]


class GameGeometry(C.Structure):
    _fields_ = [("base_width", C.c_uint), ("base_height", C.c_uint),
                ("max_width", C.c_uint), ("max_height", C.c_uint),
                ("aspect_ratio", C.c_float)]


class SystemTiming(C.Structure):
    _fields_ = [("fps", C.c_double), ("sample_rate", C.c_double)]


class SystemAVInfo(C.Structure):
    _fields_ = [("geometry", GameGeometry), ("timing", SystemTiming)]


class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p),
                ("size", C.c_size_t), ("meta", C.c_char_p)]


ENV_CB = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VIDEO_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AUDIO_CB = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
AUDIO_BATCH_CB = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
POLL_CB = C.CFUNCTYPE(None)
INPUT_CB = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)


class CoreError(Exception):
    pass


class Core:
    """Un core libretro cargado."""

    def __init__(self, core_path: str | os.PathLike, system_dir: str | os.PathLike,
                 save_dir: str | os.PathLike) -> None:
        self.core_path = str(core_path)
        self.system_dir = str(system_dir)
        self.save_dir = str(save_dir)
        os.makedirs(self.system_dir, exist_ok=True)
        os.makedirs(self.save_dir, exist_ok=True)
        self._sys_b = self.system_dir.encode()
        self._save_b = self.save_dir.encode()

        self.pixel_format = PIXEL_0RGB1555  # valor por defecto del API
        self.frame: tuple[bytes, int, int, int] | None = None  # datos, ancho, alto, pitch
        self._audio = bytearray()
        self.buttons: set[int] = set()    # jugador 1
        self.buttons2: set[int] = set()   # jugador 2
        self.game_loaded = False
        self._game_data = None  # mantiene vivo el buffer de la ROM
        self._tmp: tempfile.TemporaryDirectory | None = None

        if not os.path.isfile(self.core_path):
            raise CoreError(f"No existe el core: {self.core_path}")
        try:
            if sys.platform.startswith("win"):
                os.add_dll_directory(os.path.dirname(os.path.abspath(self.core_path)))
            self.lib = C.CDLL(self.core_path)
        except OSError as e:
            raise CoreError(f"No se pudo cargar el core: {e}") from e

        self._bind()
        if self.lib.retro_api_version() != 1:
            raise CoreError("El core usa una version de API libretro no soportada")

        # los callbacks se guardan en self para que el recolector no los destruya
        self._cb_env = ENV_CB(self._environment)
        self._cb_video = VIDEO_CB(self._video)
        self._cb_audio = AUDIO_CB(self._audio_sample)
        self._cb_batch = AUDIO_BATCH_CB(self._audio_batch)
        self._cb_poll = POLL_CB(lambda: None)
        self._cb_input = INPUT_CB(self._input_state)

        self.lib.retro_set_environment(self._cb_env)
        self.lib.retro_init()
        self.lib.retro_set_video_refresh(self._cb_video)
        self.lib.retro_set_audio_sample(self._cb_audio)
        self.lib.retro_set_audio_sample_batch(self._cb_batch)
        self.lib.retro_set_input_poll(self._cb_poll)
        self.lib.retro_set_input_state(self._cb_input)

        info = SystemInfo()
        self.lib.retro_get_system_info(C.byref(info))
        self.name = (info.library_name or b"").decode("utf-8", "replace")
        self.version = (info.library_version or b"").decode("utf-8", "replace")
        self.extensions = [e.lower() for e in
                           (info.valid_extensions or b"").decode().split("|") if e]
        self.need_fullpath = bool(info.need_fullpath)
        self.block_extract = bool(info.block_extract)
        self.av: SystemAVInfo | None = None

    # ------------------------------------------------------------------ enlaces
    def _bind(self) -> None:
        L = self.lib
        L.retro_api_version.restype = C.c_uint
        L.retro_set_environment.argtypes = [ENV_CB]
        L.retro_set_video_refresh.argtypes = [VIDEO_CB]
        L.retro_set_audio_sample.argtypes = [AUDIO_CB]
        L.retro_set_audio_sample_batch.argtypes = [AUDIO_BATCH_CB]
        L.retro_set_input_poll.argtypes = [POLL_CB]
        L.retro_set_input_state.argtypes = [INPUT_CB]
        L.retro_get_system_info.argtypes = [C.POINTER(SystemInfo)]
        L.retro_get_system_av_info.argtypes = [C.POINTER(SystemAVInfo)]
        L.retro_load_game.argtypes = [C.POINTER(GameInfo)]
        L.retro_load_game.restype = C.c_bool
        L.retro_serialize_size.restype = C.c_size_t
        L.retro_serialize.argtypes = [C.c_void_p, C.c_size_t]
        L.retro_serialize.restype = C.c_bool
        L.retro_unserialize.argtypes = [C.c_void_p, C.c_size_t]
        L.retro_unserialize.restype = C.c_bool
        L.retro_get_memory_data.argtypes = [C.c_uint]
        L.retro_get_memory_data.restype = C.c_void_p
        L.retro_get_memory_size.argtypes = [C.c_uint]
        L.retro_get_memory_size.restype = C.c_size_t

    # ---------------------------------------------------------------- callbacks
    def _environment(self, cmd: int, data) -> bool:
        base = cmd & 0xFFFF  # quita las marcas EXPERIMENTAL / PRIVATE
        try:
            if base == ENV_SET_PIXEL_FORMAT:
                fmt = C.cast(data, C.POINTER(C.c_int))[0]
                if fmt in (PIXEL_0RGB1555, PIXEL_XRGB8888, PIXEL_RGB565):
                    self.pixel_format = fmt
                    return True
                return False
            if base == ENV_GET_CAN_DUPE:
                C.cast(data, C.POINTER(C.c_bool))[0] = True
                return True
            if base == ENV_GET_SYSTEM_DIRECTORY:
                C.cast(data, C.POINTER(C.c_char_p))[0] = self._sys_b
                return True
            if base == ENV_GET_SAVE_DIRECTORY:
                C.cast(data, C.POINTER(C.c_char_p))[0] = self._save_b
                return True
            if base == ENV_GET_VARIABLE_UPDATE:
                C.cast(data, C.POINTER(C.c_bool))[0] = False
                return True
            if base == ENV_GET_LANGUAGE:
                C.cast(data, C.POINTER(C.c_uint))[0] = 0  # ingles
                return True
            if base in (ENV_SET_PERFORMANCE_LEVEL, ENV_SET_INPUT_DESCRIPTORS,
                        ENV_SET_KEYBOARD_CALLBACK, ENV_SET_VARIABLES,
                        ENV_SET_SUPPORT_NO_GAME, ENV_SET_CONTROLLER_INFO,
                        ENV_SET_GEOMETRY, ENV_SET_SYSTEM_AV_INFO):
                return True
            # SET_HW_RENDER, GET_VARIABLE y el resto: no soportado
        except Exception:
            return False
        return False

    def _video(self, data, width: int, height: int, pitch: int) -> None:
        if not data or data == (1 << (C.sizeof(C.c_void_p) * 8)) - 1:
            return  # cuadro repetido o buffer de hardware: se conserva el anterior
        self.frame = (C.string_at(data, pitch * height), width, height, pitch)

    def _audio_sample(self, left: int, right: int) -> None:
        self._audio += struct.pack("<hh", left, right)

    def _audio_batch(self, data, frames: int) -> int:
        if data and frames:
            self._audio += C.string_at(data, frames * 4)
        return frames

    def _input_state(self, port: int, device: int, index: int, ident: int) -> int:
        if device != DEVICE_JOYPAD or port > 1:
            return 0
        pressed = self.buttons if port == 0 else self.buttons2
        if ident == JOYPAD_MASK:
            return sum(1 << b for b in pressed)
        return 1 if ident in pressed else 0

    # ------------------------------------------------------------------- juego
    def load_game(self, rom_path: str | os.PathLike) -> None:
        rom = str(rom_path)
        if not os.path.isfile(rom):
            raise CoreError(f"No existe la ROM: {rom}")
        ext = Path(rom).suffix.lower().lstrip(".")
        # si es .zip y el core no lo entiende, se extrae el primer archivo valido
        if ext == "zip" and "zip" not in self.extensions:
            rom = self._extract_zip(rom)
        self.rom_path = rom

        gi = GameInfo()
        gi.meta = None
        if self.need_fullpath:
            gi.path = rom.encode()
            gi.data = None
            gi.size = 0
        else:
            with open(rom, "rb") as fh:
                blob = fh.read()
            self._game_data = C.create_string_buffer(blob, len(blob))
            gi.path = rom.encode()
            gi.data = C.cast(self._game_data, C.c_void_p)
            gi.size = len(blob)
        if not self.lib.retro_load_game(C.byref(gi)):
            raise CoreError(f"El core {self.name} no pudo cargar {os.path.basename(rom)}")
        self.game_loaded = True
        self.av = SystemAVInfo()
        self.lib.retro_get_system_av_info(C.byref(self.av))
        self._load_sram()

    def _extract_zip(self, path: str) -> str:
        self._tmp = tempfile.TemporaryDirectory(prefix="eaglefox-rom-")
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.endswith("/"):
                    continue
                e = Path(n).suffix.lower().lstrip(".")
                if not self.extensions or e in self.extensions:
                    out = z.extract(n, self._tmp.name)
                    return out
        raise CoreError("El .zip no contiene ningun archivo que este core reconozca")

    # ------------------------------------------------------------------- bucle
    @property
    def fps(self) -> float:
        return self.av.timing.fps if self.av and self.av.timing.fps > 0 else 60.0

    @property
    def sample_rate(self) -> float:
        return self.av.timing.sample_rate if self.av and self.av.timing.sample_rate > 0 else 44100.0

    @property
    def aspect(self) -> float:
        if not self.av:
            return 4 / 3
        a = self.av.geometry.aspect_ratio
        if a > 0:
            return a
        h = self.av.geometry.base_height
        return self.av.geometry.base_width / h if h else 4 / 3

    def run(self) -> None:
        self.lib.retro_run()

    def pop_audio(self) -> bytes:
        out = bytes(self._audio)
        self._audio.clear()
        return out

    def reset(self) -> None:
        self.lib.retro_reset()

    # --------------------------------------------------------- guardado / estados
    def _sram_file(self) -> str:
        return os.path.join(self.save_dir, Path(self.rom_path).stem + ".srm")

    def _load_sram(self) -> None:
        f = self._sram_file()
        n = self.lib.retro_get_memory_size(MEMORY_SAVE_RAM)
        p = self.lib.retro_get_memory_data(MEMORY_SAVE_RAM)
        if n and p and os.path.isfile(f):
            with open(f, "rb") as fh:
                d = fh.read(n)
            C.memmove(p, d, len(d))

    def save_sram(self) -> bool:
        n = self.lib.retro_get_memory_size(MEMORY_SAVE_RAM)
        p = self.lib.retro_get_memory_data(MEMORY_SAVE_RAM)
        if not (n and p):
            return False
        with open(self._sram_file(), "wb") as fh:
            fh.write(C.string_at(p, n))
        return True

    def state_file(self, slot: int = 0) -> str:
        return os.path.join(self.save_dir, f"{Path(self.rom_path).stem}.state{slot}")

    def save_state(self, slot: int = 0) -> bool:
        n = self.lib.retro_serialize_size()
        if not n:
            return False
        buf = C.create_string_buffer(n)
        if not self.lib.retro_serialize(buf, n):
            return False
        with open(self.state_file(slot), "wb") as fh:
            fh.write(buf.raw)
        return True

    def load_state(self, slot: int = 0) -> bool:
        f = self.state_file(slot)
        if not os.path.isfile(f):
            return False
        with open(f, "rb") as fh:
            d = fh.read()
        buf = C.create_string_buffer(d, len(d))
        return bool(self.lib.retro_unserialize(buf, len(d)))

    # ------------------------------------------------------------------ cierre
    def close(self) -> None:
        if self.game_loaded:
            try:
                self.save_sram()
            except Exception:
                pass
            self.lib.retro_unload_game()
            self.game_loaded = False
        self.lib.retro_deinit()
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None
