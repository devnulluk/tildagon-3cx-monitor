import importlib.util,json,sys,types,unittest
from pathlib import Path
from test_theme_art import Context
ROOT=Path(__file__).resolve().parents[1]
package=types.ModuleType('christmas_fixture');package.__path__=[str(ROOT/'badge')];sys.modules[package.__name__]=package
spec=importlib.util.spec_from_file_location('christmas_fixture.christmas_photo',ROOT/'badge/christmas_photo.py')
photo=importlib.util.module_from_spec(spec);spec.loader.exec_module(photo)
class ChristmasTests(unittest.TestCase):
 def test_all_public_assets_pass_bounded_png_validation(self):
  folder=ROOT/'badge/assets/christmas';entries=json.loads((folder/'manifest.json').read_text())
  self.assertEqual(len(entries),29)
  for name,entry in entries.items():
   self.assertTrue(photo.verify_png(str(folder/(name+'.png')),entry),name)
 def test_selected_day_and_hinged_flap_then_open_picture(self):
  art=photo.ChristmasPhoto(str(ROOT/'badge/assets/christmas'))
  closed=Context();self.assertTrue(art.draw(closed,'advent',7,0))
  images=[v for op,v in closed.operations if op=='image']
  self.assertTrue(any(v[0].endswith('/day07.png') for v in images))
  self.assertEqual([v[3] for v in images if v[0].endswith('/door.png')],[152])
  moving=Context();art.draw(moving,'advent',7,1700)
  flap=[v[3] for op,v in moving.operations if op=='image' and v[0].endswith('/door.png')]
  self.assertTrue(0<flap[0]<152)
  opened=Context();art.draw(opened,'advent',7,3000)
  self.assertFalse(any(op=='image' and v[0].endswith('/door.png') for op,v in opened.operations))
 def test_missing_assets_fall_back_without_crashing(self):
  self.assertFalse(photo.ChristmasPhoto('/nonexistent').draw(Context(),'advent',1,0))
