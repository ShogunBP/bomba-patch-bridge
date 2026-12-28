#!/usr/bin/env python3
"""Testes automatizados de proteções e falhas do Bypass A (scripts/prepare_match_bypass.py)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prepare_match_bypass as bp  # noqa: E402

SAMPLE_SPEC = {
    "key": "1:1",
    "home": {"id": 191, "gameName": "Boca Juniors"},
    "away": {"id": 179, "gameName": "Real Madrid"},
    "homeKit": 0,
    "awayKit": 1,
    "durationMinutes": 15,
    "durationCode": 2,
    "substitutions": 5,
}


def make_state(**overrides) -> dict:
    st = {
        "vm_status": 0,
        "emulator_version": "PCSX2 v2.8.2",
        "serial": bp.EXPECTED_SERIAL,
        "crc": bp.EXPECTED_CRC,
        "menu_ctx": 1,
        "screen_id": 16,
        "in_match": False,
        "home_id": 84,
        "away_id": 85,
        "home_kit_mask": bp.KIT_MASK_HOME,
        "away_kit_mask": bp.KIT_MASK_AWAY,
        "home_kit": 0,
        "away_kit": 1,
        "committed_dur": 0,
        "committed_subs": 0,
        "rules_row": 0,
        "cfg_subs": 3,
        "cfg_dur": 1,
    }
    st.update(overrides)
    return st


class FakePineBypass:
    def __init__(self, states: list[dict] | dict, load_err: Exception | None = None) -> None:
        self.states = list(states) if isinstance(states, list) else [states]
        self.idx = 0
        self.loaded_slots: list[int] = []
        self.writes: list[tuple] = []
        self.load_err = load_err

    def query(self) -> dict:
        if self.idx < len(self.states) - 1:
            s = self.states[self.idx]
            self.idx += 1
            return dict(s)
        return dict(self.states[-1])

    def load_state(self, slot: int) -> None:
        if self.load_err:
            raise self.load_err
        self.loaded_slots.append(slot)

    def write_match_config(self, home_id, away_id, home_kit, away_kit, dur_code, subs) -> None:
        self.writes.append((home_id, away_id, home_kit, away_kit, dur_code, subs))


class FakeConfirm:
    def __init__(self, err: Exception | None = None) -> None:
        self.count = 0
        self.err = err

    def confirm(self) -> None:
        if self.err:
            raise self.err
        self.count += 1


class BypassSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.lock_path = os.path.join(self.tmp.name, "test.lock")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_happy_path_validates_readback_and_post_transition(self) -> None:
        pine = FakePineBypass([
            make_state(screen_id=31, committed_subs=0),  # before load (Main Menu)
            make_state(screen_id=16, rules_row=0),       # after load (Slot 8 template)
            make_state(screen_id=16, home_id=191, away_id=179, home_kit=0, away_kit=1, cfg_dur=2, cfg_subs=5),  # readback
            make_state(screen_id=31, home_id=191, away_id=179, committed_dur=2, committed_subs=5),             # formation
        ])
        inp = FakeConfirm()
        res = bp.run_bypass_prepare(
            SAMPLE_SPEC, pine, inp, slot=8, sstates_dir=None, lock_path=self.lock_path,
            load_settle_s=0.0, poll_s=0.01,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["home_id"], 191)
        self.assertEqual(res["away_id"], 179)
        self.assertEqual(res["committed_subs"], 5)
        self.assertEqual(res["committed_duration_code"], 2)
        self.assertFalse(res["auto_kickoff"])
        self.assertEqual(inp.count, 1)

    def test_panel_preserves_formation(self):
        pine = FakePineBypass(make_state(screen_id=31, committed_subs=5))
        with self.assertRaises(bp.VerificationError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, FakeConfirm(), panel=True,
                                  sstates_dir=None, lock_path=self.lock_path)
        self.assertEqual(pine.loaded_slots, [])

    def test_panel_accepts_main_menu_screen_zero(self):
        pine = FakePineBypass([
            make_state(screen_id=0, menu_ctx=1, committed_subs=0),
            make_state(screen_id=16, rules_row=0),
            make_state(
                screen_id=16, home_id=191, away_id=179,
                home_kit_mask=bp.KIT_MASK_HOME, away_kit_mask=bp.KIT_MASK_AWAY,
                home_kit=0, away_kit=1, cfg_dur=2, cfg_subs=5,
            ),
            make_state(screen_id=31, home_id=191, away_id=179, committed_dur=2, committed_subs=5),
        ])
        driver = FakeConfirm()
        res = bp.run_bypass_prepare(
            SAMPLE_SPEC, pine, driver, panel=True, sstates_dir=None,
            lock_path=self.lock_path, load_settle_s=0, poll_s=0.01,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(driver.count, 1)

    def test_panel_rejects_ambiguous_screen_zero_wrong_ctx(self):
        pine = FakePineBypass(make_state(screen_id=0, menu_ctx=2, committed_subs=0))
        with self.assertRaises(bp.VerificationError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, FakeConfirm(), panel=True,
                                  sstates_dir=None, lock_path=self.lock_path)
        self.assertEqual(pine.loaded_slots, [])

    def test_panel_rejects_boot_intro_screen(self):
        pine = FakePineBypass(make_state(screen_id=255, menu_ctx=1, committed_subs=0))
        with self.assertRaises(bp.VerificationError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, FakeConfirm(), panel=True,
                                  sstates_dir=None, lock_path=self.lock_path)
        self.assertEqual(pine.loaded_slots, [])

    def test_panel_rejects_mode_select_screen(self):
        pine = FakePineBypass(make_state(screen_id=2, menu_ctx=2, committed_subs=0))
        with self.assertRaises(bp.VerificationError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, FakeConfirm(), panel=True,
                                  sstates_dir=None, lock_path=self.lock_path)
        self.assertEqual(pine.loaded_slots, [])

    def test_panel_rejects_wrong_fixture_template(self):
        pine = FakePineBypass([make_state(screen_id=31), make_state(home_id=191)])
        with self.assertRaises(bp.TemplateError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, FakeConfirm(), panel=True,
                                  sstates_dir=None, lock_path=self.lock_path, load_settle_s=0)
        self.assertEqual(pine.writes, [])

    def test_panel_never_confirms_after_screen_change(self):
        pine = FakePineBypass([make_state(screen_id=31), make_state(),
                               make_state(screen_id=31, home_id=191, away_id=179, cfg_dur=2, cfg_subs=5)])
        driver = FakeConfirm()
        with self.assertRaises(bp.VerificationError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, driver, panel=True,
                                  sstates_dir=None, lock_path=self.lock_path, load_settle_s=0)
        self.assertEqual(driver.count, 0)

    def test_panel_applies_independent_kits(self):
        spec = {**SAMPLE_SPEC, "homeKit": 1, "awayKit": 0}
        pine = FakePineBypass([
            make_state(screen_id=0, menu_ctx=1),
            make_state(home_kit_mask=bp.KIT_MASK_HOME, away_kit_mask=bp.KIT_MASK_AWAY, home_kit=0, away_kit=1),
            make_state(
                home_id=191, away_id=179, cfg_dur=2, cfg_subs=5,
                home_kit_mask=bp.KIT_MASK_AWAY, away_kit_mask=bp.KIT_MASK_HOME,
                home_kit=1, away_kit=0,
            ),
            make_state(screen_id=31, home_id=191, away_id=179, committed_dur=2, committed_subs=5),
        ])
        driver = FakeConfirm()
        res = bp.run_bypass_prepare(
            spec, pine, driver, panel=True, sstates_dir=None,
            lock_path=self.lock_path, load_settle_s=0,
        )
        self.assertEqual(pine.writes, [(191, 179, 1, 0, 2, 5)])
        self.assertEqual(res["home_kit"], 1)
        self.assertEqual(res["away_kit"], 0)
        self.assertEqual(driver.count, 1)

    def test_fails_on_kit_mask_readback_mismatch(self):
        pine = FakePineBypass([
            make_state(screen_id=0, menu_ctx=1),
            make_state(screen_id=16, rules_row=0),
            make_state(
                screen_id=16, home_id=191, away_id=179,
                home_kit_mask=bp.KIT_MASK_HOME, away_kit_mask=bp.KIT_MASK_HOME,  # away mismatch
                home_kit=0, away_kit=1, cfg_dur=2, cfg_subs=5,
            ),
        ])
        driver = FakeConfirm()
        with self.assertRaises(bp.VerificationError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, driver, sstates_dir=None, lock_path=self.lock_path, load_settle_s=0)
        self.assertEqual(driver.count, 0)

    def test_blocks_during_active_match(self) -> None:
        pine = FakePineBypass(make_state(screen_id=31, in_match=True))
        inp = FakeConfirm()
        with self.assertRaises(bp.ActiveMatchError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, inp, sstates_dir=None, lock_path=self.lock_path, load_settle_s=0.0)
        self.assertEqual(pine.loaded_slots, [])
        self.assertEqual(inp.count, 0)

    def test_blocks_concurrent_prepare_with_lock(self) -> None:
        with open(self.lock_path, "w", encoding="ascii") as f:
            f.write("9999")
        pine = FakePineBypass(make_state())
        inp = FakeConfirm()
        with self.assertRaises(bp.ConcurrentPrepareError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, inp, sstates_dir=None, lock_path=self.lock_path, load_settle_s=0.0)

    def test_rejects_missing_template_file(self) -> None:
        pine = FakePineBypass(make_state())
        inp = FakeConfirm()
        with self.assertRaises(bp.TemplateError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, inp, slot=8, sstates_dir=self.tmp.name, lock_path=self.lock_path)

    def test_rejects_incompatible_template_state(self) -> None:
        pine = FakePineBypass([
            make_state(screen_id=31),
            make_state(screen_id=3, rules_row=0),  # wrong screen inside template
        ])
        inp = FakeConfirm()
        with self.assertRaises(bp.TemplateError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, inp, sstates_dir=None, lock_path=self.lock_path, load_settle_s=0.0)

    def test_rejects_incompatible_rom(self) -> None:
        pine = FakePineBypass(make_state(serial="SLUS-00000", crc="00000000"))
        inp = FakeConfirm()
        with self.assertRaises(bp.TemplateError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, inp, sstates_dir=None, lock_path=self.lock_path, load_settle_s=0.0)

    def test_fails_on_write_readback_mismatch(self) -> None:
        pine = FakePineBypass([
            make_state(screen_id=31),
            make_state(screen_id=16, rules_row=0),
            make_state(screen_id=16, home_id=999, away_id=179, home_kit=0, away_kit=1, cfg_dur=2, cfg_subs=5),
        ])
        inp = FakeConfirm()
        with self.assertRaises(bp.VerificationError):
            bp.run_bypass_prepare(SAMPLE_SPEC, pine, inp, sstates_dir=None, lock_path=self.lock_path, load_settle_s=0.0)
        self.assertEqual(inp.count, 0)

    def test_fails_on_pine_disconnect(self) -> None:
        class DisconnectedPine(FakePineBypass):
            def query(self) -> dict:
                raise bp.PineConnectionError("Connection refused")

        with self.assertRaises(bp.PineConnectionError):
            bp.run_bypass_prepare(
                SAMPLE_SPEC, DisconnectedPine(make_state()), FakeConfirm(),
                sstates_dir=None, lock_path=self.lock_path, load_settle_s=0.0,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
