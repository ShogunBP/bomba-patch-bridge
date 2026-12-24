#!/usr/bin/env python3
"""Sonda somente-leitura para o PINE IPC do PCSX2 v2.8.2.

O protocolo da versão v2.8.2 usa TCP local no Windows. Este programa nunca
envia os opcodes de escrita, save state ou load state.

Exemplos:
  python investigacao_pine_probe.py --host 127.0.0.1 --port 28011
  python investigacao_pine_probe.py --read32 0x00100000 --required-read

Códigos de saída:
  0 = consultas obrigatórias concluídas; leitura também concluída se solicitada
  2 = falha de transporte/conexão
  3 = resposta PINE inválida, falha IPC ou metadado obrigatório ausente
  4 = leitura solicitada falhou
"""
from __future__ import annotations

import argparse
import socket
import struct
import sys
from dataclasses import dataclass

OP_READ8 = 0
OP_READ16 = 1
OP_READ32 = 2
OP_READ64 = 3
OP_VERSION = 8
OP_TITLE = 0x0B
OP_ID = 0x0C
OP_UUID = 0x0D
OP_GAME_VERSION = 0x0E
OP_STATUS = 0x0F

IPC_OK = 0x00
IPC_FAIL = 0xFF
STATUS_NAMES = {0: "Running", 1: "Paused", 2: "Shutdown"}
MAX_REQUEST = 650_000
MAX_REPLY = 450_000


class PineError(Exception):
    """Erro de protocolo ou resposta IPC negativa."""


class TransportError(PineError):
    """Erro ao abrir ou manter o socket TCP."""


@dataclass
class Reply:
    status_code: int
    payload: bytes


def command(opcode: int, address: int | None = None) -> bytes:
    if address is None:
        return bytes([opcode])
    if not 0 <= address <= 0xFFFFFFFF:
        raise ValueError("endereço deve caber em uint32")
    return bytes([opcode]) + struct.pack("<I", address)


def make_packet(*commands: bytes) -> bytes:
    body = b"".join(commands)
    total = len(body) + 4
    if total < 5 or total > MAX_REQUEST:
        raise ValueError(f"pacote fora do limite PINE: {total}")
    return struct.pack("<I", total) + body


