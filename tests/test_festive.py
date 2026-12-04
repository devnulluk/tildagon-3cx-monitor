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

 def test_snow_tree_respects_rotation_and_zero_brightness(self):
  base=festive.matrix_scene(1000,90,0)
  self.assertEqual(len(base),162)
  self.assertLessEqual(max(base),90)
  self.assertEqual(set(festive.matrix_scene(1000,0,0)),{0})
  turned=festive.matrix_scene(1000,90,2)
  self.assertEqual(list(turned),list(reversed(base)))
  self.assertEqual(len(festive.matrix_scene(1000,90,1)),162)
  self.assertNotEqual(base,festive.matrix_scene(2400,90,0))
