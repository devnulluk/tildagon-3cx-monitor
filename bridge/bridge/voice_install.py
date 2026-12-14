"""Install only named catalog assets; no arbitrary URLs or archive extraction paths."""
import json
import os
import re
import shutil
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

MAX_ZIP=100_000_000
MAX_MODEL=140_000_000

def install_voice(root, identifier, entry, progress, cancelled):
    root=Path(root).resolve()
    if not re.fullmatch('[a-z0-9_]{1,40}',identifier):raise ValueError('Invalid voice identifier')
    if not root.is_dir():raise ValueError('Voice storage is unavailable')
    if shutil.disk_usage(root).free<400_000_000:raise ValueError('Not enough free space for a voice')
    archive=entry['archive']
    if not re.fullmatch(r'[A-Za-z0-9-]+\.zip',archive):
        raise ValueError('Invalid catalog archive')
    url='https://github.com/Code-Genious/Piper-voices/releases/download/v1.0.0/'+archive
    deadline=time.monotonic()+180
    with tempfile.TemporaryDirectory(prefix='.voice-install-',dir=root) as directory:
        stage=Path(directory);download=stage/'download.zip';used=0
        with urllib.request.urlopen(url,timeout=20) as response,download.open('wb') as target:
            if not response.url.startswith('https://'):raise ValueError('Secure voice download required')
            total=int(response.headers.get('Content-Length','0'))
            if total>MAX_ZIP:raise ValueError('Voice download is too large')
            while True:
                if cancelled.is_set() or time.monotonic()>deadline:raise ValueError('Voice installation stopped')
                chunk=response.read(262144)
                if not chunk:break
                used+=len(chunk)
                if used>MAX_ZIP:raise ValueError('Voice download is too large')
                target.write(chunk);progress.update(stage='downloading',bytes=used,total=total)
        progress.update(stage='validating')
        with zipfile.ZipFile(download) as bundle:
            entries=bundle.infolist()
            if len(entries)>32 or sum(i.file_size for i in entries)>MAX_MODEL+1_000_000:raise ValueError('Voice archive is too large')
            if any(i.filename.startswith(('/','\\')) or '..' in i.filename.replace('\\','/').split('/') or i.flag_bits&1 or (i.external_attr>>16)&0o170000==0o120000 for i in entries):
                raise ValueError('Unsafe voice archive')
            for suffix,limit in (('.onnx',MAX_MODEL),('.onnx.json',1_000_000)):
                matches=[i for i in entries if i.filename.endswith(suffix) and not i.is_dir()]
                if len(matches)!=1 or not 0<matches[0].file_size<=limit:raise ValueError('Voice needs one model and one configuration')
                destination=stage/(identifier+suffix)
                with bundle.open(matches[0]) as source,destination.open('wb') as target:
                    written=0
                    while chunk:=source.read(262144):
                        if cancelled.is_set():raise ValueError('Voice installation stopped')
                        written+=len(chunk)
                        if written>limit:raise ValueError('Voice archive is too large')
                        target.write(chunk)
                os.chmod(destination,0o600)
        config=json.loads((stage/(identifier+'.onnx.json')).read_text())
        if not isinstance(config,dict) or not isinstance(config.get('audio'),dict) or not 8000<=config['audio'].get('sample_rate',0)<=48000:
            raise ValueError('Unsupported Piper voice configuration')
        if cancelled.is_set():raise ValueError('Voice installation stopped')
        progress.update(stage='installing')
        # The model is the final availability marker. Never replace an installed pair.
        if (root/(identifier+'.onnx')).exists() and (root/(identifier+'.onnx.json')).exists():return
        os.replace(stage/(identifier+'.onnx.json'),root/(identifier+'.onnx.json'))
        os.replace(stage/(identifier+'.onnx'),root/(identifier+'.onnx'))
