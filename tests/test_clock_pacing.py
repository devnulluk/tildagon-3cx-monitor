import unittest
from unittest.mock import patch
import test_badge as support
class ClockPacingTests(unittest.TestCase):
 def monitor(self):
  module,m,hw=support.BadgeAppTests.live_monitor();m.idle_pages.page=lambda now:'clock'
  for member in m.controller.payload['team']:member.update(state='idle',calls=[])
  return module,m,hw
 def test_idle_clock_redraws_once_each_second(self):
  module,m,hw=self.monitor()
  self.assertTrue(m._clock_frame_due(0));self.assertFalse(m._clock_frame_due(100));self.assertFalse(m._clock_frame_due(999));self.assertTrue(m._clock_frame_due(1000))
 def test_incoming_call_and_menu_bypass_idle_pacing_immediately(self):
  module,m,hw=self.monitor();m._clock_frame_due(0);m.menu_open=True;self.assertTrue(m._clock_frame_due(10));m.menu_open=False
  m.controller.payload['own']['calls']=[{'id':'new','state':'ringing','direction':'inbound'}]
  self.assertTrue(m._clock_frame_due(20))
 def test_stale_leds_remain_visible_amber_without_live_call_status(self):
  module,m,hw=self.monitor();module.time.now=6000;m.update(0)
  self.assertFalse(m.controller.live(m.clock_ms));self.assertTrue(all(c[0]>c[1]>0 and c[2]==0 for c in hw.leds[1:13]));self.assertEqual(m.expansions.colours[-1],(3,1,0))
 def test_brightness_zero_stays_off_during_reconnect(self):
  module,m,hw=self.monitor();m.controller.ring_brightness=0;m.controller.eeh_brightness=0;module.time.now=6000;m.update(0)
  self.assertEqual(hw.leds[1:13],[(0,0,0)]*12);self.assertEqual(m.expansions.colours[-1],(0,0,0))
