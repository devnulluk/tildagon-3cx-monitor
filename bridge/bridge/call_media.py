"""Private, bounded caller pictures and PCM ringtones; no external fetching."""
import asyncio,array,base64,hashlib,io,os,re,sqlite3,sys,wave
from .model import normalize_number
from .logos import prepare_image

def person_key(value):
    if not isinstance(value,str):raise ValueError('Enter an extension or phone number')
    value=value.strip()
    if re.fullmatch(r'[0-9]{1,6}',value):return value
    value=normalize_number(value)
    if not re.fullmatch(r'\+[1-9][0-9]{6,14}',value):raise ValueError('Enter an extension or phone number')
    return value

def prepare_audio(raw):
    if not isinstance(raw,bytes) or len(raw)>1_800_044:raise ValueError('Use up to 20 seconds of audio')
    try:
        with wave.open(io.BytesIO(raw),'rb') as f:
            if (f.getnchannels(),f.getsampwidth(),f.getframerate(),f.getcomptype())!=(1,2,44100,'NONE'):raise ValueError('Use mono 44.1 kHz PCM audio')
            count=f.getnframes()
            if not 4410<=count<=882000:raise ValueError('Use 0.1 to 20 seconds of audio')
            samples=array.array('h',f.readframes(count))
            if len(samples)!=count:raise ValueError('Incomplete audio')
        if sys.byteorder!='little':samples.byteswap()
        mean=sum(samples)/len(samples);peak=max(abs(v-mean) for v in samples)
        gain=min(2.0,26200/max(1,peak))
        for i,v in enumerate(samples):
            fade=min(1,i/882,(len(samples)-1-i)/2205)
            samples[i]=max(-26200,min(26200,int((v-mean)*gain*fade)))
        if sys.byteorder!='little':samples.byteswap()
        out=io.BytesIO()
        with wave.open(out,'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(44100);f.writeframes(samples.tobytes())
        return out.getvalue(),count/44100
    except (wave.Error,EOFError,OSError) as e:raise ValueError('Invalid WAV audio') from e

class CallMedia:
    def __init__(self,path):
        os.makedirs(os.path.dirname(os.path.abspath(path)),exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.executescript("CREATE TABLE IF NOT EXISTS sounds(id TEXT PRIMARY KEY,name TEXT NOT NULL,audio BLOB NOT NULL,seconds REAL NOT NULL); CREATE TABLE IF NOT EXISTS media_rules(scope TEXT NOT NULL,target TEXT NOT NULL,name TEXT NOT NULL,ringtone TEXT NOT NULL,PRIMARY KEY(scope,target)); CREATE TABLE IF NOT EXISTS portraits(target TEXT PRIMARY KEY,id TEXT NOT NULL,mode TEXT NOT NULL,pixels BLOB NOT NULL,preview BLOB NOT NULL);")
        self.db.commit();os.chmod(path,0o600)
    def close(self):self.db.close()
    def snapshot(self):
        return dict(sounds=[dict(r) for r in self.db.execute('SELECT id,name,seconds,length(audio) AS bytes FROM sounds ORDER BY name')],rules=[dict(r) for r in self.db.execute('SELECT * FROM media_rules ORDER BY scope,target')],portraits=[dict(r) for r in self.db.execute('SELECT target,id,mode FROM portraits ORDER BY target')])
    def asset(self,identifier,kind='audio'):
        if not isinstance(identifier,str) or not re.fullmatch('[0-9a-f]{64}',identifier):return None
        table,column=('sounds','audio') if kind=='audio' else ('portraits','preview' if kind=='preview' else 'pixels')
        row=self.db.execute('SELECT '+column+' FROM '+table+' WHERE id=?',(identifier,)).fetchone()
        return bytes(row[0]) if row else None
    async def change(self,action,value):
        if not isinstance(value,dict):raise ValueError('Invalid media setting')
        if action=='ringtone_upload' and set(value)=={'name','audio'}:
            name=value['name']
            if not isinstance(name,str) or not 1<=len(name.strip())<=60:raise ValueError('Give the ringtone a name')
            try:raw=base64.b64decode(value['audio'],validate=True)
            except Exception:raise ValueError('Invalid audio data')
            audio,seconds=await asyncio.to_thread(prepare_audio,raw);identifier=hashlib.sha256(audio).hexdigest()
            if not self.db.execute('SELECT 1 FROM sounds WHERE id=?',(identifier,)).fetchone() and self.db.execute('SELECT COUNT(*) FROM sounds').fetchone()[0]>=10:raise ValueError('The library holds up to 10 ringtones')
            self.db.execute('INSERT OR REPLACE INTO sounds VALUES(?,?,?,?)',(identifier,name.strip(),audio,seconds));self.db.commit()
            return dict(status='saved',id=identifier)
        if action=='ringtone_rule' and set(value)=={'scope','target','name','ringtone'}:
            scope,target,name,ringtone=(value[k] for k in ('scope','target','name','ringtone'))
            if scope not in ('default','type','group','priority','person') or not all(isinstance(v,str) for v in (target,name,ringtone)) or len(name)>60:raise ValueError('Invalid assignment')
            if scope in ('priority','default'):target='*'
            elif scope=='person':target=person_key(target)
            elif scope=='type' and target not in ('internal','queue','ring_group','ddi','external'):raise ValueError('Invalid call type')
            elif not 1<=len(target.strip())<=80:raise ValueError('Enter the queue or group number or name')
            if ringtone not in ('default','silent') and not self.db.execute('SELECT 1 FROM sounds WHERE id=?',(ringtone,)).fetchone():raise ValueError('Choose a saved ringtone')
            if ringtone=='default':self.db.execute('DELETE FROM media_rules WHERE scope=? AND target=?',(scope,target.strip()))
            else:self.db.execute('INSERT OR REPLACE INTO media_rules VALUES(?,?,?,?)',(scope,target.strip(),name,ringtone))
            self.db.commit();return dict(status='saved')
        if action=='caller_photo' and set(value)=={'target','image','mode'}:
            target=person_key(value['target'])
            if not self.db.execute('SELECT 1 FROM portraits WHERE target=?',(target,)).fetchone() and self.db.execute('SELECT COUNT(*) FROM portraits').fetchone()[0]>=100:raise ValueError('The library holds up to 100 caller photos')
            try:raw=base64.b64decode(value['image'],validate=True)
            except Exception:raise ValueError('Invalid image data')
            pixels,preview=await asyncio.to_thread(prepare_image,raw,value['mode']);identifier=hashlib.sha256(pixels).hexdigest()
            self.db.execute('INSERT OR REPLACE INTO portraits VALUES(?,?,?,?,?)',(target,identifier,value['mode'],pixels,preview));self.db.commit();return dict(status='saved')
        raise ValueError('Unsupported media setting')
    def decorate(self,body):
        rules={(r['scope'],r['target'].casefold()):r['ringtone'] for r in self.db.execute('SELECT * FROM media_rules')}
        assigned=[]
        for (scope,target),identifier in rules.items():
            if re.fullmatch('[0-9a-f]{64}',identifier) and identifier not in assigned:assigned.append(identifier)
        body['ringtone_assets']=assigned
        for call in body.get('own',{}).get('calls',[]):
            keys=[]
            for value in (call.get('peer_extension'),call.get('peer_number')):
                try:key=person_key(value)
                except ValueError:continue
                if key not in keys:keys.append(key)
            portrait=None
            for key in keys:
                portrait=self.db.execute('SELECT id,mode FROM portraits WHERE target=?',(key,)).fetchone()
                if portrait:break
            if portrait:call['logo_id']=portrait['id'];call['logo_mode']=portrait['mode']
            candidates=[('person',k.casefold()) for k in keys]
            if call.get('priority'):candidates.append(('priority','*'))
            candidates += [('group',str(call.get(k) or '').casefold()) for k in ('queue_number','queue_name','ring_group_number','ring_group_name')]
            candidates += [('type',str(call.get('kind') or '')),('default','*')]
            for rule in candidates:
                if rule in rules:
                    if rules[rule]!='default':call['ringtone_id']=rules[rule]
                    break
