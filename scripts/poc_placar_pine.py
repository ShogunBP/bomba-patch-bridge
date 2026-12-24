#!/usr/bin/env python3
"""Prova de Conceito (R03) — Leitura de placar em tempo real via PINE IPC (PCSX2 v2.8.2).

Jogo validado:
  ROM: Bomba Patch 2009 8.4.iso (base World Soccer Winning Eleven 10)
  Serial: SLPM-66374 | CRC: 5B8DB9A9 | Versão: 1.02

Endereços PS2 EE validados (somente-leitura, nunca envia opcodes de escrita):
  - 0x005CDA1C (uint16 LE): Placar Time CASA (estático em .bss; invariante na virada de tempo)
  - 0x005CDA1E (uint16 LE): Placar Time FORA (estático em .bss; invariante na virada de tempo)
  - 0x003CA3F8 (uint32 LE): Ponteiro para tabela dinâmica de estatísticas da partida (0 fora de partida)
      * *(0x003CA3F8) + 0x000 (uint32 LE): Gols CASA na tabela de estatísticas
      * *(0x003CA3F8) + 0x2F6 (uint16 LE): Gols FORA na tabela de estatísticas
  - 0x003CA45C (uint32 LE): Ponteiro para estrutura dinâmica do HUD/cronômetro (0 fora de partida)
      * *(0x003CA45C) + 0x74 (uint16 LE): Placar exibido no lado esquerdo do HUD (inverte no 2º tempo)
      * *(0x003CA45C) + 0x78 (uint16 LE): Placar exibido no lado direito do HUD (inverte no 2º tempo)
      * *(0x003CA45C) + 0x7C (uint16 LE): Minuto do cronômetro
      * *(0x003CA45C) + 0x80 (uint16 LE): Segundo do cronômetro
      * *(0x003CA45C) + 0x84 (uint16 LE): Tempo da partida (0 = 1º tempo, 1 = 2º tempo)
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import socket
import struct
import sys
import time

OP_READ16 = 1
OP_READ32 = 2
OP_ID = 0x0C
OP_UUID = 0x0D
OP_STATUS = 0x0F

IPC_OK = 0x00
STATUS_NAMES = {0: "Running", 1: "Paused", 2: "Shutdown"}

ADDR_HOME_SCORE = 0x005CDA1C
ADDR_AWAY_SCORE = 0x005CDA1E
ADDR_STATS_PTR = 0x003CA3F8
ADDR_HUD_PTR = 0x003CA45C

EXPECTED_SERIAL = "SLPM-66374"
EXPECTED_CRC = "5b8db9a9"


@dataclass
class MatchScoreState:
    vm_status: int
    vm_status_name: str
    serial: str
    crc: str
    in_match: bool
    home_score: int
    away_score: int
    stats_ptr: int
    hud_ptr: int
    half: int | None = None
    clock_min: int | None = None
    clock_sec: int | None = None
    hud_left_score: int | None = None
    hud_right_score: int | None = None


def recv_exact(sock: socket.socket, size: int) -> bytes:
    buf = bytearray()
    while len(buf) < size:
        chunk = sock.recv(size - len(buf))
        if not chunk:
            raise ConnectionError("Conexão encerrada pelo PCSX2 antes do fim do pacote PINE")
        buf.extend(chunk)
    return bytes(buf)


def pine_transact(sock: socket.socket, body: bytes) -> bytes:
    pkt = struct.pack("<I", 4 + len(body)) + body
    sock.sendall(pkt)
    hdr = recv_exact(sock, 5)
    reply_len, status = struct.unpack("<IB", hdr)
    if status != IPC_OK:
        raise RuntimeError(f"PINE retornou IPC_FAIL (0x{status:02X})")
    payload_len = reply_len - 5
    if payload_len < 0:
        raise RuntimeError(f"Tamanho PINE inválido: {reply_len}")
    return recv_exact(sock, payload_len) if payload_len else b""


def decode_pine_str(payload: bytes, offset: int = 0) -> tuple[str, int]:
    slen = struct.unpack_from("<I", payload, offset)[0]
    raw = payload[offset + 4 : offset + 4 + slen]
    text = raw[:-1].decode("utf-8", errors="replace") if raw.endswith(b"\x00") else raw.decode("utf-8", errors="replace")
    return text, offset + 4 + slen


def read_scoreboard(host: str = "127.0.0.1", port: int = 28011) -> MatchScoreState:
    with socket.create_connection((host, port), timeout=3.0) as sock:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        # 1. Consulta status da VM
        st_payload = pine_transact(sock, bytes([OP_STATUS]))
        vm_status = struct.unpack("<I", st_payload)[0]
        vm_name = STATUS_NAMES.get(vm_status, f"Unknown({vm_status})")
        if vm_status == 2:
            return MatchScoreState(vm_status, vm_name, "", "", False, 0, 0, 0, 0)

        # 2. Valida serial + CRC e lê placar estático + ponteiros em um único pacote PINE
        batch = (
            bytes([OP_ID, OP_UUID])
            + struct.pack("<BI", OP_READ16, ADDR_HOME_SCORE)
            + struct.pack("<BI", OP_READ16, ADDR_AWAY_SCORE)
            + struct.pack("<BI", OP_READ32, ADDR_STATS_PTR)
            + struct.pack("<BI", OP_READ32, ADDR_HUD_PTR)
        )
        payload = pine_transact(sock, batch)
        serial, off = decode_pine_str(payload, 0)
        crc, off = decode_pine_str(payload, off)
        home_score, away_score, stats_ptr, hud_ptr = struct.unpack_from("<HHII", payload, off)

        in_match = (0x00100000 <= stats_ptr < 0x02000000) and (0x00100000 <= hud_ptr < 0x02000000)
        state = MatchScoreState(
            vm_status=vm_status,
            vm_status_name=vm_name,
            serial=serial,
            crc=crc.lower(),
            in_match=in_match,
            home_score=home_score,
            away_score=away_score,
            stats_ptr=stats_ptr,
            hud_ptr=hud_ptr,
        )

        # 3. Se em partida ativa, lê metadados complementares do HUD/cronômetro
        if in_match:
            hud_batch = (
                struct.pack("<BI", OP_READ16, hud_ptr + 0x74)
                + struct.pack("<BI", OP_READ16, hud_ptr + 0x78)
                + struct.pack("<BI", OP_READ16, hud_ptr + 0x7C)
                + struct.pack("<BI", OP_READ16, hud_ptr + 0x80)
                + struct.pack("<BI", OP_READ16, hud_ptr + 0x84)
            )
            hp = pine_transact(sock, hud_batch)
            hud_l, hud_r, c_min, c_sec, half = struct.unpack("<5H", hp)
            state.hud_left_score = hud_l
            state.hud_right_score = hud_r
            state.clock_min = c_min
            state.clock_sec = c_sec
            state.half = half

        return state


def format_state(st: MatchScoreState) -> str:
    if st.vm_status == 2:
        return f"[VM={st.vm_status_name}] Sem jogo em execução"
    rom_warn = ""
    if st.serial != EXPECTED_SERIAL or st.crc != EXPECTED_CRC:
        rom_warn = f" [AVISO: ROM {st.serial}/{st.crc} difere do alvo validado {EXPECTED_SERIAL}/{EXPECTED_CRC}]"
    if not st.in_match:
        return f"[VM={st.vm_status_name}] {st.serial} ({st.crc}) | Fora de partida (menus) | ultimo_bss={st.home_score}x{st.away_score}{rom_warn}"
    half_label = f"{(st.half or 0) + 1}ºT"
    clock_label = f"{st.clock_min:02d}:{st.clock_sec:02d}"
    return (
        f"[VM={st.vm_status_name}] {st.serial} ({st.crc}) | "
        f"PLACAR: CASA {st.home_score} x {st.away_score} FORA | "
        f"Tempo: {half_label} {clock_label} | "
        f"HUD(E/D): {st.hud_left_score}-{st.hud_right_score} | "
        f"Ptrs(stats=0x{st.stats_ptr:08X}, hud=0x{st.hud_ptr:08X}){rom_warn}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="PoC somente-leitura de placar Bomba Patch via PINE IPC")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=28011)
    ap.add_argument("--watch", action="store_true", help="Monitora continuamente mudanças de placar/tempo")
    ap.add_argument("--interval", type=float, default=0.5, help="Intervalo de polling em segundos no modo --watch")
    ap.add_argument("--json", action="store_true", help="Emite saída em JSON")
    args = ap.parse_args()

    if not args.watch:
        st = read_scoreboard(args.host, args.port)
        if args.json:
            print(json.dumps(st.__dict__, ensure_ascii=False))
        else:
            print(format_state(st))
        return 0

    last_key = None
    while True:
        try:
            st = read_scoreboard(args.host, args.port)
            key = (st.vm_status, st.in_match, st.home_score, st.away_score, st.half, st.clock_min)
            if key != last_key:
                if args.json:
                    print(json.dumps(st.__dict__, ensure_ascii=False), flush=True)
                else:
                    print(format_state(st), flush=True)
                last_key = key
        except OSError as exc:
            err_key = ("ERR", str(exc))
            if err_key != last_key:
                print(f"[DESCONECTADO] {exc}", flush=True)
                last_key = err_key
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
