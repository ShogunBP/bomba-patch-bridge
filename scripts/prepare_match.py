#!/usr/bin/env python3
"""Driver experimental de pré-configuração automática de partidas no PCSX2 (SLPM-66374).

Combina:
  - Leitura somente-leitura via PINE IPC (estado da tela, IDs dos times, regras, detecção de partida).
  - Simulação de controle via SendInput (teclado mapeado no Pad1) para navegação segura.

Nunca envia confirmação de kickoff na tela de escalação (Pre-Match Formation).
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import socket
import struct
import sys
import time

# Endereços EE validados para Bomba Patch 2009 8.4 (SLPM-66374 / CRC 5B8DB9A9)
ADDR_SCREEN_ID = 0x003C7CF4       # uint32: 255=Boot, 2=Modo, 4=Jogadores, 3=Times, 30=Uniforme, 16=Regras, 31=Main/Formação/Partida
ADDR_STATS_PTR = 0x003CA3F8       # uint32: != 0 apenas em partida ativa
ADDR_HOME_ID = 0x005715B0         # uint16
ADDR_AWAY_ID = 0x005715B2         # uint16
ADDR_COMMITTED_SUBS = 0x005715C3  # uint8: limite confirmado ao entrar na tela de escalação
ADDR_CFG_SUBS = 0x008AEC06        # uint8: válido durante screen == 16
ADDR_CFG_DUR = 0x008AEF56         # uint8: válido durante screen == 16 (0=5m,1=10m,2=15m,3=20m,4=25m,5=30m)

OP_READ8 = 0
OP_READ16 = 1
OP_READ32 = 2
OP_ID = 0x0C
OP_UUID = 0x0D
OP_STATUS = 0x0F
IPC_OK = 0x00

EXPECTED_SERIAL = "SLPM-66374"
EXPECTED_CRC = "5b8db9a9"

user32 = ctypes.WinDLL("user32", use_last_error=True)
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
MAPVK_VK_TO_VSC = 0

# Mapeamento padrão do Pad1 (Keyboard) usado durante a automação
KEY_UP = ord("W")
KEY_DOWN = ord("S")
KEY_LEFT = ord("A")
KEY_RIGHT = ord("D")
KEY_CIRCLE = ord("X")  # Confirmar em SLPM-66374
KEY_CROSS = ord("Z")   # Voltar/Cancelar em SLPM-66374
KEY_START = ord("3")


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", INPUT_UNION)]


def find_pcsx2_hwnd() -> int:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_cb(hwnd, _lp):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            t = buf.value
            if "ウイニングイレブン" in t or "PCSX2" in t:
                cls = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls, 256)
                if "Debugger" not in cls.value:
                    found.append(hwnd)
        return True

    user32.EnumWindows(enum_cb, 0)
    if not found:
        raise RuntimeError("Janela do PCSX2 não encontrada")
    return found[0]


def focus_window(hwnd: int) -> None:
    if user32.GetForegroundWindow() == hwnd:
        return
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    # HWND_TOPMOST (-1) -> HWND_NOTOPMOST (-2) garante elevação acima de janelas maximizadas
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
    cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    if fg_tid and fg_tid != cur_tid:
        user32.AttachThreadInput(cur_tid, fg_tid, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    if fg_tid and fg_tid != cur_tid:
        user32.AttachThreadInput(cur_tid, fg_tid, False)
    time.sleep(0.12)


def tap_vk(hwnd: int, vk: int, hold: float = 0.10, pause: float = 0.22) -> None:
    focus_window(hwnd)
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
    for flags in (0, KEYEVENTF_KEYUP):
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.u.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        time.sleep(hold if flags == 0 else pause)


def pine_recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise ConnectionError("PCSX2 fechou a conexão PINE")
        buf.extend(c)
    return bytes(buf)


def pine_query(host: str, port: int) -> dict:
    body = (
        bytes([OP_STATUS, OP_ID, OP_UUID])
        + struct.pack("<BI", OP_READ32, ADDR_SCREEN_ID)
        + struct.pack("<BI", OP_READ32, ADDR_STATS_PTR)
        + struct.pack("<BI", OP_READ16, ADDR_HOME_ID)
        + struct.pack("<BI", OP_READ16, ADDR_AWAY_ID)
        + struct.pack("<BI", OP_READ8, ADDR_COMMITTED_SUBS)
        + struct.pack("<BI", OP_READ8, ADDR_CFG_SUBS)
        + struct.pack("<BI", OP_READ8, ADDR_CFG_DUR)
    )
    with socket.create_connection((host, port), timeout=3.0) as s:
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.sendall(struct.pack("<I", 4 + len(body)) + body)
        rlen, st = struct.unpack("<IB", pine_recv_exact(s, 5))
        if st != IPC_OK:
            raise RuntimeError(f"PINE IPC_FAIL 0x{st:02X}")
        payload = pine_recv_exact(s, rlen - 5)

    vm_status = struct.unpack_from("<I", payload, 0)[0]
    off = 4
    slen = struct.unpack_from("<I", payload, off)[0]
    serial = payload[off + 4 : off + 4 + slen].rstrip(b"\x00").decode("utf-8", "replace")
    off += 4 + slen
    clen = struct.unpack_from("<I", payload, off)[0]
    crc = payload[off + 4 : off + 4 + clen].rstrip(b"\x00").decode("utf-8", "replace").lower()
    off += 4 + clen

    screen_id, stats_ptr, home_id, away_id, committed_subs, cfg_subs, cfg_dur = struct.unpack_from(
        "<IIHHBBB", payload, off
    )
    return {
        "vm_status": vm_status,
        "serial": serial,
        "crc": crc,
        "screen_id": screen_id,
        "in_match": 0x00100000 <= stats_ptr < 0x02000000,
        "home_id": home_id,
        "away_id": away_id,
        "committed_subs": committed_subs,
        "cfg_subs": cfg_subs,
        "cfg_dur": cfg_dur,
    }


def wait_for_screen(host: str, port: int, target_screen: int, timeout_s: float = 12.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        st = pine_query(host, port)
        if st["in_match"]:
            raise RuntimeError("Abortado: partida ativa detectada durante preparação")
        if st["screen_id"] == target_screen:
            return st
        time.sleep(0.15)
    raise TimeoutError(f"Timeout aguardando screen_id={target_screen} (último={st['screen_id']})")


def select_club(hwnd: int, team: dict) -> None:
    # Cursor inicia em Europa A (0,0) -> desce 2x até Clube (0,0), mais leagueRow, depois direita leagueCol
    tap_vk(hwnd, KEY_DOWN, pause=0.22)
    tap_vk(hwnd, KEY_DOWN, pause=0.22)
    for _ in range(team["leagueRow"]):
        tap_vk(hwnd, KEY_DOWN, pause=0.22)
    for _ in range(team["leagueCol"]):
        tap_vk(hwnd, KEY_RIGHT, pause=0.22)
    tap_vk(hwnd, KEY_CIRCLE, pause=0.55)  # abre a liga

    row = team["index"] // 4
    col = team["index"] % 4
    for _ in range(row):
        tap_vk(hwnd, KEY_DOWN, pause=0.20)
    for _ in range(col):
        tap_vk(hwnd, KEY_RIGHT, pause=0.20)
    tap_vk(hwnd, KEY_CIRCLE, pause=0.65)  # confirma time


def run_prepare(spec: dict, host: str, port: int) -> dict:
    hwnd = find_pcsx2_hwnd()
    st = pine_query(host, port)
    if st["vm_status"] != 0:
        raise RuntimeError(f"VM não está em Running (status={st['vm_status']})")
    if st["serial"] != EXPECTED_SERIAL or st["crc"] != EXPECTED_CRC:
        raise RuntimeError(f"ROM incompatível: {st['serial']} ({st['crc']})")
    if st["in_match"]:
        raise RuntimeError("Abortado: já existe uma partida ativa")

    # Se estiver no boot/intro/Main Menu (255 ou 31), navega até Seleção de Modo (screen == 2)
    if st["screen_id"] != 2:
        deadline = time.monotonic() + 25.0
        while time.monotonic() < deadline:
            st = pine_query(host, port)
            if st["screen_id"] == 2:
                break
            if st["screen_id"] == 31:
                tap_vk(hwnd, KEY_CIRCLE, pause=0.9)
            elif st["screen_id"] in (0, 255):
                tap_vk(hwnd, KEY_CIRCLE, pause=0.8)
                tap_vk(hwnd, KEY_START, pause=0.8)
            else:
                raise RuntimeError(f"Tela inicial inesperada: screen_id={st['screen_id']}")
        if st["screen_id"] != 2:
            raise TimeoutError(f"Não alcançou Seleção de Modo (screen=2), último={st['screen_id']}")

    time.sleep(0.35)
    # 1. Seleção de Modo (Amistoso) -> Configuração do Jogador (screen=4)
    tap_vk(hwnd, KEY_CIRCLE, pause=0.5)
    wait_for_screen(host, port, 4, timeout_s=10.0)
    time.sleep(0.35)

    # 2. Configuração do Jogador (OK) -> Selecionar Time (screen=3)
    tap_vk(hwnd, KEY_CIRCLE, pause=0.5)
    wait_for_screen(host, port, 3, timeout_s=10.0)
    time.sleep(0.55)

    # 3. Selecionar Time Casa e Time Fora -> Selecionar Uniforme (screen=30)
    select_club(hwnd, spec["home"])
    time.sleep(0.45)
    select_club(hwnd, spec["away"])
    st = wait_for_screen(host, port, 30, timeout_s=10.0)
    if st["home_id"] != spec["home"]["id"] or st["away_id"] != spec["away"]["id"]:
        raise RuntimeError(
            f"Mismatch de times após seleção: esperado=({spec['home']['id']},{spec['away']['id']}), "
            f"obtido=({st['home_id']},{st['away_id']})"
        )
    time.sleep(0.4)

    # 4. Selecionar Uniforme -> Menu de Configuração (screen=16)
    tap_vk(hwnd, KEY_CIRCLE, pause=0.5)
    st = wait_for_screen(host, port, 16, timeout_s=10.0)
    time.sleep(0.45)

    # 5. Menu de Configuração: cursor inicia em "Para opções de formação";
    #    6x Down -> Substituições (pula Gol Fora desabilitado) e +2x Down -> Duração
    for _ in range(6):
        tap_vk(hwnd, KEY_DOWN, pause=0.18)

    target_subs = spec["substitutions"]
    for _ in range(6):
        st = pine_query(host, port)
        if st["cfg_subs"] == target_subs:
            break
        tap_vk(hwnd, KEY_RIGHT if st["cfg_subs"] < target_subs else KEY_LEFT, pause=0.25)
    else:
        raise RuntimeError(f"Falha ao ajustar substituições para {target_subs}")

    tap_vk(hwnd, KEY_DOWN, pause=0.18)
    tap_vk(hwnd, KEY_DOWN, pause=0.18)

    target_dur_code = spec["durationCode"]
    for _ in range(8):
        st = pine_query(host, port)
        if st["cfg_dur"] == target_dur_code:
            break
        tap_vk(hwnd, KEY_RIGHT if st["cfg_dur"] < target_dur_code else KEY_LEFT, pause=0.25)
    else:
        raise RuntimeError(f"Falha ao ajustar duração para código {target_dur_code}")

    # Pressionar Círculo na linha de opção sobe o cursor para "Para opções de formação";
    # pressionar Círculo uma segunda vez confirma e vai para a tela de Escalação (screen=31).
    tap_vk(hwnd, KEY_CIRCLE, pause=0.45)
    tap_vk(hwnd, KEY_CIRCLE, pause=0.6)
    final_st = wait_for_screen(host, port, 31, timeout_s=12.0)

    if final_st["in_match"]:
        raise RuntimeError("ERRO CRÍTICO: entrou em partida ativa em vez de parar na escalação!")
    if final_st["home_id"] != spec["home"]["id"] or final_st["away_id"] != spec["away"]["id"]:
        raise RuntimeError("Mismatch de times na tela final de escalação")
    if final_st["committed_subs"] != target_subs:
        raise RuntimeError(f"Limite de substituições divergente: esperado={target_subs}, obtido={final_st['committed_subs']}")

    # PARA AQUI: nunca envia confirmação de kickoff!
    return {
        "screen_id": final_st["screen_id"],
        "in_match": final_st["in_match"],
        "home_id": final_st["home_id"],
        "away_id": final_st["away_id"],
        "committed_subs": final_st["committed_subs"],
        "duration_minutes": spec["durationMinutes"],
        "auto_kickoff": False,
        "stopped_at": "pre_match_formation",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec-json", required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=28011)
    args = ap.parse_args()

    spec = json.loads(args.spec_json)
    res = run_prepare(spec, args.host, args.port)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
