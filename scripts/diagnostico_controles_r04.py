#!/usr/bin/env python3
"""Diagnóstico R04 — Enumeração SDL3 / XInput e detector de sequência PIN de 3 botões (somente-leitura).

Utiliza a própria SDL3.dll distribuída com o PCSX2 v2.8.2 (D:\\Programas\\PCSX2\\SDL3.dll)
e a API nativa XInput1_4.dll do Windows 11 para:
  1. Inventariar controles físicos e virtuais (Parsec Virtual USB Adapter / Xbox / DualShock).
  2. Demonstrar como o PCSX2 mapeia SDL-<player_index> (ex.: SDL-0 -> XInput#0).
  3. Testar detecção de borda de subida (rising-edge, diferenciando toque de botão mantido)
     para sequências PIN de 3 botões (ex.: X, X, Y ou B, A, X).
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import sys
import time

DEFAULT_SDL3_DLL = r"D:\Programas\PCSX2\SDL3.dll"

XINPUT_BUTTONS = {
    0x1000: "A",
    0x2000: "B",
    0x4000: "X",
    0x8000: "Y",
    0x0001: "DPadUp",
    0x0002: "DPadDown",
    0x0004: "DPadLeft",
    0x0008: "DPadRight",
    0x0100: "LB",
    0x0200: "RB",
    0x0010: "Start",
    0x0020: "Back",
}


class SDL_GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_uint8 * 16)]


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", wintypes.DWORD),
        ("Gamepad", XINPUT_GAMEPAD),
    ]


def enumerate_xinput() -> list[dict]:
    out = []
    xinput = ctypes.WinDLL("XInput1_4.dll")
    xinput.XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
    xinput.XInputGetState.restype = wintypes.DWORD
    for slot in range(4):
        st = XINPUT_STATE()
        rc = xinput.XInputGetState(slot, ctypes.byref(st))
        out.append({
            "xinput_slot": f"XInput-{slot}",
            "connected": rc == 0,
            "win32_code": rc,
            "packet_number": int(st.dwPacketNumber) if rc == 0 else None,
            "buttons_mask": f"0x{st.Gamepad.wButtons:04X}" if rc == 0 else None,
        })
    return out


def enumerate_sdl3(dll_path: str = DEFAULT_SDL3_DLL) -> dict:
    sdl = ctypes.CDLL(dll_path)
    sdl.SDL_GetVersion.restype = ctypes.c_int
    ver = sdl.SDL_GetVersion()
    ver_str = f"{ver // 1_000_000}.{(ver // 1_000) % 1_000}.{ver % 1_000}"

    SDL_INIT_JOYSTICK = 0x00000200
    SDL_INIT_GAMEPAD = 0x00002000
    sdl.SDL_Init.argtypes = [ctypes.c_uint32]
    sdl.SDL_Init.restype = ctypes.c_bool
    sdl.SDL_Init(SDL_INIT_JOYSTICK | SDL_INIT_GAMEPAD)

    sdl.SDL_GetJoysticks.argtypes = [ctypes.POINTER(ctypes.c_int)]
    sdl.SDL_GetJoysticks.restype = ctypes.POINTER(ctypes.c_uint32)
    sdl.SDL_free.argtypes = [ctypes.c_void_p]
    sdl.SDL_GetJoystickNameForID.argtypes = [ctypes.c_uint32]
    sdl.SDL_GetJoystickNameForID.restype = ctypes.c_char_p
    sdl.SDL_GetJoystickPathForID.argtypes = [ctypes.c_uint32]
    sdl.SDL_GetJoystickPathForID.restype = ctypes.c_char_p
    sdl.SDL_OpenJoystick.argtypes = [ctypes.c_uint32]
    sdl.SDL_OpenJoystick.restype = ctypes.c_void_p
    sdl.SDL_GetJoystickSerial.argtypes = [ctypes.c_void_p]
    sdl.SDL_GetJoystickSerial.restype = ctypes.c_char_p
    sdl.SDL_CloseJoystick.argtypes = [ctypes.c_void_p]
    sdl.SDL_CloseJoystick.restype = None
    sdl.SDL_GetJoystickVendorForID.argtypes = [ctypes.c_uint32]
    sdl.SDL_GetJoystickVendorForID.restype = ctypes.c_uint16
    sdl.SDL_GetJoystickProductForID.argtypes = [ctypes.c_uint32]
    sdl.SDL_GetJoystickProductForID.restype = ctypes.c_uint16
    sdl.SDL_GetJoystickPlayerIndexForID.argtypes = [ctypes.c_uint32]
    sdl.SDL_GetJoystickPlayerIndexForID.restype = ctypes.c_int
    sdl.SDL_IsGamepad.argtypes = [ctypes.c_uint32]
    sdl.SDL_IsGamepad.restype = ctypes.c_bool
    sdl.SDL_GetJoystickGUIDForID.argtypes = [ctypes.c_uint32]
    sdl.SDL_GetJoystickGUIDForID.restype = SDL_GUID

    count = ctypes.c_int(0)
    ids_ptr = sdl.SDL_GetJoysticks(ctypes.byref(count))
    devices = []
    for i in range(count.value):
        jid = ids_ptr[i]
        pidx = sdl.SDL_GetJoystickPlayerIndexForID(jid)
        joy = sdl.SDL_OpenJoystick(jid)
        serial_raw = sdl.SDL_GetJoystickSerial(joy) if joy else None
        serial_str = serial_raw.decode("utf-8", "replace") if serial_raw else None
        if joy:
            sdl.SDL_CloseJoystick(joy)
        devices.append({
            "enum_order": i,
            "sdl_instance_id": int(jid),
            "pcsx2_binding_prefix": f"SDL-{pidx if pidx >= 0 else i}",
            "player_index": int(pidx),
            "is_gamepad": bool(sdl.SDL_IsGamepad(jid)),
            "name": (sdl.SDL_GetJoystickNameForID(jid) or b"").decode("utf-8", "replace"),
            "path": (sdl.SDL_GetJoystickPathForID(jid) or b"").decode("utf-8", "replace"),
            "serial": serial_str,
            "vid": f"0x{sdl.SDL_GetJoystickVendorForID(jid):04X}",
            "pid": f"0x{sdl.SDL_GetJoystickProductForID(jid):04X}",
            "guid": bytes(sdl.SDL_GetJoystickGUIDForID(jid).data).hex(),
        })
    if ids_ptr:
        sdl.SDL_free(ids_ptr)
    sdl.SDL_Quit()
    return {"sdl3_version": ver_str, "count": count.value, "devices": devices}


def listen_pins(timeout_s: float, target_pins: dict[str, tuple[str, ...]]) -> int:
    """Monitora todos os slots XInput simultaneamente com detecção de borda de subida (rising-edge)."""
    xinput = ctypes.WinDLL("XInput1_4.dll")
    xinput.XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
    xinput.XInputGetState.restype = wintypes.DWORD

    prev_buttons = {slot: 0 for slot in range(4)}
    buffers: dict[int, list[str]] = {slot: [] for slot in range(4)}
    matched: dict[str, str] = {}

    t_end = time.monotonic() + timeout_s
    while time.monotonic() < t_end:
        for slot in range(4):
            st = XINPUT_STATE()
            if xinput.XInputGetState(slot, ctypes.byref(st)) != 0:
                prev_buttons[slot] = 0
                continue
            cur = st.Gamepad.wButtons
            rising = cur & (~prev_buttons[slot])
            prev_buttons[slot] = cur
            if rising:
                for mask, btn_name in XINPUT_BUTTONS.items():
                    if rising & mask:
                        buffers[slot].append(btn_name)
                        buffers[slot] = buffers[slot][-3:]
                        print(f"[XInput-{slot} / SDL-{slot}] toque={btn_name} janela={buffers[slot]}", flush=True)
                        win_tuple = tuple(buffers[slot])
                        for player_label, pin in target_pins.items():
                            if player_label not in matched and win_tuple == pin:
                                matched[player_label] = f"SDL-{slot} (XInput-{slot})"
                                print(f"==> VINCULADO: {player_label} -> {matched[player_label]} via PIN {pin}", flush=True)
        if target_pins and len(matched) == len(target_pins):
            break
        time.sleep(0.015)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Diagnóstico R04 de controles SDL3/XInput e PIN de 3 botões")
    ap.add_argument("--sdl-dll", default=DEFAULT_SDL3_DLL)
    ap.add_argument("--listen-seconds", type=float, default=0.0, help="Escuta toques XInput por N segundos para teste de PIN")
    args = ap.parse_args()

    report = {
        "xinput": enumerate_xinput(),
        "sdl3": enumerate_sdl3(args.sdl_dll),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.listen_seconds > 0:
        pins = {"Player 1": ("X", "X", "Y"), "Player 2": ("B", "A", "X")}
        listen_pins(args.listen_seconds, pins)
    return 0


if __name__ == "__main__":
    sys.exit(main())
