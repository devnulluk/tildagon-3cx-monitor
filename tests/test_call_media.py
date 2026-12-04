import array,base64,io,math,tempfile,unittest,wave
from pathlib import Path
from PIL import Image
from aiohttp import web
from aiohttp.test_utils import TestClient,TestServer
from bridge.call_media import CallMedia,prepare_audio,person_key
from bridge.admin import add_routes,DeviceCommands

def audio(rate=44100):
 out=io.BytesIO()
 with wave.open(out,'wb') as f:
  f.setnchannels(1);f.setsampwidth(2);f.setframerate(rate);f.writeframes(array.array('h',[int(28000*math.sin(i*.2)+1000) for i in range(8820)]).tobytes())
 return out.getvalue()
class MediaTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'media.db';self.media=CallMedia(self.path)
  async def state(request):return {'call_media':self.media.snapshot()}
  app=web.Application();add_routes(app,'a'*40,state,None,None,None,DeviceCommands(),media=self.media)
  self.client=TestClient(TestServer(app));await self.client.start_server();self.headers={'Authorization':'Bearer '+'a'*40,'X-Spaceport-Admin':'1'}
 async def asyncTearDown(self):await self.client.close();self.media.close();self.temp.cleanup()
 async def upload(self):
  return (await self.media.change('ringtone_upload',{'name':'Sample','audio':base64.b64encode(audio()).decode()}))['id']
 async def rule(self,scope,target,id):return await self.media.change('ringtone_rule',dict(scope=scope,target=target,name='Test',ringtone=id))
 async def test_upload_audio_normalized_fades_and_persists(self):
  id=await self.upload();raw=self.media.asset(id)
  with wave.open(io.BytesIO(raw)) as f:
   self.assertEqual(f.getframerate(),44100);values=array.array('h',f.readframes(f.getnframes()))
  self.assertEqual(values[0],0);self.assertEqual(values[-1],0);self.assertLessEqual(max(abs(x) for x in values),26200)
  other=CallMedia(self.path);self.assertEqual(other.asset(id),raw);other.close()
 async def test_precedence_internal_and_group_labels(self):
  id=await self.upload();await self.rule('group','IT',id);await self.rule('priority','*','silent')
  body={'own':{'calls':[{'peer_extension':'223','kind':'queue','queue_name':'IT','priority':True}]}}
  self.media.decorate(body);self.assertEqual(body['own']['calls'][0]['ringtone_id'],'silent')
  await self.rule('person','223',id);self.media.decorate(body);self.assertEqual(body['own']['calls'][0]['ringtone_id'],id)
  await self.rule('person','223','default');self.media.decorate(body);self.assertEqual(body['own']['calls'][0]['ringtone_id'],'silent')
  self.assertEqual(body['ringtone_assets'],[id])
 async def test_internal_photo_without_external_phonebook_entry(self):
  out=io.BytesIO();Image.new('RGB',(40,50),'red').save(out,'JPEG')
  await self.media.change('caller_photo',{'target':'223','image':base64.b64encode(out.getvalue()).decode(),'mode':'full'})
  body={'own':{'calls':[{'peer_extension':'223','kind':'internal'}]}};self.media.decorate(body)
  id=body['own']['calls'][0]['logo_id'];self.assertEqual(len(self.media.asset(id,'pixels')),259200)
  self.assertTrue(self.media.asset(id,'preview').startswith(b'\x89PNG'))
 async def test_admin_capability_required_and_preview_private(self):
  data={'device':'broker','action':'ringtone_upload','value':{'name':'Test','audio':base64.b64encode(audio()).decode()}}
  self.assertEqual((await self.client.post('/admin/api/device',json=data)).status,401)
  self.assertEqual((await self.client.post('/admin/api/device',json=data,headers={'Authorization':'Bearer '+'a'*40})).status,403)
  response=await self.client.post('/admin/api/device',json=data,headers=self.headers);self.assertEqual(response.status,200)
  id=(await response.json())['id'];self.assertEqual((await self.client.get('/admin/api/state?ringtonePreview='+id)).status,401)
  response=await self.client.get('/admin/api/state?ringtonePreview='+id,headers=self.headers);self.assertEqual(response.content_type,'audio/wav')
 async def test_rejects_bad_audio_paths_and_assignment(self):
  for raw in (b'bad',audio(22050)):
   with self.assertRaises(ValueError):prepare_audio(raw)
  for value in ('../secret','x','https://example.com'):
   with self.assertRaises(ValueError):person_key(value)
  with self.assertRaises(ValueError):await self.rule('person','223','f'*64)
  self.assertIsNone(self.media.asset('../secret'))
