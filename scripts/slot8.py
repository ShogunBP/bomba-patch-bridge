"""Experimental PCSX2 v2.8.2 adapter. Only accepts a fresh main menu."""
import json
import socket
import struct
import sys
import time
import prepare_match as pm


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def command(body):
    with socket.create_connection(('127.0.0.1', 28011), timeout=3) as sock:
        sock.sendall(struct.pack('<I', len(body)+4) + body)
        check(pm.pine_recv_exact(sock, 5) == struct.pack('<IB', 5, 0), 'PINE recusou o comando.')


def read(client):
    s = client.query()
    check(s['serial'] == pm.EXPECTED_SERIAL and s['crc'] == pm.EXPECTED_CRC, 'Jogo incompatível.')
    check(s['vm_status'] == 0, 'Retome a emulação.')
    check(s['stats_ptr'] == 0, 'Partida ativa ou estado desconhecido.')
    return s


def main_menu(client):
    check(pm.is_main_menu(read(client)), 'Volte ao menu principal após iniciar o jogo.')


def wait(client, target, previous):
    deadline = time.monotonic()+10
    while time.monotonic() < deadline:
        s = read(client)
        if s['screen_id'] == target:
            return s
        check(s['screen_id'] == previous, 'Transição inesperada.')
        time.sleep(.12)
    raise TimeoutError('Tempo esgotado. Confira o Slot 8 e o mapeamento da tecla X.')


def values(s):
    return s['home_id'], s['away_id'], s['cfg_subs'], s['cfg_dur']


def at_rules(s):
    check(s['screen_id'] == 16 and s['rules_row'] == 0, 'Tela ou cursor fora da configuração.')


def prepare(client, driver, spec, send=command):
    h, a = spec['home']['id'], spec['away']['id']
    subs, dur = spec['substitutions'], spec['durationCode']
    check(h != a and 64 <= h <= 199 and 64 <= a <= 199 and subs in range(3,7)
          and dur in range(6) and spec['durationMinutes'] == (dur+1)*5
          and spec['autoKickoff'] is False, 'Parâmetros inválidos.')
    main_menu(client)
    driver.ensure_focus()
    main_menu(client)
    send(bytes([10, 8]))
    wait(client, 16, 31)
    time.sleep(.35)
    s = read(client)
    at_rules(s)
    check(values(s)[:2] == (84,85), 'Slot 8 incompatível. Use Figueirense x Botafogo.')
    send(struct.pack('<BIHBIHBIBBIB', 5, pm.ADDR_HOME_ID, h, 5, pm.ADDR_AWAY_ID, a,
                     4, pm.ADDR_CFG_SUBS, subs, 4, pm.ADDR_CFG_DUR, dur))
    driver.ensure_focus()
    s = read(client)
    at_rules(s)
    check(values(s) == (h,a,subs,dur), 'Falha na releitura das regras ou times.')
    driver.tap(pm.KEY_CIRCLE)
    wait(client, 31, 16)
    time.sleep(.6)
    s = read(client)
    check(pm.is_pre_match_formation(s) and values(s)[:2] == (h,a)
          and s['committed_subs'] == subs, 'Escalação divergente. Verifique o jogo.')
    return dict(home=h, away=a, substitutions=subs, screen=31)


if __name__ == '__main__':
    try:
        client = pm.TcpPineClient()
        if sys.argv[1] == 'status':
            main_menu(client)
            print(json.dumps(dict(ready=True)))
        elif sys.argv[1] == 'prepare':
            print(json.dumps(prepare(client, pm.Win32InputDriver(), json.loads(sys.argv[2]))))
    except Exception as err:
        print(json.dumps(dict(error=str(err))))
        sys.exit(1)
