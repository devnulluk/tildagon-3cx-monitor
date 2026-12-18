import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from bridge.announcements import Announcements, phrase
from bridge.presence import MyPhonePresenceProvider, _fields, _varint
from bridge.device_preview_page import tablet_preview

def message(identifier, body):
    return b'\x08'+_varint(identifier)+_varint(identifier*8+2)+_varint(len(body))+body

class PreparationTests(unittest.IsolatedAsyncioTestCase):
    async def test_visible_phonebook_is_paged_and_restricted(self):
        provider=object.__new__(MyPhonePresenceProvider)
        requests=[]
        async def lookup(body,decode,timeout):
            requests.append(body)
            contact=b'\x12\x04Test\x22\x03123'
            payload=b'\x0a'+_varint(len(contact))+contact+b'\x10'+_varint(51)
            return decode(message(202,payload))
        provider._lookup_exact=lookup
        result=await provider.list_contacts()
        self.assertEqual(len(result),2)
        self.assertEqual(result[0],{'name':'Test','numbers':['123']})
        envelope=list(_fields(requests[0]));self.assertEqual(envelope[0][2],560)
        fields=list(_fields(envelope[1][2]));sources=[v for f,w,v in fields if f==4]
        self.assertEqual(sources,[1,2048,4096,8192,16384,32768,65536,131072,262144])
        self.assertEqual([v for f,w,v in _fields(list(_fields(requests[1]))[1][2]) if f==2],[50])

    async def test_preparation_covers_books_routes_and_is_reusable(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'token').write_text('a'*40)
            speech=Announcements(p/'cache.db','http://localhost:1234',p/'token')
            source=AsyncMock();source.list_contacts.return_value=[dict(name='Company Example',numbers=['123'])]
            speech.warm_source=source
            generated=[]
            async def generate(text,voice):generated.append((text,voice));return 'a'*64
            speech.generate=generate
            await speech.prewarm({'contacts':{'123':'Company Example'},'queues':{'800':'IT'},'team':[{'extension':'223','name':'TB'}]},{'name':'Partner'})
            self.assertEqual(speech.warm_state['stage'],'complete')
            self.assertEqual(len(generated),7)
            self.assertIn(('Incoming transmission from Company Example through IT.','majel'),generated)
            self.assertIn(('Priority transmission from Partner.','majel'),generated)
            await speech.close()

    async def test_contact_failure_is_visible_and_static_names_still_prepare(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'token').write_text('a'*40)
            speech=Announcements(p/'cache.db','http://localhost:1234',p/'token')
            speech.warm_source=AsyncMock();speech.warm_source.list_contacts.side_effect=RuntimeError('private detail')
            speech.generate=AsyncMock(return_value='b'*64)
            await speech.prewarm({'contacts':{'123':'Example'}})
            self.assertEqual(speech.warm_state['stage'],'partial')
            self.assertTrue(speech.warm_state['contacts_unavailable'])
            self.assertNotIn('private detail',str(speech.snapshot()))
            await speech.close()

    def test_tablet_preview_has_actual_renderer_without_credentials_or_network(self):
        page=tablet_preview()
        self.assertIn('function render(s)',page)
        self.assertIn("e.source!==parent",page)
        self.assertIn("connect-src 'none'",page)
        self.assertNotIn('fetch(',page)
        self.assertNotIn('localStorage',page)
        self.assertNotIn('/tablet/api/state',page)
