#!/usr/bin/env python3
"""Driver experimental de pré-configuração automática de partidas no PCSX2 (SLPM-66374).

Combina:
  - Leitura somente-leitura via PINE IPC (estado da tela, cursor de regras, IDs dos times, partida ativa).
  - Simulação de controle via SendInput (teclado mapeado no Pad1) com confirmação de foco e retorno.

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
from typing import Protocol

# Endereços EE validados para Bomba Patch 2009 8.4 (SLPM-66374 / CRC 5B8DB9A9)
ADDR_SCREEN_ID = 0x003C7CF4       # uint32: 255=Boot, 0=Intro, 2=Modo, 4=Jogadores, 3=Times, 30=Uniforme, 16=Regras, 31=Main/Formação/Partida
ADDR_STATS_PTR = 0x003CA3F8       # uint32: != 0 apenas em partida ativa
ADDR_HOME_ID = 0x005715B0         # uint16
ADDR_AWAY_ID = 0x005715B2         # uint16
ADDR_COMMITTED_SUBS = 0x005715C3  # uint8: 0 fora de escalação/partida; >=3 na escalação/partida
ADDR_RULES_ROW = 0x008AE060       # uint8: linha do cursor em Menu de Configuração (0=topo, 7=subs, 9=duração)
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

KEY_UP = ord("W")
KEY_DOWN = ord("S")
KEY_LEFT = ord("A")
KEY_RIGHT = ord("D")
KEY_CIRCLE = ord("X")  # Confirmar em SLPM-66374
KEY_CROSS = ord("Z")   # Voltar/Cancelar em SLPM-66374
KEY_START = ord("3")


class PrepareError(RuntimeError):
    """Erro base de preparação segura."""


class FocusError(PrepareError):
    """Falha ao obter ou confirmar foco na janela do PCSX2."""


class InputError(PrepareError):
    """Falha no envio de entrada via Win32 SendInput."""


class UnexpectedStateError(PrepareError):
    """Estado de tela, cursor ou partida inesperado."""


class PineClient(Protocol):
    def query(self) -> dict: ...


class InputDriver(Protocol):
    def tap(self, vk: int, hold: float = 0.10, pause: float = 0.22) -> None: ...


# --- Implementações reais Win32 + PINE ---

user32 = ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
MAPVK_VK_TO_VSC = 0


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
        raise FocusError("Janela do PCSX2 não encontrada")
    return found[0]


class Win32InputDriver:
    def __init__(self, hwnd: int | None = None) -> None:
        self.hwnd = hwnd if hwnd is not None else find_pcsx2_hwnd()

    def ensure_focus(self) -> None:
        if user32.GetForegroundWindow() == self.hwnd:
            return
        if user32.IsIconic(self.hwnd):
            user32.ShowWindow(self.hwnd, 9)
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
        user32.SetWindowPos(self.hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        if fg_tid and fg_tid != cur_tid:
            user32.AttachThreadInput(cur_tid, fg_tid, True)
        user32.BringWindowToTop(self.hwnd)
        user32.SetForegroundWindow(self.hwnd)
        if fg_tid and fg_tid != cur_tid:
            user32.AttachThreadInput(cur_tid, fg_tid, False)
        time.sleep(0.12)
        if user32.GetForegroundWindow() != self.hwnd:
            raise FocusError("Falha ao confirmar foco na janela do PCSX2 antes de enviar entrada")

    def tap(self, vk: int, hold: float = 0.10, pause: float = 0.22) -> None:
        self.ensure_focus()
        scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
        for flags in (0, KEYEVENTF_KEYUP):
            if user32.GetForegroundWindow() != self.hwnd:
                raise FocusError("Perda de foco da janela do PCSX2 durante envio de tecla")
            inp = INPUT()
            inp.type = INPUT_KEYBOARD
            inp.u.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
            sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            if sent != 1:
                raise InputError(f"SendInput falhou (sent={sent}, win32_err={ctypes.get_last_error()})")
            time.sleep(hold if flags == 0 else pause)


def pine_recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise ConnectionError("PCSX2 fechou a conexão PINE")
        buf.extend(c)
    return bytes(buf)


class TcpPineClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 28011) -> None:
        self.host = host
        self.port = port

    def query(self) -> dict:
        body = (
            bytes([OP_STATUS, OP_ID, OP_UUID])
            + struct.pack("<BI", OP_READ32, ADDR_SCREEN_ID)
            + struct.pack("<BI", OP_READ32, ADDR_STATS_PTR)
            + struct.pack("<BI", OP_READ16, ADDR_HOME_ID)
            + struct.pack("<BI", OP_READ16, ADDR_AWAY_ID)
            + struct.pack("<BI", OP_READ8, ADDR_COMMITTED_SUBS)
            + struct.pack("<BI", OP_READ8, ADDR_RULES_ROW)
            + struct.pack("<BI", OP_READ8, ADDR_CFG_SUBS)
            + struct.pack("<BI", OP_READ8, ADDR_CFG_DUR)
        )
        with socket.create_connection((self.host, self.port), timeout=3.0) as s:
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

        screen_id, stats_ptr, home_id, away_id, committed_subs, rules_row, cfg_subs, cfg_dur = struct.unpack_from(
            "<IIHHBBBB", payload, off
        )
        return {
            "vm_status": vm_status,
            "serial": serial,
            "crc": crc,
            "screen_id": screen_id,
            "stats_ptr": stats_ptr,
            "in_match": 0x00100000 <= stats_ptr < 0x02000000,
            "home_id": home_id,
            "away_id": away_id,
            "committed_subs": committed_subs,
            "rules_row": rules_row,
            "cfg_subs": cfg_subs,
            "cfg_dur": cfg_dur,
        }


# --- Máquina de estados e validações ---

def is_pre_match_formation(st: dict) -> bool:
    """Desambigua screen_id=31: Escalação Pré-Partida tem committed_subs>=3 e in_match=False."""
    return st["screen_id"] == 31 and not st["in_match"] and st["committed_subs"] >= 3


def is_main_menu(st: dict) -> bool:
    """Desambigua screen_id=31: Menu Principal tem committed_subs==0 e in_match=False."""
    return st["screen_id"] == 31 and not st["in_match"] and st["committed_subs"] == 0


def assert_safe_to_continue(pine: PineClient, expected_screen: int | None = None) -> dict:
    st = pine.query()
    if st["vm_status"] != 0:
        raise UnexpectedStateError(f"VM não está em Running (status={st['vm_status']})")
    if st["in_match"]:
        raise UnexpectedStateError("Abortado: partida ativa detectada durante preparação")
    if is_pre_match_formation(st) and expected_screen != 31:
        raise UnexpectedStateError("Abortado: jogo já está na tela de escalação pré-partida (nunca envia início)")
    if expected_screen is not None and st["screen_id"] != expected_screen:
        raise UnexpectedStateError(
            f"Transição inesperada: esperado screen_id={expected_screen}, obtido={st['screen_id']}"
        )
    return st


def wait_for_screen(
    pine: PineClient, target_screen: int, timeout_s: float = 12.0, poll_s: float = 0.15
) -> dict:
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        st = pine.query()
        last = st
        if st["in_match"]:
            raise UnexpectedStateError("Abortado: partida ativa detectada durante preparação")
        if st["screen_id"] == target_screen:
            return st
        time.sleep(poll_s)
    raise TimeoutError(
        f"Timeout aguardando screen_id={target_screen} (último={last['screen_id'] if last else None})"
    )


def select_club(pine: PineClient, inp: InputDriver, team: dict) -> None:
    assert_safe_to_continue(pine, expected_screen=3)
    inp.tap(KEY_DOWN, pause=0.22)
    inp.tap(KEY_DOWN, pause=0.22)
    for _ in range(team["leagueRow"]):
        inp.tap(KEY_DOWN, pause=0.22)
    for _ in range(team["leagueCol"]):
        inp.tap(KEY_RIGHT, pause=0.22)
    inp.tap(KEY_CIRCLE, pause=0.55)

    assert_safe_to_continue(pine, expected_screen=3)
    row = team["index"] // 4
    col = team["index"] % 4
    for _ in range(row):
        inp.tap(KEY_DOWN, pause=0.20)
    for _ in range(col):
        inp.tap(KEY_RIGHT, pause=0.20)
    inp.tap(KEY_CIRCLE, pause=0.65)


def run_prepare(
    spec: dict,
    pine: PineClient,
    inp: InputDriver,
    *,
    boot_timeout_s: float = 25.0,
    screen_timeout_s: float = 12.0,
    poll_s: float = 0.15,
    settle_s: float = 0.35,
) -> dict:
    st = pine.query()
    if st["vm_status"] != 0:
        raise UnexpectedStateError(f"VM não está em Running (status={st['vm_status']})")
    if st["serial"] != EXPECTED_SERIAL or st["crc"] != EXPECTED_CRC:
        raise UnexpectedStateError(f"ROM incompatível: {st['serial']} ({st['crc']})")
    if st["in_match"]:
        raise UnexpectedStateError("Abortado: já existe uma partida ativa")
    if is_pre_match_formation(st):
        raise UnexpectedStateError(
            "Abortado: jogo já está na tela de escalação pré-partida (nunca envia confirmação de início)"
        )

    # Se estiver no boot/intro/Main Menu (255, 0 ou 31 com committed_subs==0), navega até Seleção de Modo (screen == 2)
    if st["screen_id"] != 2:
        deadline = time.monotonic() + boot_timeout_s
        while time.monotonic() < deadline:
            st = pine.query()
            if st["in_match"]:
                raise UnexpectedStateError("Abortado: partida ativa detectada durante boot")
            if is_pre_match_formation(st):
                raise UnexpectedStateError("Abortado: jogo alcançou tela de escalação inesperadamente")
            if st["screen_id"] == 2:
                break
            if is_main_menu(st):
                inp.tap(KEY_CIRCLE, pause=0.9)
            elif st["screen_id"] in (0, 255):
                inp.tap(KEY_CIRCLE, pause=0.8)
                inp.tap(KEY_START, pause=0.8)
            else:
                raise UnexpectedStateError(f"Tela inicial inesperada: screen_id={st['screen_id']}")
        if st["screen_id"] != 2:
            raise TimeoutError(f"Não alcançou Seleção de Modo (screen=2), último={st['screen_id']}")

    time.sleep(settle_s)
    # 1. Seleção de Modo (Amistoso) -> Configuração do Jogador (screen=4)
    assert_safe_to_continue(pine, expected_screen=2)
    inp.tap(KEY_CIRCLE, pause=0.5)
    wait_for_screen(pine, 4, timeout_s=screen_timeout_s, poll_s=poll_s)
    time.sleep(settle_s)

    # 2. Configuração do Jogador (OK) -> Selecionar Time (screen=3)
    assert_safe_to_continue(pine, expected_screen=4)
    inp.tap(KEY_CIRCLE, pause=0.5)
    wait_for_screen(pine, 3, timeout_s=screen_timeout_s, poll_s=poll_s)
    time.sleep(settle_s)

    # 3. Selecionar Time Casa e Time Fora -> Selecionar Uniforme (screen=30)
    select_club(pine, inp, spec["home"])
    time.sleep(settle_s)
    select_club(pine, inp, spec["away"])
    st = wait_for_screen(pine, 30, timeout_s=screen_timeout_s, poll_s=poll_s)
    if st["home_id"] != spec["home"]["id"] or st["away_id"] != spec["away"]["id"]:
        raise UnexpectedStateError(
            f"Mismatch de times após seleção: esperado=({spec['home']['id']},{spec['away']['id']}), "
            f"obtido=({st['home_id']},{st['away_id']})"
        )
    time.sleep(settle_s)

    # 4. Selecionar Uniforme -> Menu de Configuração (screen=16)
    assert_safe_to_continue(pine, expected_screen=30)
    inp.tap(KEY_CIRCLE, pause=0.5)
    wait_for_screen(pine, 16, timeout_s=screen_timeout_s, poll_s=poll_s)
    time.sleep(settle_s)

    # 5. Menu de Configuração: cursor inicia em "Para opções de formação" (rules_row == 0)
    assert_safe_to_continue(pine, expected_screen=16)
    for _ in range(6):
        inp.tap(KEY_DOWN, pause=0.18)

    st = assert_safe_to_continue(pine, expected_screen=16)
    if st["rules_row"] != 7:
        raise UnexpectedStateError(f"Cursor de substituições inesperado: rules_row={st['rules_row']} (esperado 7)")

    target_subs = spec["substitutions"]
    for _ in range(6):
        st = assert_safe_to_continue(pine, expected_screen=16)
        if st["cfg_subs"] == target_subs:
            break
        inp.tap(KEY_RIGHT if st["cfg_subs"] < target_subs else KEY_LEFT, pause=0.25)
    else:
        raise UnexpectedStateError(f"Falha ao ajustar substituições para {target_subs}")

    inp.tap(KEY_DOWN, pause=0.18)
    inp.tap(KEY_DOWN, pause=0.18)

    st = assert_safe_to_continue(pine, expected_screen=16)
    if st["rules_row"] != 9:
        raise UnexpectedStateError(f"Cursor de duração inesperado: rules_row={st['rules_row']} (esperado 9)")

    target_dur_code = spec["durationCode"]
    for _ in range(8):
        st = assert_safe_to_continue(pine, expected_screen=16)
        if st["cfg_dur"] == target_dur_code:
            break
        inp.tap(KEY_RIGHT if st["cfg_dur"] < target_dur_code else KEY_LEFT, pause=0.25)
    else:
        raise UnexpectedStateError(f"Falha ao ajustar duração para código {target_dur_code}")

    # Pressionar Círculo na linha sobe o cursor para "Para opções de formação" (rules_row == 0)
    inp.tap(KEY_CIRCLE, pause=0.45)
    st = assert_safe_to_continue(pine, expected_screen=16)
    if st["rules_row"] != 0:
        raise UnexpectedStateError(f"Cursor não retornou ao topo após ajuste: rules_row={st['rules_row']}")

    # Segundo Círculo confirma e vai para a tela de Escalação (screen=31, committed_subs>=3)
    inp.tap(KEY_CIRCLE, pause=0.6)
    final_st = wait_for_screen(pine, 31, timeout_s=screen_timeout_s, poll_s=poll_s)

    if final_st["in_match"]:
        raise UnexpectedStateError("ERRO CRÍTICO: entrou em partida ativa em vez de parar na escalação!")
    if not is_pre_match_formation(final_st):
        raise UnexpectedStateError(
            f"screen_id=31 alcançado sem assinatura de escalação (committed_subs={final_st['committed_subs']})"
        )
    if final_st["home_id"] != spec["home"]["id"] or final_st["away_id"] != spec["away"]["id"]:
        raise UnexpectedStateError("Mismatch de times na tela final de escalação")
    if final_st["committed_subs"] != target_subs:
        raise UnexpectedStateError(
            f"Limite de substituições divergente: esperado={target_subs}, obtido={final_st['committed_subs']}"
        )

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
    res = run_prepare(spec, TcpPineClient(args.host, args.port), Win32InputDriver())
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