def recv_exact(sock: socket.socket, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise TransportError("PCSX2 encerrou a conexão antes da resposta completa")
        data.extend(chunk)
    return bytes(data)


def decode_u32(data: bytes, context: str) -> int:
    if len(data) != 4:
        raise PineError(f"{context}: esperado 4 bytes, recebido {len(data)}")
    return struct.unpack("<I", data)[0]


def decode_length_prefixed_text(payload: bytes, context: str) -> str:
    if len(payload) < 4:
        raise PineError(f"{context}: resposta sem tamanho do texto")
    size = decode_u32(payload[:4], f"{context}/tamanho")
    if size < 1 or size > MAX_REPLY - 9:
        raise PineError(f"{context}: tamanho de texto inválido: {size}")
    if len(payload) != 4 + size:
        raise PineError(f"{context}: tamanho inconsistente: declarado={size}, payload={len(payload) - 4}")
    raw = payload[4:]
    if raw[-1] != 0:
        raise PineError(f"{context}: texto não termina em NUL")
    try:
        return raw[:-1].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PineError(f"{context}: texto não é UTF-8: {exc}") from exc


def parse_reply(frame: bytes) -> Reply:
    # frame é a resposta sem o prefixo de tamanho: status + payload.
    if len(frame) < 1:
        raise PineError("resposta vazia")
    status = frame[0]
    if status not in (IPC_OK, IPC_FAIL):
        raise PineError(f"código de resultado desconhecido: 0x{status:02X}")
    if status == IPC_FAIL:
        if len(frame) != 1:
            raise PineError(f"falha IPC deveria ter 1 byte, recebeu {len(frame)}")
        raise PineError("PCSX2 respondeu IPC_FAIL (0xFF)")
    return Reply(status, frame[1:])


def transact(sock: socket.socket, *commands: bytes) -> Reply:
    sock.sendall(make_packet(*commands))
    raw_size = recv_exact(sock, 4)
    frame_size = decode_u32(raw_size, "tamanho da resposta")
    if frame_size < 5 or frame_size > MAX_REPLY:
        raise PineError(f"tamanho da resposta inválido: {frame_size}")
    return parse_reply(recv_exact(sock, frame_size - 4))


def query_once(host: str, port: int, opcode: int, address: int | None = None) -> Reply:
    # Uma conexão por consulta facilita reconexão após falha de transporte e
    # evita continuar usando um socket cujo estado possa estar desalinhado.
    try:
        with socket.create_connection((host, port), timeout=3) as sock:
            sock.settimeout(3)
            return transact(sock, command(opcode, address))
    except (OSError, TimeoutError) as exc:
        raise TransportError(f"{host}:{port}: {exc}") from exc


def print_query(name: str, host: str, port: int, opcode: int, decoder) -> tuple[bool, object | None]:
    try:
        reply = query_once(host, port, opcode)
        value = decoder(reply.payload)
        print(f"{name}: OK (0x{reply.status_code:02X}) {value}")
        return True, value
    except PineError as exc:
        print(f"{name}: ERRO {exc}")
        return False, None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=28011)
    parser.add_argument("--read8", type=lambda x: int(x, 0))
    parser.add_argument("--read16", type=lambda x: int(x, 0))
    parser.add_argument("--read32", type=lambda x: int(x, 0))
    parser.add_argument("--read64", type=lambda x: int(x, 0))
    parser.add_argument("--required-read", action="store_true", help="falha se a leitura solicitada falhar")
    args = parser.parse_args()

    print(f"PINE probe: alvo={args.host}:{args.port} somente-leitura=true")
    required_ok = True
    values: dict[str, object] = {}

    for name, opcode, decoder in (
        ("version", OP_VERSION, lambda p: decode_length_prefixed_text(p, "version")),
        ("title", OP_TITLE, lambda p: decode_length_prefixed_text(p, "title")),
        ("serial", OP_ID, lambda p: decode_length_prefixed_text(p, "serial")),
        ("crc", OP_UUID, lambda p: decode_length_prefixed_text(p, "crc")),
        ("game_version", OP_GAME_VERSION, lambda p: decode_length_prefixed_text(p, "game_version")),
        ("status", OP_STATUS, lambda p: f"{decode_u32(p, 'status')} ({STATUS_NAMES.get(decode_u32(p, 'status'), 'Unknown')})"),
    ):
        ok, value = print_query(name, args.host, args.port, opcode, decoder)
        required_ok &= ok
        if value is not None:
            values[name] = value

    reads = [("read8", OP_READ8, args.read8, 1), ("read16", OP_READ16, args.read16, 2),
             ("read32", OP_READ32, args.read32, 4), ("read64", OP_READ64, args.read64, 8)]
    read_requested = False
    read_ok = True
    for name, opcode, address, size in reads:
        if address is None:
            continue
        read_requested = True
        try:
            reply = query_once(args.host, args.port, opcode, address)
            if len(reply.payload) != size:
                raise PineError(f"{name}: esperado {size} bytes, recebido {len(reply.payload)}")
            value = int.from_bytes(reply.payload, "little")
            print(f"{name} 0x{address:08X}: OK (0x{reply.status_code:02X}) uint{size * 8}={value} raw={reply.payload.hex(' ')}")
        except PineError as exc:
            read_ok = False
            print(f"{name} 0x{address:08X}: ERRO {exc}")

    if not required_ok:
        # Transporte não disponível é distinguido da resposta IPC/protocolo.
        return 2 if not values else 3
    if read_requested and (args.required_read or not read_ok):
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
