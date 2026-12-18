"""Private, asynchronous Piper caller speech with a bounded persistent cache."""
import asyncio
import array
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys
import time
import threading
import wave
from pathlib import Path

import aiohttp
from .call_media import prepare_audio, person_key

_catalog=Path(__file__).with_name('voices.json')
if not _catalog.exists():_catalog=Path(__file__).parents[2]/'piper'/'voices.json'
VOICES=json.loads(_catalog.read_text(encoding='utf-8'))
DEFAULT_INSTALLED={'majel','hal9000','jarvis','glados','alexa','alfred'}

DEFAULTS = dict(enabled=True, volume=45, voice='majel',
    template='Incoming transmission from {caller}{route}.',
    partner_template='Priority transmission from {caller}.', pronunciations={})

def settings(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULTS):
        raise ValueError('Invalid announcement settings')
    if type(value['enabled']) is not bool or type(value['volume']) is not int or not 0 <= value['volume'] <= 75:
        raise ValueError('Use an announcement volume from 0 to 75')
    if not isinstance(value['voice'],str) or value['voice'] not in VOICES:
        raise ValueError('Choose an installed voice')
    for field in ('template', 'partner_template'):
        text=value[field]
        if not isinstance(text,str) or not 1<=len(text)<=160 or any(ord(c)<32 for c in text):
            raise ValueError('Use a short announcement sentence')
        if re.search(r'[{}]',text.replace('{caller}','').replace('{route}','')):
            raise ValueError('Only {caller} and {route} placeholders are supported')
    names=value['pronunciations']
    if not isinstance(names,dict) or len(names)>100:raise ValueError('Use up to 100 pronunciation overrides')
    for key,name in names.items():
        person_key(key)
        if not isinstance(name,str) or not 1<=len(name.strip())<=80 or any(ord(c)<32 for c in name):
            raise ValueError('Use a short spoken name')
    return value

def phrase(call, config):
    override=None
    for field in ('peer_extension','peer_number'):
        try:override=config['pronunciations'].get(person_key(call.get(field)))
        except ValueError:pass
        if override:break
    name=override or call.get('peer_name') or ''
    # Do not speak unrecognised numbers or misrepresent a guessed business name.
    if not isinstance(name,str) or not name.strip() or re.fullmatch(r'[+\d\s().-]+',name):
        name='an unknown caller'
    name=' '.join(name.split())[:80]
    if call.get('peer_name_likely') and not name.lower().startswith('likely'):
        name='likely '+name
    route=call.get('queue_name') or call.get('ring_group_name') or ''
    route=(' through '+str(route)[:50]) if route else ''
    pattern=config['partner_template'] if call.get('partner') else config['template']
    return pattern.replace('{caller}',name).replace('{route}',route)[:240]

