import asyncio
import io
import json
import tempfile
import unittest
import wave
import array
import math
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient
from bridge.admin import add_routes, DeviceCommands
from bridge.call_media import CallMedia
from bridge.announcements import Announcements, DEFAULTS, phrase, settings

def wav(seed=0):
    b=io.BytesIO()
    with wave.open(b,'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(22050);f.writeframes(array.array('h',[int(8000*math.sin(2*math.pi*(300+seed)*i/22050)) for i in range(11025)]).tobytes())
    return b.getvalue()

class SpeechTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name);self.count=0;self.fail=False;self.requests=[]
        (self.path/'token').write_text('a'*40)
        async def speak(request):
            self.assertEqual(request.headers['Authorization'],'Bearer '+'a'*40)
            self.requests.append(await request.json());self.count+=1;await asyncio.sleep(.02)
            if self.fail:return web.Response(status=503)
            response=web.StreamResponse(headers={'Content-Type':'audio/wav'});await response.prepare(request)
            raw=wav(sum(ord(c) for c in self.requests[-1].get('voice','majel')))
            for at in range(0,len(raw),3000):
                await response.write(raw[at:at+3000]);await asyncio.sleep(.001)
            await response.write_eof();return response
        app=web.Application();app.router.add_post('/speak',speak)
        self.server=TestServer(app);await self.server.start_server()
        # TestServer's loopback address is explicitly allowed in tests only.
        self.speech=Announcements(str(self.path/'speech.db'),'http://localhost:'+str(self.server.port),str(self.path/'token'))
        await self.speech.start()
    async def asyncTearDown(self):
        await self.speech.close();await self.server.close();self.tmp.cleanup()
    async def test_async_incoming_and_durable_cache(self):
        call=dict(id='one',state='ringing',direction='inbound',peer_name='Example Company',queue_name='IT',peer_number='+441234567890')
        body=dict(connected=True,own=dict(calls=[call]))
        self.speech.decorate(body);self.speech.decorate(body)
        self.assertEqual(len(self.speech.pending),1)
        self.assertNotIn('announcement_id',call)
        await asyncio.gather(*list(self.speech.pending.values()))
        self.speech.decorate(body);identifier=call['announcement_id']
        raw=self.speech.asset(identifier)
        with wave.open(io.BytesIO(raw)) as f:self.assertEqual(f.getframerate(),44100)
        await self.speech.close()
        self.speech=Announcements(str(self.path/'speech.db'),'http://localhost:'+str(self.server.port),str(self.path/'token'));await self.speech.start()
        self.speech.decorate(body);self.assertEqual(call['announcement_id'],identifier);self.assertEqual(self.count,1)
    async def test_outbound_silent_and_answered_never_enqueue(self):
        for change in ({'direction':'outbound'},{'state':'connected'},{'ringtone_id':'silent'}):
            c=dict(state='ringing',direction='inbound',peer_name='Example');c.update(change)
            self.speech.decorate(dict(connected=True,own=dict(calls=[c])))
        self.assertFalse(self.speech.pending)
    async def test_preview_and_disable(self):
        result=await self.speech.preview(dict(caller='Example',route='IT'))
        self.assertIsNotNone(self.speech.asset(result['id']))
        self.speech.save(dict(DEFAULTS,enabled=False,pronunciations={}))
        self.speech.decorate(dict(connected=True,own=dict(calls=[dict(state='ringing',direction='inbound',peer_name='Other')])))
        self.assertFalse(self.speech.pending)
    async def test_try_voice_without_saving_and_separate_cache(self):
        first=await self.speech.preview(dict(caller='Example',route='IT',voice='hal9000'))
        again=await self.speech.preview(dict(caller='Example',route='IT',voice='hal9000'))
        self.assertEqual(first['id'],again['id']);self.assertEqual(self.count,1)
        self.assertEqual(self.speech.config['voice'],'majel')
        original=await self.speech.preview(dict(caller='Example',route='IT',voice='majel'))
        self.assertNotEqual(first['id'],original['id']);self.assertEqual(self.count,2)
        self.assertEqual([r['voice'] for r in self.requests],['hal9000','majel'])
    async def test_queued_generation_captures_voice_before_setting_changes(self):
        text='Incoming transmission from Example.'
        self.speech.enqueue(text)
        self.speech.save(dict(DEFAULTS,voice='jarvis',pronunciations={}))
        await asyncio.gather(*list(self.speech.pending.values()))
        self.assertEqual(self.requests[-1]['voice'],'majel')
        self.assertIsNotNone(self.speech.cached(text,'majel'))
        self.assertIsNone(self.speech.cached(text,'jarvis'))
    async def test_old_settings_migrate_and_selected_voice_persists(self):
        old=dict(DEFAULTS,pronunciations={});old.pop('voice')
        self.speech.db.execute('INSERT INTO settings VALUES(?)',(json.dumps(old),));self.speech.db.commit()
        await self.speech.close()
        self.speech=Announcements(str(self.path/'speech.db'),'http://localhost:'+str(self.server.port),str(self.path/'token'));await self.speech.start()
        self.assertEqual(self.speech.config['voice'],'majel')
        self.speech.save(dict(DEFAULTS,voice='glados',pronunciations={}))
        await self.speech.close()
        self.speech=Announcements(str(self.path/'speech.db'),'http://localhost:'+str(self.server.port),str(self.path/'token'));await self.speech.start()
        self.assertEqual(self.speech.config['voice'],'glados')
    async def test_unlisted_voice_is_rejected_without_request_or_setting_change(self):
        with self.assertRaises(ValueError):await self.speech.preview(dict(caller='Example',route='',voice='../secret'))
        with self.assertRaises(ValueError):self.speech.save(dict(DEFAULTS,voice='unknown',pronunciations={}))
        self.assertEqual(self.count,0);self.assertEqual(self.speech.config['voice'],'majel')
    async def test_worker_failure_leaves_ringing_unchanged(self):
        self.fail=True
        call=dict(id='ring',state='ringing',direction='inbound',peer_name='Example',ringtone_id='a'*64)
        body=dict(connected=True,own=dict(calls=[call]))
        self.speech.decorate(body);await asyncio.gather(*list(self.speech.pending.values()))
        self.speech.decorate(body)
        self.assertNotIn('announcement_id',call)
        self.assertEqual(call['ringtone_id'],'a'*64)
        self.assertEqual(self.speech.status,'speech_unavailable')
        self.assertFalse(self.speech.pending)
    async def test_admin_preview_requires_auth_and_header(self):
        media=CallMedia(self.path/'media.db')
        async def state(request):return {}
        app=web.Application();add_routes(app,'a'*40,state,None,None,None,DeviceCommands(),media=media,speech=self.speech)
        client=TestClient(TestServer(app));await client.start_server()
        try:
            data=dict(device='broker',action='announcement_preview',value=dict(caller='Example',route='IT'))
            self.assertEqual((await client.post('/admin/api/device',json=data)).status,401)
            self.assertEqual((await client.post('/admin/api/device',json=data,headers={'Authorization':'Bearer '+'a'*40})).status,403)
            headers={'Authorization':'Bearer '+'a'*40,'X-Spaceport-Admin':'1'}
            response=await client.post('/admin/api/device',json=data,headers=headers)
            self.assertEqual(response.status,200);identifier=(await response.json())['id']
            self.assertEqual((await client.get('/admin/api/state?ringtonePreview='+identifier)).status,401)
            response=await client.get('/admin/api/state?ringtonePreview='+identifier,headers=headers)
            self.assertEqual(response.status,200);self.assertEqual(response.content_type,'audio/wav')
        finally:await client.close();media.close()
    def test_names_guesses_and_configuration(self):
        c=dict(DEFAULTS,pronunciations={'223':'Tim Brown'})
        self.assertIn('Tim Brown',phrase({'peer_extension':'223'},c))
        self.assertNotIn('01234567890',phrase({'peer_name':'01234567890'},c))
        self.assertIn('likely Example',phrase({'peer_name':'Example','peer_name_likely':True},c))
        with self.assertRaises(ValueError):settings(dict(c,template='{secret}'))
        with self.assertRaises(ValueError):settings(dict(c,volume=100))

if __name__=='__main__':unittest.main()
