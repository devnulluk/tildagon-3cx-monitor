"""User-curated logos and bounded public-website icon discovery."""
import asyncio,base64,hashlib,io,ipaddress,json,socket,time,re
from html.parser import HTMLParser
from urllib.parse import urlsplit,urljoin
import aiohttp
from aiohttp.abc import AbstractResolver
from PIL import Image,ImageOps
MAX_UPLOAD=2*1024*1024
Image.MAX_IMAGE_PIXELS=12_000_000

def prepare_image(raw,mode='fit'):
    if mode not in ('fit','full') or not raw or len(raw)>MAX_UPLOAD:raise ValueError('Invalid image')
    try:
        if raw.lstrip().startswith((b'<svg',b'<?xml')):
            from defusedxml import ElementTree as ET
            import resvg_py
            try:
                root=ET.fromstring(raw)
                if root.tag!='{http://www.w3.org/2000/svg}svg' or sum(1 for _ in root.iter())>5000:raise ValueError('Invalid SVG')
                for node in root.iter():
                    if node.tag.split('}')[-1] in ('image','script','foreignObject','animate','set'):raise ValueError('Unsupported SVG resource')
                    for key,value in node.attrib.items():
                        if key.split('}')[-1]=='href' and not value.startswith('#'):raise ValueError('External SVG resource')
                    values=' '.join(node.attrib.values())+' '+(node.text or '')
                    if '\\' in values or '@' in values or any(not u.strip(' \"\'').startswith('#') for u in re.findall(r'url\((.*?)\)',values,re.I)):raise ValueError('External SVG styling')
                raw=resvg_py.svg_to_bytes(svg_string=ET.tostring(root,encoding='unicode'),width=360,height=360,skip_system_fonts=True)
            except Exception as error:raise ValueError('Invalid or externally linked SVG') from error
        with Image.open(io.BytesIO(raw)) as opened:
            if opened.format not in ('PNG','JPEG','WEBP','ICO','GIF'):raise ValueError('Unsupported image')
            if opened.width*opened.height>12_000_000:raise ValueError('Image too large')
            opened.seek(0);image=ImageOps.exif_transpose(opened).convert('RGBA')
            if image.getextrema()[3][0]<255 and image.getbbox():image=image.crop(image.getbbox())
            if image.width*image.height>12_000_000:raise ValueError('Image too large')
            if mode=='full':image=ImageOps.fit(image,(360,360),method=Image.Resampling.LANCZOS)
            else:
                image.thumbnail((320,280),Image.Resampling.LANCZOS)
                opaque=[(r*299+g*587+b*114)//1000 for r,g,b,a in image.getdata() if a>128]
                colour=(240,244,249,255) if opaque and sum(opaque)/len(opaque)<128 else (5,12,24,255)
                canvas=Image.new('RGBA',(360,360),colour);canvas.alpha_composite(image,((360-image.width)//2,(360-image.height)//2));image=canvas
            background=Image.new('RGBA',(360,360),(5,12,24,255));background.alpha_composite(image);rgb=background.convert('RGB')
            rgb.info.clear();preview=io.BytesIO();rgb.save(preview,'PNG')
            pixels=bytearray(360*360*2)
            for i,(r,g,b) in enumerate(rgb.getdata()):
                value=((r>>3)<<11)|((g>>2)<<5)|(b>>3);pixels[2*i]=value&255;pixels[2*i+1]=value>>8
            return bytes(pixels),preview.getvalue()
    except (OSError,Image.DecompressionBombError,Image.DecompressionBombWarning) as error:raise ValueError('Invalid image') from error

class PublicResolver(AbstractResolver):
    async def resolve(self,host,port=0,family=socket.AF_INET):
        rows=await asyncio.get_running_loop().getaddrinfo(host,port,type=socket.SOCK_STREAM,family=family)
        if not rows or any(not ipaddress.ip_address(row[4][0]).is_global for row in rows):raise ValueError('Non-public website')
        return [dict(hostname=host,host=row[4][0],port=port,family=row[0],proto=0,flags=socket.AI_NUMERICHOST) for row in rows]
    async def close(self):pass

class Icons(HTMLParser):
    def __init__(self,brand=''):super().__init__();self.icons=[];self.brand=brand
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);rel=a.get('rel','').lower()
        if tag=='img' and 'logo' in ' '.join(a.get(k,'') for k in ('alt','class','id','src')).lower() and (not self.brand or self.brand in ' '.join(a.get(k,'') for k in ('alt','class','id')).lower() or self.brand in urlsplit(a.get('src','')).path.split('/')[-1].lower()):
            source=a.get('src') or a.get('data-src')
            if source and not source.startswith('data:'):self.icons.append((-1,source))
        if tag=='link' and ('apple-touch-icon' in rel or 'icon' in rel.split()) and a.get('href'):
            self.icons.append((0 if 'apple-touch-icon' in rel else 1,a['href']))

async def fetch_public(session,url,limit):
    for unused in range(4):
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in (None,443):raise ValueError('Invalid website')
        async with session.get(url,allow_redirects=False) as r:
            if r.status in (301,302,303,307,308):url=urljoin(url,r.headers.get('Location',''));continue
            if r.status!=200:raise ValueError('Website unavailable')
            result=bytearray()
            async for chunk in r.content.iter_chunked(16384):
                result.extend(chunk)
                if len(result)>limit:raise ValueError('Response too large')
            return bytes(result),url
    raise ValueError('Too many redirects')

class Logos:
    def __init__(self,book):
        self.book=book;self.db=book.db;self.pending=set();self.tasks=set()
        self.db.executescript('''CREATE TABLE IF NOT EXISTS logos(number TEXT PRIMARY KEY,id TEXT NOT NULL,mode TEXT NOT NULL,source TEXT NOT NULL,original BLOB NOT NULL,pixels BLOB NOT NULL,preview BLOB NOT NULL);CREATE TABLE IF NOT EXISTS logo_attempts(number TEXT PRIMARY KEY,after REAL NOT NULL);''');self.db.commit()
    def metadata(self,number):
        from .caller_lookup import number_key
        r=self.db.execute('SELECT id,mode,source FROM logos WHERE number=?',(number_key(number),)).fetchone();return dict(r) if r else None
    def asset(self,identifier,preview=False):
        if not isinstance(identifier,str) or len(identifier)!=64 or any(c not in '0123456789abcdef' for c in identifier):return None
        r=self.db.execute('SELECT '+('preview' if preview else 'pixels')+' FROM logos WHERE id=? LIMIT 1',(identifier,)).fetchone();return bytes(r[0]) if r else None
    async def upload(self,number,raw,mode='fit',source='uploaded'):
        from .caller_lookup import number_key
        number=number_key(number)
        if not number or not self.book.get(number):raise ValueError('Save the phonebook entry first')
        pixels,preview=await asyncio.to_thread(prepare_image,raw,mode);identifier=hashlib.sha256(pixels).hexdigest()
        self.db.execute('INSERT OR REPLACE INTO logos VALUES(?,?,?,?,?,?,?)',(number,identifier,mode,source,raw,pixels,preview));self.db.commit();return identifier
    async def change_mode(self,number,mode):
        from .caller_lookup import number_key
        r=self.db.execute('SELECT original,source FROM logos WHERE number=?',(number_key(number),)).fetchone()
        if not r:raise ValueError('No logo saved')
        return await self.upload(number,bytes(r['original']),mode,r['source'])
    def remove(self,number):
        from .caller_lookup import number_key
        number=number_key(number);self.db.execute('DELETE FROM logos WHERE number=?',(number,));self.db.execute('INSERT OR REPLACE INTO logo_attempts VALUES(?,?)',(number,time.time()+3650*86400));self.db.commit()
    def website(self,number,url):
        from .caller_lookup import number_key,public_url
        number=number_key(number);url=public_url(url)
        if not number or not self.book.get(number) or not url:raise ValueError('Enter a public HTTPS company website')
        self.db.execute('UPDATE callers SET website=? WHERE number=?',(url,number));self.db.execute('DELETE FROM logo_attempts WHERE number=?',(number,));self.db.commit()
    def observe(self,number,force=False):
        from .caller_lookup import number_key
        number=number_key(number);r=self.book.get(number)
        if not r or not r.get('website') or number in self.pending or len(self.pending)>=2 or (self.metadata(number) and not force):return
        attempt=self.db.execute('SELECT after FROM logo_attempts WHERE number=?',(number,)).fetchone()
        if not force and attempt and attempt[0]>time.time():return
        self.pending.add(number);task=asyncio.create_task(self.discover(number,r['website'],(self.metadata(number) or {}).get('id') if force else None));self.tasks.add(task);task.add_done_callback(self.tasks.discard)
    async def discover(self,number,url,expected=None):
        self.db.execute('INSERT OR REPLACE INTO logo_attempts VALUES(?,?)',(number,time.time()+7*86400));self.db.commit()
        try:
            async with asyncio.timeout(12):
                async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(resolver=PublicResolver()),timeout=aiohttp.ClientTimeout(total=4),trust_env=False,headers={'User-Agent':'Spaceport company-logo discovery/1.0'}) as session:
                    html,final=await fetch_public(session,url,1024*1024);brand=(self.book.get(number) or {}).get('name','').split(' ')[0].lower();parser=Icons(brand);parser.feed(html.decode('utf-8',errors='replace'))
                    candidates=list(dict.fromkeys(urljoin(final,href) for rank,href in sorted(parser.icons,key=lambda item:item[0])))[:6]+[urljoin(final,'/favicon.ico')]
                    for candidate in candidates:
                        try:
                            raw,_=await fetch_public(session,candidate,MAX_UPLOAD)
                            # Never replace a manual upload which arrived during discovery.
                            if self.metadata(number) and self.metadata(number)['id']!=expected:return
                            await self.upload(number,raw,'fit','website');return
                        except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):continue
        except (ValueError,aiohttp.ClientError,asyncio.TimeoutError):pass
        finally:self.pending.discard(number)
    async def close(self):
        for t in list(self.tasks):t.cancel()
        await asyncio.gather(*list(self.tasks),return_exceptions=True)
