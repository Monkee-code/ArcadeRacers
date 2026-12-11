"""A centring spring on the wheel, held by the launcher while a game with no force feedback runs.

It talks to the SDL2 that pygame already loaded (its haptic part), the same way the FFB MAME build sets its
spring: one SDL_HAPTIC_SPRING effect, full saturation, its coefficient set from the strength (0 to 1).
The wheel is opened only while a spring is wanted and closed as soon as it isn't, so nothing holds it otherwise.
"""
from __future__ import annotations

import ctypes
import os

SDL_INIT_HAPTIC = 0x1000
SDL_HAPTIC_SPRING = 1 << 7
SDL_HAPTIC_INFINITY = 0xFFFFFFFF


class _Direction(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint8), ("dir", ctypes.c_int32 * 3)]


class _Condition(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint16), ("direction", _Direction),
        ("length", ctypes.c_uint32), ("delay", ctypes.c_uint16),
        ("button", ctypes.c_uint16), ("interval", ctypes.c_uint16),
        ("right_sat", ctypes.c_uint16 * 3), ("left_sat", ctypes.c_uint16 * 3),
        ("right_coeff", ctypes.c_int16 * 3), ("left_coeff", ctypes.c_int16 * 3),
        ("deadband", ctypes.c_uint16 * 3), ("center", ctypes.c_int16 * 3),
    ]


class _Effect(ctypes.Union):
    _fields_ = [("type", ctypes.c_uint16), ("condition", _Condition), ("_room", ctypes.c_uint8 * 128)]


def spring_effect(strength: float) -> _Effect:
    e = _Effect()
    e.condition.type = SDL_HAPTIC_SPRING
    e.condition.length = SDL_HAPTIC_INFINITY
    coeff = round(max(0.0, min(strength, 1.0)) * 32767)
    for a in range(3):
        e.condition.right_sat[a] = e.condition.left_sat[a] = 0xFFFF
        e.condition.right_coeff[a] = e.condition.left_coeff[a] = coeff
    return e


def load_sdl():
    """pygame's own SDL2.dll: already loaded, so this is the same SDL, not a second copy."""
    import pygame
    sdl = ctypes.CDLL(os.path.join(os.path.dirname(pygame.__file__), "SDL2.dll"))
    sdl.SDL_InitSubSystem.argtypes = [ctypes.c_uint32]
    sdl.SDL_HapticName.restype = ctypes.c_char_p
    sdl.SDL_HapticName.argtypes = [ctypes.c_int]
    sdl.SDL_HapticOpen.restype = ctypes.c_void_p
    sdl.SDL_HapticOpen.argtypes = [ctypes.c_int]
    for f in ("SDL_HapticQuery", "SDL_HapticClose", "SDL_HapticStopAll"):
        getattr(sdl, f).argtypes = [ctypes.c_void_p]
    sdl.SDL_HapticQuery.restype = ctypes.c_uint
    sdl.SDL_HapticNewEffect.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Effect)]
    sdl.SDL_HapticUpdateEffect.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(_Effect)]
    sdl.SDL_HapticRunEffect.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32]
    sdl.SDL_HapticStopEffect.argtypes = [ctypes.c_void_p, ctypes.c_int]
    return sdl


class Spring:
    def __init__(self, device: str = "", sdl=None, log=lambda m: None):
        self.device = device.lower()  # part of the wheel's name; empty: the first one that can do a spring
        self.sdl = sdl
        self.log = log
        self.haptic = None
        self.effect = -1
        self.strength = 0.0
        self.failed = False  # no SDL or no wheel: don't keep trying every frame

    def _open(self) -> bool:
        if self.failed:
            return False
        try:
            if self.sdl is None:
                self.sdl = load_sdl()
            if self.sdl.SDL_InitSubSystem(SDL_INIT_HAPTIC) != 0:
                raise OSError("SDL couldn't start its haptic part")
            for i in range(self.sdl.SDL_NumHaptics()):
                name = (self.sdl.SDL_HapticName(i) or b"").decode("utf-8", "replace")
                if self.device and self.device not in name.lower():
                    continue
                h = self.sdl.SDL_HapticOpen(i)
                if not h:
                    continue
                if self.sdl.SDL_HapticQuery(h) & SDL_HAPTIC_SPRING:
                    eid = self.sdl.SDL_HapticNewEffect(h, ctypes.byref(spring_effect(0.0)))
                    if eid >= 0:
                        self.haptic, self.effect = h, eid
                        self.log(f"spring: on {name}")
                        return True
                self.sdl.SDL_HapticClose(h)
            raise OSError("no wheel that can do a spring" + (f" matching {self.device!r}" if self.device else ""))
        except (OSError, AttributeError) as e:
            self.failed = True
            self.log(f"spring: {e}")
            return False

    def set(self, strength: float):
        """0 lets go of the wheel; above 0 holds a spring of that strength (up to 1)."""
        strength = max(0.0, min(strength, 1.0))
        if strength == self.strength:
            return
        if strength <= 0.0:
            self.close()
            return
        if self.haptic is None and not self._open():
            return
        self.sdl.SDL_HapticUpdateEffect(self.haptic, self.effect, ctypes.byref(spring_effect(strength)))
        if self.strength <= 0.0:
            self.sdl.SDL_HapticRunEffect(self.haptic, self.effect, 1)
        self.strength = strength

    def close(self):
        if self.haptic is not None:
            self.sdl.SDL_HapticStopAll(self.haptic)
            self.sdl.SDL_HapticClose(self.haptic)
            self.haptic, self.effect = None, -1
        self.strength = 0.0