def pcm_for_device(raw):
    """Resample Piper PCM to the existing 44.1 kHz WAV path and add a soft chime."""
    with wave.open(io.BytesIO(raw),'rb') as f:
        rate=f.getframerate();count=f.getnframes()
        if f.getnchannels()!=1 or f.getsampwidth()!=2 or not 8000<=rate<=48000 or not 0<count<=rate*18:
            raise ValueError('Unsupported speech audio')
        source=array.array('h',f.readframes(count))
    if len(source)!=count:raise ValueError('Incomplete speech audio')
    if sys.byteorder!='little':source.byteswap()
    out=array.array('h')
    for i in range(13230):
        t=i/44100
        envelope=min(1,t/.015)*max(0,1-t/.22) if t<.22 else 0
        out.append(int(4000*envelope*(math.sin(t*2*math.pi*880)+.3*math.sin(t*2*math.pi*1320))))
    for i in range(round(count*44100/rate)):
        at=i*rate/44100;low=min(count-1,int(at));high=min(count-1,low+1)
        out.append(int(source[low]+(source[high]-source[low])*(at-low)))
    if sys.byteorder!='little':out.byteswap()
    result=io.BytesIO()
    with wave.open(result,'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(44100);f.writeframes(out.tobytes())
    return prepare_audio(result.getvalue())[0]

class Announcements:
    def __init__(self,path,url,token_file,models_dir=None):
        self.url=url.rstrip('/');self.token=Path(token_file).read_text().strip()
        if not re.fullmatch(r'http://[a-zA-Z0-9_-]+:[0-9]+',self.url) or len(self.token)<32:
            raise ValueError('Use the private Piper service')
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.executescript('CREATE TABLE IF NOT EXISTS preparation(value TEXT); CREATE TABLE IF NOT EXISTS directory(number TEXT PRIMARY KEY,name TEXT); CREATE TABLE IF NOT EXISTS settings(value TEXT); CREATE TABLE IF NOT EXISTS clips(key TEXT PRIMARY KEY,id TEXT,audio BLOB,used REAL);')
        row=self.db.execute('SELECT value FROM settings').fetchone()
        previous=json.loads(row[0]) if row else dict(DEFAULTS,pronunciations={})
        previous.setdefault('voice','majel')
        self.config=settings(previous)
        self.pending={};self.failed={};self.session=None;self.lock=asyncio.Lock();self.status='ready';self.preview_id=''
        self.models_dir=Path(models_dir or os.environ['PIPER_MODELS_DIR']) if models_dir or os.environ.get('PIPER_MODELS_DIR') else None
        self.warm_task=None;self.warm_source=None;self.warm_config={};self.warm_partner=None;self.warm_state={'stage':'idle'};self.warm_ids=[]
        self.install_task=None;self.install_cancel=threading.Event();self.install_state={'stage':'idle'}
        self.db.commit();os.chmod(path,0o600)
    async def start(self):
        self.session=aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25))
    def _preparation_status(self):
        self.db.execute('DELETE FROM preparation');self.db.execute('INSERT INTO preparation VALUES(?)',(json.dumps(self.warm_state),));self.db.commit()
    def contact_names(self):
        return dict(self.db.execute('SELECT number,name FROM directory'))
    def start_prewarm(self):
        if self.warm_task and not self.warm_task.done():return {'status':'already_running'}
        self.warm_task=asyncio.create_task(self.prewarm(self.warm_config,self.warm_partner))
        return {'status':'queued'}
    async def prewarm(self,config,partner=None):
        self.warm_state={'stage':'reading_contacts','total':0,'ready':0,'failed':0}
        calls=[dict(peer_name='')]
        if partner and partner.get('name'):
            calls.append(dict(partner=True,peer_name=' '.join(filter(None,[partner.get('name'),partner.get('surname')]))))
        for number,name in config.get('contacts',{}).items():
            if isinstance(name,str):calls.append(dict(peer_number=number,peer_extension=number,peer_name=name))
        contact_error=False
        if self.warm_source:
            try:
                visible=await self.warm_source.list_contacts()
                from .model import normalize_number
                names={}
                for contact in visible:
                    for number in contact['numbers']:
                        normalized=normalize_number(number,config.get('country_code','44'))
                        if normalized:names[normalized]=contact['name']
                self.db.execute('DELETE FROM directory')
                self.db.executemany('INSERT INTO directory VALUES(?,?)',names.items());self.db.commit()
                for contact in visible:
                    for number in contact['numbers']:
                        calls.append(dict(peer_number=number,peer_extension=number,peer_name=contact['name']))
            except Exception:contact_error=True
        for member in config.get('team',[]):
            if isinstance(member,dict) and member.get('name'):calls.append(dict(peer_extension=member.get('extension'),peer_name=member['name']))
        voice=self.config['voice'];captured=dict(self.config,pronunciations=dict(self.config['pronunciations']))
        texts=list(dict.fromkeys(phrase(c,captured) for c in calls))
        # Plain DDI/internal plus configured queue/group names: these must match live phrases.
        routes=list(dict.fromkeys(str(v) for k in ('queues','ring_groups') for v in config.get(k,{}).values() if isinstance(v,str)))
        texts=list(dict.fromkeys(texts+[phrase(dict(c,queue_name=r),captured) for c in calls if not c.get('partner') for r in routes]))[:6000]
        self.warm_state.update(stage='generating',total=len(texts),voice=voice,contacts_unavailable=contact_error)
        self._preparation_status()
        self.warm_ids=[]
        for text in texts:
            identifier=await self.generate(text,voice)
            if identifier:
                self.warm_ids.append(identifier);self.warm_state['ready']+=1
            else:self.warm_state['failed']+=1
            if (self.warm_state['ready']+self.warm_state['failed'])%10==0:self._preparation_status()
            await asyncio.sleep(.05)
        self.warm_state['stage']='complete' if not contact_error and not self.warm_state['failed'] else 'partial'
        self._preparation_status()
    async def close(self):
        if self.warm_task and self.warm_task is not asyncio.current_task():
            self.warm_task.cancel();await asyncio.gather(self.warm_task,return_exceptions=True)
        self.install_cancel.set()
        if self.install_task:await asyncio.gather(self.install_task,return_exceptions=True)
        tasks=list(self.pending.values())
        for task in tasks:task.cancel()
        if tasks:await asyncio.gather(*tasks,return_exceptions=True)
        if self.session:await self.session.close()
        self.db.close()
    def snapshot(self):
        catalog=[dict(id=k,name=v['name'],installed=self.installed(k)) for k,v in VOICES.items()]
        return dict(self.config,voices=[v for v in catalog if v['installed']],voice_catalog=catalog,
            installation_available=bool(self.models_dir and self.models_dir.is_dir()),voice_install=dict(self.install_state),
            pre_generation=dict(self.warm_state),status=self.status,cached=self.db.execute('SELECT COUNT(*) FROM clips').fetchone()[0])
    def installed(self,voice):
        if voice not in VOICES:return False
        if self.models_dir is None:return voice in DEFAULT_INSTALLED
        return all((self.models_dir/(voice+suffix)).is_file() and (self.models_dir/(voice+suffix)).stat().st_size>0 for suffix in ('.onnx','.onnx.json'))
    def start_install(self,value):
        if not isinstance(value,dict) or set(value)!={'voice'} or not isinstance(value['voice'],str) or value['voice'] not in VOICES:
            raise ValueError('Choose a voice from the catalog')
        if not self.models_dir or not self.models_dir.is_dir():raise ValueError('Voice installation storage is not configured')
        voice=value['voice']
        if self.installed(voice):return dict(status='already_installed')
        if self.install_task and not self.install_task.done():raise ValueError('Another voice is installing; please wait')
        self.install_cancel.clear();self.install_state=dict(voice=voice,stage='queued',bytes=0,total=0)
        self.install_task=asyncio.create_task(self._install(voice))
        return dict(status='queued',voice=voice)
    async def _install(self,voice):
        from .voice_install import install_voice
        try:
            await asyncio.to_thread(install_voice,self.models_dir,voice,VOICES[voice],self.install_state,self.install_cancel)
            self.install_state.update(stage='installed')
        except Exception:
            self.install_state.update(stage='failed',message='Voice installation failed. Check available storage and the server connection, then retry.')
    def save(self,value):
        value=settings(value)
        if not self.installed(value['voice']):raise ValueError('Install this voice before using it for calls')
        self.db.execute('DELETE FROM settings');self.db.execute('INSERT INTO settings VALUES(?)',(json.dumps(value),));self.db.commit()
        self.config=value
        if self.warm_task and not self.warm_task.done():self.warm_task.cancel()
        self.warm_task=None
        self.start_prewarm()
        return dict(status='saved')
    def asset(self,identifier):
        if not isinstance(identifier,str) or not re.fullmatch('[0-9a-f]{64}',identifier):return None
        row=self.db.execute('SELECT audio FROM clips WHERE id=?',(identifier,)).fetchone()
        return bytes(row[0]) if row else None
    @staticmethod
    def key(text,voice='majel'):return hashlib.sha256((voice+'-v1\0'+text).encode()).hexdigest()
    def cached(self,text,voice=None):
        voice=voice or self.config['voice']
        row=self.db.execute('SELECT id FROM clips WHERE key=?',(self.key(text,voice),)).fetchone()
        return row[0] if row else None
    def enqueue(self,text,voice=None):
        voice=voice or self.config['voice'];key=self.key(text,voice)
        if key not in self.pending and len(self.pending)<8 and time.time()-self.failed.get(key,0)>60:
            self.pending[key]=asyncio.create_task(self.generate(text,voice))
    async def generate(self,text,voice=None):
        voice=voice or self.config['voice'];key=self.key(text,voice)
        if voice not in VOICES:raise ValueError('Choose an installed voice')
        try:
            if not self.installed(voice):raise ValueError('Install this voice before generating it')
            async with self.lock:
                if found:=self.cached(text,voice):return found
                async with self.session.post(self.url+'/speak',json={'text':text,'voice':voice},headers={'Authorization':'Bearer '+self.token}) as response:
                    if response.status!=200:raise ValueError('Speech unavailable')
                    chunks=[];size=0
                    async for chunk in response.content.iter_chunked(32768):
                        size+=len(chunk)
                        if size>1_800_044:raise ValueError('Speech too large')
                        chunks.append(chunk)
                    raw=b''.join(chunks)
                audio=await asyncio.to_thread(pcm_for_device,raw)
                identifier=hashlib.sha256(audio).hexdigest()
                self.db.execute('INSERT OR REPLACE INTO clips VALUES(?,?,?,?)',(key,identifier,audio,time.time()))
                self.db.execute('DELETE FROM clips WHERE key NOT IN (SELECT key FROM clips ORDER BY used DESC LIMIT 8192)')
                self.db.commit();self.status='ready';return identifier
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,wave.Error,EOFError,OSError,sqlite3.Error):
            if len(self.failed)>128:self.failed.clear()
            self.failed[key]=time.time();self.status='speech_unavailable';return None
        finally:self.pending.pop(key,None)
    async def preview(self,value):
        if not isinstance(value,dict) or set(value) not in ({'caller','route'},{'caller','route','voice'}) or not all(isinstance(v,str) and len(v)<=80 for v in value.values()):
            raise ValueError('Enter a short preview name and route')
        voice=value.get('voice',self.config['voice'])
        if voice not in VOICES:raise ValueError('Choose an installed voice')
        if not self.installed(voice):raise ValueError('Install this voice before previewing it')
        text=phrase({'peer_name':value['caller'],'queue_name':value['route']},self.config)
        found=self.cached(text,voice)
        if not found:
            self.enqueue(text,voice);task=self.pending.get(self.key(text,voice))
            found=await asyncio.shield(task) if task else None
        if not found:raise ValueError('Piper is unavailable; normal ringtones remain enabled')
        self.preview_id=found;return dict(status='ready',id=found,voice=voice)
    def decorate(self,body):
        if not self.config['enabled'] or not body.get('connected'):return
        warm=[]
        for call in body.get('own',{}).get('calls',[]):
            if call.get('state')!='ringing' or call.get('direction')!='inbound' or call.get('ringtone_id')=='silent':continue
            text=phrase(call,self.config);identifier=self.cached(text)
            if identifier:
                call['announcement_id']=identifier;call['announcement_volume']=self.config['volume'];warm.append(identifier)
            else:self.enqueue(text)
        # A small rolling selection keeps flash usage bounded. The broker holds the durable cache.
        recent=self.warm_ids[:2] or [r[0] for r in self.db.execute('SELECT id FROM clips ORDER BY used DESC LIMIT 2')]
        body['announcement_preview']=self.preview_id
        body['announcement_assets']=list(dict.fromkeys(warm+([self.preview_id] if self.preview_id else [])+recent))[:4]
