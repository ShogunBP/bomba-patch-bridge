import unittest
from unittest.mock import Mock, patch
import slot8

spec = dict(home=dict(id=191),away=dict(id=179),substitutions=5,
            durationCode=2,durationMinutes=15,autoKickoff=False)
menu = dict(vm_status=0,serial='SLPM-66374',crc='5b8db9a9',screen_id=31,
            stats_ptr=0,in_match=False,committed_subs=0)
template = dict(menu,screen_id=16,rules_row=0,home_id=84,away_id=85,cfg_subs=3,cfg_dur=1)
patched = dict(template, home_id=191,away_id=179,cfg_subs=5,cfg_dur=2)
formation = dict(patched,screen_id=31,committed_subs=5)


@patch('slot8.time.sleep',lambda _:None)
class TestSlot(unittest.TestCase):
    def setUp(self):
        self.client,self.driver,self.send=Mock(),Mock(),Mock()

    def execute(self,*states):
        self.client.query.side_effect=states
        return slot8.prepare(self.client,self.driver,spec,self.send)

    def test_reject_before_load(self):
        for st in (formation,dict(menu,stats_ptr=1),dict(menu,crc='unknown'),template):
            with self.assertRaises(RuntimeError):
                self.execute(st)
        self.send.assert_not_called()
        self.driver.tap.assert_not_called()

    def test_no_write_for_unexpected_template(self):
        with self.assertRaises(RuntimeError):
            self.execute(menu,menu,template,dict(template,home_id=12))
        self.send.assert_called_once_with(bytes([10,8]))
        self.driver.tap.assert_not_called()

    def test_no_input_for_failed_readback(self):
        with self.assertRaises(RuntimeError):
            self.execute(menu,menu,template,template,dict(patched,cfg_dur=0))
        self.driver.tap.assert_not_called()

    def test_success(self):
        result=self.execute(menu,menu,template,template,patched,formation,formation)
        self.assertEqual(result['screen'],31)
        self.assertEqual(self.send.call_count,2)
        self.driver.tap.assert_called_once_with(ord('X'))
