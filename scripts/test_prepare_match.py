#!/usr/bin/env python3
"""Testes automatizados (PINE e entrada simulados) para scripts/prepare_match.py."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prepare_match as pm  # noqa: E402


SAMPLE_SPEC = {
    "key": "1:1",
    "home": {"id": 114, "gameName": "Bayern Munich", "leagueRow": 0, "leagueCol": 2, "index": 10},
    "away": {"id": 86, "gameName": "Atletico MG", "leagueRow": 0, "leagueCol": 1, "index": 2},
    "durationMinutes": 15,
    "durationCode": 2,
    "substitutions": 5,
    "autoKickoff": False,
    "target": "pre_match_formation",
}


def make_state(**overrides) -> dict:
    base = {
        "vm_status": 0,
        "serial": pm.EXPECTED_SERIAL,
        "crc": pm.EXPECTED_CRC,
        "screen_id": 2,
        "in_match": False,
        "home_id": 0,
        "away_id": 0,
        "committed_subs": 0,
        "rules_row": 0,
        "cfg_subs": 3,
        "cfg_dur": 1,
    }
    base.update(overrides)
    return base


class FakePine:
    def __init__(self, states: list[dict] | dict) -> None:
        self.states = list(states) if isinstance(states, list) else [states]
        self.idx = 0

    def query(self) -> dict:
        if self.idx < len(self.states) - 1:
            st = self.states[self.idx]
            self.idx += 1
            return dict(st)
        return dict(self.states[-1])


class RecordingInput:
    def __init__(self, fail_on_call: int | None = None, exc: Exception | None = None) -> None:
        self.taps: list[int] = []
        self.fail_on_call = fail_on_call
        self.exc = exc

    def tap(self, vk: int, hold: float = 0.10, pause: float = 0.22) -> None:
        if self.fail_on_call is not None and len(self.taps) == self.fail_on_call:
            raise self.exc or RuntimeError("Simulated input failure")
        self.taps.append(vk)


class PrepareMatchSafetyTests(unittest.TestCase):
    def test_1_abort_when_started_at_pre_match_formation(self) -> None:
        """Execução iniciada já na tela de escalação (screen_id=31, committed_subs>=3) nunca envia início."""
        pine = FakePine(make_state(screen_id=31, committed_subs=3, home_id=114, away_id=86, in_match=False))
        inp = RecordingInput()
        with self.assertRaises(pm.UnexpectedStateError) as ctx:
            pm.run_prepare(SAMPLE_SPEC, pine, inp, settle_s=0.0, poll_s=0.01)
        self.assertIn("escalação", str(ctx.exception))
        self.assertEqual(inp.taps, [], "Nenhum comando deve ser enviado quando já está na escalação")

    def test_2_abort_on_focus_loss(self) -> None:
        """Perda de foco da janela do PCSX2 aborta imediatamente."""
        pine = FakePine(make_state(screen_id=2))
        inp = RecordingInput(fail_on_call=0, exc=pm.FocusError("Perda de foco simulada"))
        with self.assertRaises(pm.FocusError):
            pm.run_prepare(SAMPLE_SPEC, pine, inp, settle_s=0.0, poll_s=0.01)

    def test_3_abort_on_lost_button_sendinput_zero(self) -> None:
        """Retorno SendInput != 1 (botão perdido) aborta imediatamente."""
        pine = FakePine(make_state(screen_id=2))
        inp = RecordingInput(fail_on_call=0, exc=pm.InputError("SendInput falhou (sent=0)"))
        with self.assertRaises(pm.InputError):
            pm.run_prepare(SAMPLE_SPEC, pine, inp, settle_s=0.0, poll_s=0.01)

    def test_4_abort_on_unexpected_screen_transition(self) -> None:
        """Transição inesperada de screen_id aborta antes de prosseguir."""
        pine = FakePine([
            make_state(screen_id=2),
            make_state(screen_id=2),
            make_state(screen_id=4),
            make_state(screen_id=99),  # tela inesperada ao tentar ir para 4 -> 3
        ])
        inp = RecordingInput()
        with self.assertRaises(pm.UnexpectedStateError):
            pm.run_prepare(SAMPLE_SPEC, pine, inp, settle_s=0.0, poll_s=0.01, screen_timeout_s=0.05)

    def test_5_abort_on_timeout(self) -> None:
        """Timeout aguardando transição de tela aborta com TimeoutError."""
        pine = FakePine(make_state(screen_id=2))  # nunca muda para screen_id=4
        inp = RecordingInput()
        with self.assertRaises(TimeoutError):
            pm.run_prepare(SAMPLE_SPEC, pine, inp, settle_s=0.0, poll_s=0.01, screen_timeout_s=0.04)

    def test_6_abort_when_active_match_detected(self) -> None:
        """Tentativa de preparação com partida ativa (in_match=True) aborta sem enviar teclas."""
        pine = FakePine(make_state(screen_id=31, in_match=True, committed_subs=3))
        inp = RecordingInput()
        with self.assertRaises(pm.UnexpectedStateError) as ctx:
            pm.run_prepare(SAMPLE_SPEC, pine, inp, settle_s=0.0, poll_s=0.01)
        self.assertIn("partida ativa", str(ctx.exception))
        self.assertEqual(inp.taps, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
