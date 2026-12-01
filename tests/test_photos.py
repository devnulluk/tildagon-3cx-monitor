import base64
import io
import tempfile
import unittest
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from bridge.photos import Photos, prepare
from bridge.admin import DeviceCommands, add_routes


def picture():
    out = io.BytesIO()
    Image.new('RGB', (80, 40), (240, 10, 20)).save(out, 'JPEG')
    return out.getvalue()


class PhotoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/'photos.sqlite3'
        self.photos = Photos(self.path)
        async def state(request):
            return {'photo_frame': self.photos.snapshot(admin=True)}
        app = web.Application(client_max_size=1024)
        add_routes(app, 'p'*40, state, None, None, None, DeviceCommands(), photos=self.photos)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.headers = {'Authorization': 'Bearer '+'p'*40, 'X-Spaceport-Admin': '1'}

    async def asyncTearDown(self):
        await self.client.close()
        self.photos.close()
        self.temp.cleanup()

    async def test_auth_upload_preview_and_durable_rotation(self):
        data = {'device':'broker','action':'photo_upload','value':{
            'name':'Family <photo>','image':base64.b64encode(picture()).decode(),'mode':'fill'}}
        self.assertGreater(len(str(data)),1024)
        denied = await self.client.post('/admin/api/device', json=data)
        self.assertEqual(denied.status,401)
        result = await self.client.post('/admin/api/device', json=data, headers=self.headers)
        self.assertEqual(result.status,200)
        identifier = (await result.json())['id']
        self.assertEqual(len(self.photos.asset(identifier)),259200)
        preview = await self.client.get('/admin/api/state?photoPreview='+identifier,headers=self.headers)
        self.assertEqual(preview.status,200)
        self.assertEqual(preview.content_type,'image/png')
        with Image.open(io.BytesIO(await preview.read())) as im:
            self.assertEqual(im.size,(360,360))
            self.assertFalse(im.getexif())
        self.assertEqual(set(self.photos.snapshot()['photos'][0]),{'id'})
        other = Photos(self.path)
        self.assertEqual(other.snapshot()['photos'][0]['id'],identifier)
        other.close()
        off = await self.client.post('/admin/api/device',headers=self.headers,json={
            'device':'broker','action':'photo_enabled','value':False})
        self.assertEqual(off.status,200)
        self.assertFalse(self.photos.snapshot()['enabled'])

    async def test_invalid_inputs_and_capacity_do_not_damage_library(self):
        for raw,mode in ((b'<svg></svg>','fill'),(b'nope','fill'),(picture(),'bad')):
            with self.assertRaises(ValueError): prepare(raw,mode)
        with self.assertRaises(ValueError):
            await self.photos.upload({'name':'Bad','mode':'fit','image':'!notbase64!'})
        self.assertIsNone(self.photos.asset('../private'))
        self.assertEqual(self.photos.snapshot()['photos'],[])

    async def test_fit_preserves_image_with_black_letterbox(self):
        raw,preview = prepare(picture(),'fit')
        self.assertEqual(len(raw),259200)
        with Image.open(io.BytesIO(preview)) as im:
            self.assertEqual(im.getpixel((180,0)),(0,0,0))
            self.assertGreater(im.getpixel((180,180))[0],200)
            for y in range(360):
                for x in range(360):
                    if im.getpixel((x,y))[0]>200:self.assertLessEqual((x-179.5)**2+(y-179.5)**2,180**2)

    async def test_original_exif_is_removed_even_without_browser_conversion(self):
        image=Image.new('RGB',(80,80),'green');exif=Image.Exif();exif[315]='PRIVATE ARTIST FIXTURE'
        source=io.BytesIO();image.save(source,'JPEG',exif=exif)
        pixels,preview=prepare(source.getvalue(),'fill')
        with Image.open(io.BytesIO(preview)) as result:self.assertFalse(result.getexif())
        self.assertNotIn(b'PRIVATE ARTIST FIXTURE',preview)
