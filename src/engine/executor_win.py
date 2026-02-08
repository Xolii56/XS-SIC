# src/engine/executor_win.py
# Motor de ejecución de teclado en Windows usando SendInput
# Soporta left/right Ctrl, Alt, Shift
# Soporta tap, hold, double_tap y hotkey
# (Actualizado: acepta params opcional para integrarse con executor.py)

from __future__ import annotations

import time
import ctypes
from ctypes import wintypes
from typing import Optional, Dict, Any

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

ULONG_PTR = wintypes.WPARAM

VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU    = 0xA4  # Left Alt
VK_RMENU    = 0xA5  # Right Alt
VK_LSHIFT   = 0xA0
VK_RSHIFT   = 0xA1
VK_SHIFT    = 0x10

VK_SPACE    = 0x20
VK_BACK     = 0x08
VK_DELETE   = 0x2E
VK_INSERT   = 0x2D
VK_HOME     = 0x24
VK_END      = 0x23
VK_PRIOR    = 0x21  # Page Up
VK_NEXT     = 0x22  # Page Down
VK_RETURN   = 0x0D
VK_TAB      = 0x09
VK_ESCAPE   = 0x1B


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]
    _anonymous_ = ("i",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("i", _I),
    ]


MapVirtualKeyW = user32.MapVirtualKeyW
MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
MapVirtualKeyW.restype  = wintypes.UINT

SendInput = user32.SendInput
SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
SendInput.restype  = wintypes.UINT


def _vk_to_scancode(vk: int) -> int:
    return int(MapVirtualKeyW(vk, 0))


def _is_extended(vk: int) -> bool:
    return vk in (
        VK_RMENU, VK_RCONTROL,
        VK_INSERT, VK_DELETE,
        VK_HOME, VK_END,
        VK_PRIOR, VK_NEXT
    )


def _send_vk(vk: int, key_up: bool = False) -> None:
    flags = KEYEVENTF_SCANCODE
    if _is_extended(vk):
        flags |= KEYEVENTF_EXTENDEDKEY
    if key_up:
        flags |= KEYEVENTF_KEYUP

    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki = KEYBDINPUT(
        wVk=0,
        wScan=_vk_to_scancode(vk),
        dwFlags=flags,
        time=0,
        dwExtraInfo=0
    )

    res = SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    if res != 1:
        raise ctypes.WinError(ctypes.get_last_error())


def key_down(vk: int) -> None:
    _send_vk(vk, False)


def key_up(vk: int) -> None:
    _send_vk(vk, True)


def tap(vk: int, delay: float = 0.03) -> None:
    key_down(vk)
    time.sleep(delay)
    key_up(vk)


def key_to_vk(key: dict) -> int:
    name = str(key["key"]).lower()
    side = key.get("side")

    if name == "ctrl":
        return VK_LCONTROL if side != "right" else VK_RCONTROL
    if name == "alt":
        return VK_LMENU if side != "right" else VK_RMENU
    if name == "shift":
        return VK_LSHIFT if side != "right" else VK_RSHIFT

    special = {
        "space": VK_SPACE,
        "backspace": VK_BACK,
        "delete": VK_DELETE,
        "insert": VK_INSERT,
        "home": VK_HOME,
        "end": VK_END,
        "page up": VK_PRIOR,
        "page down": VK_NEXT,
        "enter": VK_RETURN,
        "tab": VK_TAB,
        "escape": VK_ESCAPE,
    }

    if name in special:
        return special[name]

    if len(name) == 1:
        return ord(name.upper())

    raise ValueError(f"Tecla no soportada: {key}")


def execute_action(action: dict, params: Optional[Dict[str, Any]] = None) -> None:
    """
    Ejecuta acciones de teclado (tap/hold/double_tap/hotkey).
    params existe solo por compatibilidad con executor.py / comandos parametrizados.
    """
    params = params or {}

    t = str(action.get("type", "")).lower()

    if t == "tap":
        vk = key_to_vk(action["key"])
        tap(vk)

    elif t == "hold":
        vk = key_to_vk(action["key"])
        seconds = float(action.get("seconds", 1.0))
        key_down(vk)
        time.sleep(max(0.01, seconds))
        key_up(vk)

    elif t == "double_tap":
        vk = key_to_vk(action["key"])
        interval = float(action.get("interval_ms", 120)) / 1000.0
        tap(vk)
        time.sleep(max(0.01, interval))
        tap(vk)

    elif t == "hotkey":
        keys = action["keys"]
        mods = keys[:-1]
        last = keys[-1]

        for k in mods:
            key_down(key_to_vk(k))
            time.sleep(0.02)

        tap(key_to_vk(last))

        for k in reversed(mods):
            time.sleep(0.01)
            key_up(key_to_vk(k))

    else:
        raise ValueError(f"Tipo de acción desconocido (executor_win): {t}")
