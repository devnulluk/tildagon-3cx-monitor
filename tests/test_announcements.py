import asyncio
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient
from bridge.admin import add_routes, DeviceCommands
from bridge.call_media import CallMedia
from bridge.announcements import Announcements, DEFAULTS, phrase, settings

def wav():
    b=io.BytesIO()
    with wave.open(b,'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(22050);f.writeframes(b'\x10\x01'*11025)
    return b.getvalue()

class SpeechTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name);self.count=0;self.fail=False
        (self.path/'token').write_text('a'*40)
        async def speak(request):
            self.assertEqual(request.headers['Authorization'],'Bearer '+'a'*40)
            self.count+=1;await asyncio.sleep(.02)
            if self.fail:return web.Response(status=503)
            response=web.StreamResponse(headers={'Content-Type':'audio/wav'});await response.prepare(request)
            raw=wav()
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
