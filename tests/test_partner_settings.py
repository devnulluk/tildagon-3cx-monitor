import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from bridge.partner import PartnerSettings, validate
from bridge.actions import ActionController, ActionError
from bridge.server import create_app, DEMO_CONFIG
from test_love import love


def config():
    value=copy.deepcopy(DEMO_CONFIG)
    value.update(contacts={'07700900123':'Partner'},priority_callers=['07700900123'],
        speed_dials=[{'id':'kz','label':'Partner','number':'07700900123'}])
    return value


class Source:
    connected=True;age_seconds=0;status='live';snapshot=[]


class PartnerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'partner.json'
        self.partner=PartnerSettings(self.path,config(),{'surname':'Example'})

    def tearDown(self):self.temp.cleanup()

    def test_persists_with_revision_and_rejects_lost_updates(self):
        value=self.partner.snapshot();value.update(dial_number='07700 900456',incoming_numbers=['07700 900456','+44 7700 900456'],animation='hearts',volume=12)
        saved=self.partner.save(value)
        self.assertEqual(saved['incoming_numbers'],['+447700900456'])
        self.assertEqual(saved['dial_number'],'07700900456')
        self.assertEqual(saved['revision'],1)
        self.assertEqual(PartnerSettings(self.path,config()).snapshot(),saved)
        with self.assertRaisesRegex(ValueError,'another tab'):self.partner.save(value)

    def test_invalid_settings_never_touch_disk(self):
        for field,bad in [('dial_number','*21#123'),('incoming_numbers',['+44770090012*']),('incoming_numbers',['223']),
            ('name',''),('name','bad\nname'),('led_brightness',101),('volume',76),('volume',True),('led_colour','#zzzzzz'),('animation','shell'),('priority','true')]:
            value=self.partner.snapshot();value[field]=bad
            with self.subTest(field=field),self.assertRaises(ValueError):self.partner.save(value)
        self.assertFalse(self.path.exists());self.assertEqual(self.partner.revision,0)

    def test_disk_failure_keeps_previous_settings(self):
        value=self.partner.snapshot();value['name']='Updated'
        with patch('bridge.partner.os.replace',side_effect=OSError('disk unavailable')),self.assertRaises(OSError):self.partner.save(value)
        self.assertEqual(self.partner.value['name'],'Partner');self.assertFalse(self.path.exists())
        self.assertEqual(list(self.path.parent.iterdir()),[])

    def test_number_changes_retire_old_managed_match_and_priority(self):
        value=self.partner.snapshot();value.update(incoming_numbers=['07700900456'],priority=False)
        self.partner.save(value)
        effective=self.partner.model_config(config())
        self.assertNotIn('07700900123',effective['priority_callers'])
        self.assertNotIn('07700900123',effective['contacts'])
        self.assertIn('+447700900456',effective['contacts'])
        state={'own':{'calls':[{'peer_number':'07700900456'},{'peer_number':'07700900123'},
            {'peer_number':'07700900456','peer_extension':'123'}]}}
        self.partner.decorate(state)
        self.assertEqual([c['partner'] for c in state['own']['calls']],[True,False,False])
        self.assertEqual(state['own']['calls'][0]['peer_name'],'Partner Example')

    def test_badge_applies_whole_revision_and_matches_new_number(self):
        value=self.partner.snapshot();value.update(incoming_numbers=['07700900456'],animation='hearts',matrix='name',led_mode='pulse',led_brightness=40)
        self.partner.save(value)
        badge={'partner_numbers':['+447700900123']}
        self.assertTrue(love.observe_profile(badge,{'partner_profile':self.partner.snapshot()}))
        self.assertEqual(badge['_partner_revision'],1)
        self.assertTrue(love.partner_call({'state':'ringing','peer_number':'07700900456'},badge))
        self.assertFalse(love.partner_call({'state':'ringing','peer_number':'07700900123'},badge))
        old=copy.deepcopy(badge);bad=self.partner.snapshot();bad.update(revision=2,led_colour='#broken')
        self.assertFalse(love.observe_profile(badge,{'partner_profile':bad}));self.assertEqual(badge,old)
        payload={'own':{'calls':[{'state':'ringing','direction':'inbound','peer_number':'07700900456'}]}}
        rgb=love.partner_led(payload,True,badge,0)
        self.assertTrue(all(0<=v<=102 for v in rgb));self.assertIsNone(love.partner_led(payload,False,badge,0))
        payload['own']['calls'].insert(0,{'state':'ringing','direction':'inbound','peer_number':'07700900789','priority':True})
        self.assertIsNone(love.partner_led(payload,True,badge,0))

    def test_delivery_requires_current_online_device_report(self):
        report={'devices':{'spaceagon':{'online':True,'settings':{'partner_revision':0}},'waveshare':{'online':True,'settings':{}}}}
        self.assertEqual(self.partner.admin_snapshot(report)['delivery'],{'spaceagon':'applied','waveshare':'update_required'})
        self.partner.save(self.partner.snapshot())
        self.assertEqual(self.partner.admin_snapshot(report)['delivery']['spaceagon'],'pending')
        report['devices']['spaceagon']['online']=False
        self.assertEqual(self.partner.admin_snapshot(report)['delivery']['spaceagon'],'offline')


class PartnerApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'ADMIN_TOKEN':'a'*40,'PARTNER_SETTINGS_FILE':str(Path(self.temp.name)/'partner.json')},clear=True);self.env.start()
        self.actions=ActionController(Source(),config(),demo=True)
        self.client=TestClient(TestServer(create_app(config(),Source(),token='r'*40,actions=self.actions)))
        await self.client.start_server()
        self.headers={'Authorization':'Bearer '+'a'*40,'X-Spaceport-Admin':'1'}

    async def asyncTearDown(self):
        await self.client.close();self.env.stop();self.temp.cleanup()

    async def test_admin_save_updates_speed_dial_and_device_profile_without_calling(self):
        response=await self.client.get('/admin/api/state',headers=self.headers);data=await response.json()
        value=data['partner_settings']['settings'];value.update(name='New Partner',dial_number='07700900456',incoming_numbers=['07700900456'],ringtone='silent')
        old_session=self.actions.session_id
        request={'device':'broker','action':'partner_settings','value':value}
        for headers in ({},{'Authorization':'Bearer '+'r'*40}, {'Authorization':'Bearer '+'a'*40}):
            self.assertIn((await self.client.post('/admin/api/device',headers=headers,json=request)).status,(401,403))
        response=await self.client.post('/admin/api/device',headers=self.headers,json=request)
        self.assertEqual(response.status,200);self.assertEqual((await response.json())['revision'],1)
        self.assertNotEqual(self.actions.session_id,old_session)
        self.assertEqual(self.actions._speed_dials['kz']['number'],'07700900456')
        self.assertIsNone(self.actions._active)
        response=await self.client.get('/v1/state',headers={'Authorization':'Bearer '+'r'*40});data=await response.json()
        self.assertEqual(data['partner_profile']['ringtone'],'silent')
        self.assertEqual(data['partner_profile']['revision'],1)
        self.assertEqual((await self.client.post('/admin/api/device',headers=self.headers,json=request)).status,400)
        with self.assertRaises(ActionError) as caught:
            await self.actions.make_call('kz','1'*32,old_session)
        self.assertEqual(caught.exception.code,'stale_session')

    async def test_device_acknowledges_profile_revision(self):
        for device in ('spaceagon','waveshare'):
            response=await self.client.post('/v1/state',headers={'Authorization':'Bearer '+'r'*40},json={
                'device':device,'boot':'test','seq':1,'settings':{'partner_revision':0,'frame_counter':1}})
            self.assertEqual(response.status,200)
        response=await self.client.get('/admin/api/state',headers=self.headers)
        self.assertEqual((await response.json())['partner_settings']['delivery'],{'spaceagon':'applied','waveshare':'applied'})
