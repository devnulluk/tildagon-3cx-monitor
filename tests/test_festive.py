import unittest
from test_matrix import MatrixTests,payload
import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('festive',Path(__file__).resolve().parents[1]/'badge/festive.py')
festive=importlib.util.module_from_spec(spec);spec.loader.exec_module(festive)
class FestiveTests(unittest.TestCase):
 def test_lights_respect_saved_brightness_and_change_gently(self):
  for level in (0,.03,.15,1):
   frame=festive.lights(1000,12,level);later=festive.lights(1050,12,level)
   self.assertTrue(all(0<=v<=int(255*level) for rgb in frame for v in rgb))
   self.assertLessEqual(max(abs(a-b) for x,y in zip(frame,later) for a,b in zip(x,y)),3)
 def test_matrix_garland_is_bounded_and_calls_replace_it(self):
  fixture=MatrixTests();fixture.setUp();display=fixture.display(slot=2)
  display.focus_brightness=.2
  self.assertTrue(display.christmas_lights(1000));fixture.drain(display)
  before=fixture.image();self.assertTrue(any(before));self.assertLessEqual(max(before),51)
  display.christmas_lights(1100);fixture.drain(display);self.assertEqual(before,fixture.image())
  display.christmas_lights(1400);fixture.drain(display);self.assertNotEqual(before,fixture.image())
  display.update(payload(calls=[{'state':'ringing','peer_name':'Example','kind':'internal'}]),True,1500)
  self.assertNotEqual(display.last_mode,'christmas')

 def test_blinkenlights_respect_rotation_and_zero_brightness(self):
  base=festive.matrix_scene(1000,90,0)
  self.assertEqual(len(base),162)
  self.assertLessEqual(max(base),90)
  self.assertEqual(set(festive.matrix_scene(1000,0,0)),{0})
  turned=festive.matrix_scene(1000,90,2)
  self.assertEqual(list(turned),list(reversed(base)))
  self.assertEqual(len(festive.matrix_scene(1000,90,1)),162)
  self.assertNotEqual(base,festive.matrix_scene(2400,90,0))

 def test_christmas_pwm_uses_bounded_bursts_and_preserves_zero_mode(self):
  fixture=MatrixTests();fixture.setUp();display=fixture.display(slot=2)
  display.focus_brightness=.35;display.focus_direction=1
  display.christmas_lights(1000);expected=bytes(display._packet[1:])
  fixture.drain(display)
  writes=fixture.backend.bus.frames
  self.assertEqual(fixture.image(),expected)
  self.assertLessEqual(len(writes),16)
  self.assertTrue(any(len(data)>1 for address,register,data in writes))
  self.assertTrue(all(1<=len(data)<=16 for address,register,data in writes))
  self.assertEqual(writes[0][1:],(0x51,b'\x00'))
  self.assertEqual(writes[1][1:],(0x50,b'\x01'))
  self.assertTrue(any(register==0x50 and data==b'\x03' for address,register,data in writes))

 def test_away_blinkenlights_are_half_brightness_and_use_bursts(self):
  f=MatrixTests();f.setUp();d=f.display(slot=2);d.focus_brightness=.7
  d.christmas_lights(1000);f.drain(d);near=f.image()
  d.christmas_lights(1000,away=True);f.drain(d);away=f.image()
  self.assertEqual(d.last_mode,'away_blinken')
  self.assertLessEqual(max(away),255*.35)
  self.assertTrue(all(a<=n and abs(a*2-n)<=2 for a,n in zip(away,near)))
  d.christmas_lights(1400,away=True);f.drain(d)
  self.assertNotEqual(away,f.image())
 def test_led_modes_crossfade_without_steps(self):
  for now in range(0,135000,50):
   a=festive.lights(now,12,1);b=festive.lights(now+50,12,1)
   self.assertLessEqual(max(abs(x-y) for c,d in zip(a,b) for x,y in zip(c,d)),3)
  self.assertNotEqual(festive.lights(1000,12,1),festive.lights(50000,12,1))
