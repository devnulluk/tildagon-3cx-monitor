import asyncio,io,tempfile,unittest,importlib.util
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
from bridge.logos import Logos,prepare_image,PublicResolver
from bridge.caller_lookup import CallerBook
from bridge.caller_review import add_routes

class LogoTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.book=CallerBook(Path(self.tmp.name)/'book.sqlite');self.book.review('+441632960000','correct','Example Company');self.logos=Logos(self.book)
 async def asyncTearDown(self):await self.logos.close();await self.book.close();self.tmp.cleanup()
 def image(self):
  b=io.BytesIO();Image.new('RGB',(400,100),'red').save(b,'PNG',compress_level=0);return b.getvalue()
 async def test_fit_full_asset_and_persistence(self):
  first=await self.logos.upload('+441632960000',self.image());self.assertEqual(len(self.logos.asset(first)),259200)
  preview=Image.open(io.BytesIO(self.logos.asset(first,True)));self.assertNotEqual(preview.getpixel((0,0)),(255,0,0))
  second=await self.logos.change_mode('+441632960000','full');self.assertNotEqual(first,second)
  preview=Image.open(io.BytesIO(self.logos.asset(second,True)));self.assertEqual(preview.getpixel((0,0)),(255,0,0))
  self.assertEqual(Logos(self.book).metadata('+441632960000')['id'],second)
 async def test_invalid_upload_does_not_replace_existing(self):
  first=await self.logos.upload('+441632960000',self.image())
  with self.assertRaises(ValueError):await self.logos.upload('+441632960000',b'<svg/>')
  self.assertEqual(self.logos.metadata('+441632960000')['id'],first)
 async def test_svg_paths_render_but_external_resources_are_rejected(self):
  svg=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="red"/></svg>'
  pixels,preview=prepare_image(svg);self.assertEqual(len(pixels),259200)
  for extra in [b'<image href="file:///etc/passwd"/>',b'<use href="https://example.com/test.svg"/>',b'<style>@import "http://127.0.0.1/";</style>']:
   with self.assertRaises(ValueError):prepare_image(svg.replace(b'</svg>',extra+b'</svg>'))
 async def test_private_network_destinations_rejected(self):
  with patch('asyncio.get_running_loop') as loop:
   async def addresses(*a,**k):return [(2,1,0,'',('127.0.0.1',443))]
   loop.return_value.getaddrinfo=addresses
   with self.assertRaises(ValueError):await PublicResolver().resolve('example.invalid',443)
 async def test_phonebook_upload_requires_review_capability(self):
  import base64
  app=web.Application();add_routes(app,self.book,'a'*32,self.logos)
  async with TestClient(TestServer(app)) as c:
   body={'number':'+441632960000','action':'logo_upload','image':base64.b64encode(self.image()).decode(),'mode':'fit'}
   self.assertEqual((await c.post('/lookup/api/review',json=body)).status,401)
   headers={'Authorization':'Bearer '+'a'*32,'X-Caller-Review':'1'}
   self.assertEqual((await c.post('/lookup/api/review',json=body,headers=headers)).status,200)
   r=await c.get('/lookup/api/entries',headers=headers);entry=(await r.json())['entries'][0];self.assertTrue(entry['logo']['id'])
   self.assertEqual((await c.get('/lookup/api/entries?logo='+entry['logo']['id'])).status,401)

class CallerLayoutTests(unittest.TestCase):
 def test_full_name_preserved_and_lines_fit(self):
  p=Path(__file__).resolve().parents[1]/'badge/caller_layout.py';spec=importlib.util.spec_from_file_location('caller_layout',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  name='Likely: Connectix Cabling Systems Limited'
  size,lines=m.fit_name(name,lambda value,size:len(value)*size*.55)
  self.assertEqual(' '.join(line for line,y,width in lines),name)
  self.assertGreater(len(lines),1)
  self.assertTrue(all(len(line)*size*.55<=width for line,y,width in lines))
