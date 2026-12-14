"""Internal-only bounded Piper worker. Never logs spoken text or credentials."""
import hmac
import gc
import io
import json
import os
import threading
import wave
import onnxruntime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from piper_tts import PiperVoice

onnxruntime.disable_telemetry_events()
voice=PiperVoice.load(os.environ.get('PIPER_MODEL','/models/majel.onnx'))
voice_id='majel'
voices=json.loads(Path('/voices.json').read_text(encoding='utf-8'))
token=Path('/models/service.token').read_text().strip()
lock=threading.Lock()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path!='/health':self.send_error(404);return
        self.send_response(200);self.send_header('Content-Length','5');self.end_headers();self.wfile.write(b'ready')
    def do_POST(self):
        global voice,voice_id
        if self.path!='/speak' or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+token):
            self.send_error(403);return
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=2048:raise ValueError()
            data=json.loads(self.rfile.read(size));text=data['text'];selected=data.get('voice','majel')
            if set(data) not in ({'text'},{'text','voice'}) or not isinstance(selected,str) or selected not in voices or not isinstance(text,str) or not 1<=len(text)<=240 or any(ord(c)<32 for c in text):raise ValueError()
        except (ValueError,KeyError,TypeError):self.send_error(400);return
        if not lock.acquire(blocking=False):self.send_error(503);return
        try:
            if selected!=voice_id or voice is None:
                voice=None;gc.collect()
                voice=PiperVoice.load('/models/'+selected+'.onnx');voice_id=selected
            out=io.BytesIO()
            with wave.open(out,'wb') as wav:voice.synthesize_wav(text,wav)
            raw=out.getvalue()
            if len(raw)>1_800_044:raise ValueError()
            self.send_response(200);self.send_header('Content-Type','audio/wav');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        except Exception:self.send_error(503)
        finally:lock.release()

ThreadingHTTPServer(('0.0.0.0',5000),Handler).serve_forever()
