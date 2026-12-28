#!/usr/bin/env python3
"""Adaptador principal (Bypass A) para pré-configuração direta de partidas no PCSX2 (SLPM-66374).

Fluxo do Bypass A:
  1. Valida compatibilidade do PCSX2/ROM (SLPM-66374 / CRC 5B8DB9A9).
  2. Impede carregamento do template durante partida ativa (stats_ptr != 0).
  3. Usa arquivo de lock exclusivo para impedir duas preparações simultâneas.
  4. Carrega o save state template (padrão Slot 8, salvo em Menu de Configuração screen_id=16).
  5. Escreve via PINE IPC: Home ID, Away ID, Uniformes (0=titular, 1=reserva), Substituições e Duração.
  6. Relê e valida todos os valores escritos antes de disparar a transição.
  7. Envia 1x Círculo (com confirmação de foco e retorno SendInput) para executar o loader nativo 16 -> 31.
  8. Valida na tela de escalação: screen_id=31, in_match=False, home_id, away_id, committed_dur, committed_subs.
  9. PARA OBRIGATORIAMENTE na tela de escalação — nunca inicia a partida automaticamente.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
import socket
import struct
import sys
import tempfile
import time
from typing import Iterator, Protocol

# Endereços EE validados para Bomba Patch 2009 8.4 (SLPM-66374 / CRC 5B8DB9A9)
ADDR_MENU_CTX = 0x003C7CE8         # uint32: 1=Menu Principal/Boot, 2=Seleção de Modo
ADDR_SCREEN_ID = 0x003C7CF4        # uint32: 255=Boot/Intro, 0=Menu Principal, 16=Regras, 30=Uniforme, 31=Escalação/Partida
ADDR_HOME_KIT_MASK = 0x003C9CE4    # uint8: 0x00=1º uniforme (titular), 0x3F=2º uniforme (reserva; vira 0x07 em screen=31)
ADDR_AWAY_KIT_MASK = 0x003C9CE5    # uint8: 0x00=1º uniforme (titular), 0x3F=2º uniforme (reserva; vira 0x07 em screen=31)
ADDR_HOME_KIT = 0x003CA11C         # uint8: 0=1º uniforme (titular), 1=2º uniforme (reserva)
ADDR_AWAY_KIT = 0x003CA11D         # uint8: 0=1º uniforme (titular), 1=2º uniforme (reserva)
KIT_MASK_HOME = 0x00
KIT_MASK_AWAY = 0x3F
ADDR_STATS_PTR = 0x003CA3F8        # uint32: != 0 apenas em partida ativa
ADDR_HOME_ID = 0x005715B0          # uint16
ADDR_AWAY_ID = 0x005715B2          # uint16
ADDR_COMMITTED_DUR = 0x005715C0    # uint8: 0=5m,1=10m,2=15m,3=20m,4=25m,5=30m (confirmado em 16->31)
ADDR_COMMITTED_SUBS = 0x005715C3   # uint8: 3..6 (confirmado em 16->31)
ADDR_RULES_ROW = 0x008AE060        # uint8: deve ser 0 ("Para opções de formação") no template Slot 8
ADDR_CFG_SUBS = 0x008AEC06         # uint8: substituições no Menu de Configuração (screen_id=16)
ADDR_CFG_DUR = 0x008AEF56          # uint8: duração no Menu de Configuração (screen_id=16)

OP_READ8 = 0
OP_READ16 = 1
OP_READ32 = 2
OP_WRITE8 = 4
OP_WRITE16 = 5
OP_VERSION = 8
OP_SAVESTATE = 9
OP_LOADSTATE = 10
OP_ID = 0x0C
OP_UUID = 0x0D
OP_STATUS = 0x0F
IPC_OK = 0x00

EXPECTED_SERIAL = "SLPM-66374"
EXPECTED_CRC = "5b8db9a9"
EXPECTED_EMULATOR_PREFIX = "PCSX2 v2.8"

DEFAULT_SLOT = 8
DEFAULT_LOCK_PATH = os.path.join(tempfile.gettempdir(), "bomba_patch_bridge_bypass.lock")
DEFAULT_SSTATES_DIR = r"D:\Programas\PCSX2\sstates"

KEY_CIRCLE = ord("X")  # Confirmar em SLPM-66374


class BypassError(RuntimeError):
    code = "BYPASS_ERROR"


class ActiveMatchError(BypassError):
    code = "ACTIVE_MATCH_BLOCKED"


class ConcurrentPrepareError(BypassError):
    code = "CONCURRENT_PREPARE"


class TemplateError(BypassError):
    code = "TEMPLATE_INVALID"


class PineConnectionError(BypassError):
    code = "PINE_DISCONNECTED"


class VerificationError(BypassError):
    code = "VERIFICATION_FAILED"


class FocusError(BypassError):
    code = "FOCUS_FAILED"


class InputError(BypassError):
    code = "INPUT_FAILED"


class PineBypassClient(Protocol):
    def query(self) -> dict: ...
    def load_state(self, slot: int) -> None: ...
    def write_match_config(self, home_id: int, away_id: int, home_kit: int, away_kit: int, dur_code: int, subs: int) -> None: ...


class ConfirmInputDriver(Protocol):
    def confirm(self) -> None: ...


@contextmanager
def prepare_lock(lock_path: str = DEFAULT_LOCK_PATH) -> Iterator[None]:
    """Garante exclusão mútua entre processos para impedir duas preparações simultâneas."""
    fd = None
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode("ascii"))
    except FileExistsError as exc:
        raise ConcurrentPrepareError(f"Outra preparação já está em andamento (lock={lock_path})") from exc
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(lock_path)
        except OSError:
            pass


def check_template_file(slot: int, sstates_dir: str = DEFAULT_SSTATES_DIR, crc: str = EXPECTED_CRC) -> str:
    if not (0 <= slot <= 9):
        raise TemplateError(f"Slot inválido: {slot} (esperado 0..9)")
    expected_name = f"{EXPECTED_SERIAL} ({crc.upper()}).{slot:02d}.p2s"
    full_path = os.path.join(sstates_dir, expected_name)
    if not os.path.isfile(full_path):
        raise TemplateError(f"Template ausente: {full_path}")
    if os.path.getsize(full_path) < 100_000:
        raise TemplateError(f"Template corrompido ou vazio: {full_path}")
    return full_path


# --- Implementação real PINE TCP ---

def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise PineConnectionError("PCSX2 encerrou a conexão PINE")
        buf.extend(chunk)
    return bytes(buf)


def _decode_str(payload: bytes, offset: int) -> tuple[str, int]:
    slen = struct.unpack_from("<I", payload, offset)[0]
    raw = payload[offset + 4 : offset + 4 + slen].rstrip(b"\x00")
    return raw.decode("utf-8", errors="replace"), offset + 4 + slen


class TcpPineBypassClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 28011, timeout_s: float = 4.0) -> None:
        self.host = host
        self.port = port
        self.timeout_s = timeout_s

    def _transact(self, body: bytes) -> bytes:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout_s) as sock:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.sendall(struct.pack("<I", 4 + len(body)) + body)
                rlen, st = struct.unpack("<IB", _recv_exact(sock, 5))
                if st != IPC_OK:
                    raise VerificationError(f"PINE retornou IPC_FAIL (0x{st:02X})")
                return _recv_exact(sock, rlen - 5) if rlen > 5 else b""
        except OSError as exc:
            raise PineConnectionError(f"Falha ao conectar no PINE {self.host}:{self.port}: {exc}") from exc

    def query(self) -> dict:
        body = (
            bytes([OP_STATUS, OP_VERSION, OP_ID, OP_UUID])
            + struct.pack("<BI", OP_READ32, ADDR_MENU_CTX)
            + struct.pack("<BI", OP_READ32, ADDR_SCREEN_ID)
            + struct.pack("<BI", OP_READ32, ADDR_STATS_PTR)
            + struct.pack("<BI", OP_READ16, ADDR_HOME_ID)
            + struct.pack("<BI", OP_READ16, ADDR_AWAY_ID)
            + struct.pack("<BI", OP_READ8, ADDR_HOME_KIT_MASK)
            + struct.pack("<BI", OP_READ8, ADDR_AWAY_KIT_MASK)
            + struct.pack("<BI", OP_READ8, ADDR_HOME_KIT)
            + struct.pack("<BI", OP_READ8, ADDR_AWAY_KIT)
            + struct.pack("<BI", OP_READ8, ADDR_COMMITTED_DUR)
            + struct.pack("<BI", OP_READ8, ADDR_COMMITTED_SUBS)
            + struct.pack("<BI", OP_READ8, ADDR_RULES_ROW)
            + struct.pack("<BI", OP_READ8, ADDR_CFG_SUBS)
            + struct.pack("<BI", OP_READ8, ADDR_CFG_DUR)
        )
        p = self._transact(body)
        vm_status = struct.unpack_from("<I", p, 0)[0]
        off = 4
        emu_ver, off = _decode_str(p, off)
        serial, off = _decode_str(p, off)
        crc, off = _decode_str(p, off)
        (
            menu_ctx,
            screen_id,
            stats_ptr,
            home_id,
            away_id,
            home_kit_mask,
            away_kit_mask,
            home_kit,
            away_kit,
            committed_dur,
            committed_subs,
            rules_row,
            cfg_subs,
            cfg_dur,
        ) = struct.unpack_from("<IIIHHBBBBBBBBB", p, off)

        return {
            "vm_status": vm_status,
            "emulator_version": emu_ver,
            "serial": serial,
            "crc": crc.lower(),
            "menu_ctx": menu_ctx,
            "screen_id": screen_id,
            "in_match": stats_ptr != 0,
            "home_id": home_id,
            "away_id": away_id,
            "home_kit_mask": home_kit_mask,
            "away_kit_mask": away_kit_mask,
            "home_kit": home_kit,
            "away_kit": away_kit,
            "committed_dur": committed_dur,
            "committed_subs": committed_subs,
            "rules_row": rules_row,
            "cfg_subs": cfg_subs,
            "cfg_dur": cfg_dur,
        }

    def load_state(self, slot: int) -> None:
        self._transact(struct.pack("<BB", OP_LOADSTATE, slot))

    def write_match_config(
        self, home_id: int, away_id: int, home_kit: int, away_kit: int, dur_code: int, subs: int
    ) -> None:
        home_mask = KIT_MASK_AWAY if home_kit == 1 else KIT_MASK_HOME
        away_mask = KIT_MASK_AWAY if away_kit == 1 else KIT_MASK_HOME
        body = (
            struct.pack("<BIH", OP_WRITE16, ADDR_HOME_ID, home_id)
            + struct.pack("<BIH", OP_WRITE16, ADDR_AWAY_ID, away_id)
            + struct.pack("<BIB", OP_WRITE8, ADDR_HOME_KIT_MASK, home_mask)
            + struct.pack("<BIB", OP_WRITE8, ADDR_AWAY_KIT_MASK, away_mask)
            + struct.pack("<BIB", OP_WRITE8, ADDR_HOME_KIT, home_kit)
            + struct.pack("<BIB", OP_WRITE8, ADDR_AWAY_KIT, away_kit)
            + struct.pack("<BIB", OP_WRITE8, ADDR_CFG_DUR, dur_code)
            + struct.pack("<BIB", OP_WRITE8, ADDR_CFG_SUBS, subs)
        )
        self._transact(body)


# --- Implementação real Win32 SendInput (1x Círculo com confirmação de foco) ---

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


def _find_pcsx2_hwnd() -> int:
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
                if cls.value.startswith("Qt") and "Debugger" not in cls.value:
                    found.append(hwnd)
        return True

    user32.EnumWindows(enum_cb, 0)
    if not found:
        raise FocusError("Janela do PCSX2 não encontrada")
    if len(found) != 1:
        raise FocusError("Mantenha apenas uma janela do jogo aberta no PCSX2.")
    return found[0]


class Win32ConfirmDriver:
    def __init__(self, hwnd: int | None = None) -> None:
        self.hwnd = hwnd if hwnd is not None else _find_pcsx2_hwnd()

    def _ensure_focus(self) -> None:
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
            raise FocusError("Falha ao confirmar foco na janela do PCSX2")

    def confirm(self) -> None:
        self._ensure_focus()
        scan = user32.MapVirtualKeyW(KEY_CIRCLE, MAPVK_VK_TO_VSC)
        for flags in (0, KEYEVENTF_KEYUP):
            if flags == 0 and user32.GetForegroundWindow() != self.hwnd:
                raise FocusError("Perda de foco durante envio de Círculo")
            inp = INPUT()
            inp.type = INPUT_KEYBOARD
            inp.u.ki = KEYBDINPUT(wVk=KEY_CIRCLE, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
            sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            if sent != 1:
                raise InputError(f"SendInput falhou (sent={sent}, win32_err={ctypes.get_last_error()})")
            time.sleep(0.12 if flags == 0 else 0.10)


# --- Núcleo do Bypass A ---

def run_bypass_prepare(
    spec: dict,
    pine: PineBypassClient,
    inp: ConfirmInputDriver,
    *,
    slot: int = DEFAULT_SLOT,
    sstates_dir: str | None = DEFAULT_SSTATES_DIR,
    lock_path: str = DEFAULT_LOCK_PATH,
    load_settle_s: float = 0.25,
    transition_timeout_s: float = 10.0,
    poll_s: float = 0.12,
    post_render_wait_s: float = 0.0,
    panel: bool = False,
) -> dict:
    t0 = time.perf_counter()
    with prepare_lock(lock_path):
        # 1. Verifica arquivo de template (se diretório configurado)
        template_path = check_template_file(slot, sstates_dir) if sstates_dir else None

        # 2. Valida emulador, ROM e bloqueia execução durante partida ativa
        st_before = pine.query()
        if st_before["vm_status"] != 0:
            raise BypassError(f"VM não está em Running (status={st_before['vm_status']})")
        if not st_before["emulator_version"].startswith(EXPECTED_EMULATOR_PREFIX):
            raise TemplateError(f"Versão de emulador incompatível: {st_before['emulator_version']}")
        if st_before["serial"] != EXPECTED_SERIAL or st_before["crc"] != EXPECTED_CRC:
            raise TemplateError(f"ROM incompatível: {st_before['serial']} ({st_before['crc']})")
        if st_before["in_match"]:
            raise ActiveMatchError("Abortado: partida ativa em andamento; template não será carregado")

        if panel and (
            st_before["committed_subs"] != 0
            or (st_before["screen_id"] == 0 and st_before.get("menu_ctx", 1) != 1)
            or st_before["screen_id"] not in (0, 31)
        ):
            raise VerificationError("Volte ao menu principal. A sessão atual foi preservada.")

        # 3. Carrega o save state template (Menu de Configuração, screen_id=16, rules_row=0)
        pine.load_state(slot)
        if load_settle_s > 0:
            time.sleep(load_settle_s)

        st_tpl = pine.query()
        if st_tpl["screen_id"] != 16 or st_tpl["rules_row"] != 0 or st_tpl["in_match"]:
            raise TemplateError(
                f"Template incompatível no slot {slot}: screen_id={st_tpl['screen_id']}, "
                f"rules_row={st_tpl['rules_row']}, in_match={st_tpl['in_match']}"
            )

        if panel and (st_tpl["home_id"], st_tpl["away_id"]) != (84, 85):
            raise TemplateError("O painel requer o template Figueirense x Botafogo.")
        if st_tpl["vm_status"] != 0 or st_tpl["serial"] != EXPECTED_SERIAL or st_tpl["crc"] != EXPECTED_CRC:
            raise TemplateError("VM ou jogo mudou durante a carga.")

        # 4. Escreve times, uniformes, substituições e duração via PINE
        home_id = int(spec["home"]["id"])
        away_id = int(spec["away"]["id"])
        home_kit = int(spec.get("homeKit", 0))
        away_kit = int(spec.get("awayKit", 0))
        dur_code = int(spec["durationCode"])
        subs = int(spec["substitutions"])

        expected_home_mask = KIT_MASK_AWAY if home_kit == 1 else KIT_MASK_HOME
        expected_away_mask = KIT_MASK_AWAY if away_kit == 1 else KIT_MASK_HOME
        pine.write_match_config(home_id, away_id, home_kit, away_kit, dur_code, subs)

        # 5. Releitura obrigatória dos valores escritos
        if isinstance(inp, Win32ConfirmDriver):
            inp._ensure_focus()
        st_chk = pine.query()
        if (st_chk["screen_id"] != 16 or st_chk["rules_row"] != 0 or st_chk["in_match"]
                or st_chk["vm_status"] != 0 or st_chk["serial"] != EXPECTED_SERIAL
                or st_chk["crc"] != EXPECTED_CRC):
            raise VerificationError("Estado mudou antes da confirmação. Nenhuma tecla enviada.")
        if (
            st_chk["home_id"] != home_id
            or st_chk["away_id"] != away_id
            or st_chk.get("home_kit_mask", expected_home_mask) != expected_home_mask
            or st_chk.get("away_kit_mask", expected_away_mask) != expected_away_mask
            or st_chk["home_kit"] != home_kit
            or st_chk["away_kit"] != away_kit
            or st_chk["cfg_dur"] != dur_code
            or st_chk["cfg_subs"] != subs
        ):
            raise VerificationError(
                f"Releitura pós-escrita divergiu: obtido="
                f"(home={st_chk['home_id']}, away={st_chk['away_id']}, "
                f"hmask={st_chk.get('home_kit_mask')}, amask={st_chk.get('away_kit_mask')}, "
                f"hk={st_chk['home_kit']}, ak={st_chk['away_kit']}, "
                f"dur={st_chk['cfg_dur']}, subs={st_chk['cfg_subs']})"
            )

        # 6. Dispara transição nativa 16 -> 31 com 1 único Círculo (nunca envia kickoff)
        inp.confirm()

        deadline = time.monotonic() + transition_timeout_s
        final_st = None
        while time.monotonic() < deadline:
            cur = pine.query()
            if cur["vm_status"] != 0 or cur["serial"] != EXPECTED_SERIAL or cur["crc"] != EXPECTED_CRC:
                raise VerificationError("VM ou jogo mudou durante a transição.")
            if cur["in_match"]:
                raise VerificationError("ERRO CRÍTICO: partida ativa detectada após transição!")
            if cur["screen_id"] == 31 and cur["committed_subs"] >= 3:
                final_st = cur
                break
            time.sleep(poll_s)

        if final_st is None:
            raise TimeoutError(f"Timeout aguardando tela de escalação (screen_id=31) após transição do slot {slot}")

        # 7. Validação pós-transição
        if final_st["home_id"] != home_id or final_st["away_id"] != away_id:
            raise VerificationError(
                f"IDs dos times divergiram na escalação: esperado=({home_id},{away_id}), "
                f"obtido=({final_st['home_id']},{final_st['away_id']})"
            )
        if final_st["committed_subs"] != subs:
            raise VerificationError(
                f"Substituições divergiram na escalação: esperado={subs}, obtido={final_st['committed_subs']}"
            )
        if final_st["committed_dur"] != dur_code:
            raise VerificationError(
                f"Duração divergiu na escalação: esperado_code={dur_code}, obtido={final_st['committed_dur']}"
            )

        if post_render_wait_s > 0:
            time.sleep(post_render_wait_s)

        elapsed_ms = round((time.perf_counter() - t0) * 1000)
        return {
            "ok": True,
            "method": "bypass_a_savestate_pine",
            "slot": slot,
            "template_file": os.path.basename(template_path) if template_path else None,
            "screen_id": final_st["screen_id"],
            "in_match": False,
            "auto_kickoff": False,
            "stopped_at": "pre_match_formation",
            "home_id": final_st["home_id"],
            "away_id": final_st["away_id"],
            "home_kit": home_kit,
            "away_kit": away_kit,
            "committed_duration_code": final_st["committed_dur"],
            "duration_minutes": spec["durationMinutes"],
            "committed_subs": final_st["committed_subs"],
            "elapsed_ms": elapsed_ms,
        }


def main() -> int:
    ap = argparse.ArgumentParser(description="Bypass A: preparação direta via SaveState + PINE IPC")
    ap.add_argument("--spec-json")
    ap.add_argument("--panel", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--slot", type=int, default=DEFAULT_SLOT)
    ap.add_argument("--sstates-dir", default=DEFAULT_SSTATES_DIR)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=28011)
    ap.add_argument("--lock-path", default=DEFAULT_LOCK_PATH)
    ap.add_argument("--post-render-wait", type=float, default=0.0)
    args = ap.parse_args()

    try:
        if args.status:
            check_template_file(args.slot, args.sstates_dir)
            st = TcpPineBypassClient(args.host, args.port).query()
            if st["in_match"]:
                raise ActiveMatchError("Partida ativa ou estado desconhecido.")
            if (st["vm_status"] != 0 or not st["emulator_version"].startswith(EXPECTED_EMULATOR_PREFIX)
                    or st["serial"] != EXPECTED_SERIAL or st["crc"] != EXPECTED_CRC):
                raise TemplateError("Confira o jogo, a versão e a execução da VM.")
            if (
                st["committed_subs"] != 0
                or (st["screen_id"] == 0 and st.get("menu_ctx", 1) != 1)
                or st["screen_id"] not in (0, 31)
            ):
                raise VerificationError("Volte ao menu principal antes de preparar.")
            print(json.dumps({"ready": True}))
            return 0
        spec = json.loads(args.spec_json)
        res = run_bypass_prepare(
            spec,
            TcpPineBypassClient(args.host, args.port),
            Win32ConfirmDriver(),
            panel=args.panel,
            slot=args.slot,
            sstates_dir=args.sstates_dir,
            lock_path=args.lock_path,
            post_render_wait_s=args.post_render_wait,
        )
        print(json.dumps(res, ensure_ascii=True))
        return 0
    except BypassError as exc:
        print(json.dumps({"ok": False, "code": exc.code, "error": str(exc)}, ensure_ascii=True))
        return 1
    except Exception as exc:
        print(json.dumps({"ok": False, "code": "UNEXPECTED_ERROR", "error": str(exc)}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
