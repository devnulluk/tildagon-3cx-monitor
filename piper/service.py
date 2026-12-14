"""Internal-only bounded Piper worker. Never logs spoken text or credentials."""
import hmac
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
token=Path('/models/service.token').read_text().strip()
lock=threading.Lock()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        if self.path!='/health':self.send_error(404);return
        self.send_response(200);self.send_header('Content-Length','5');self.end_headers();self.wfile.write(b'ready')
    def do_POST(self):
        if self.path!='/speak' or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+token):
            self.send_error(403);return
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=2048:raise ValueError()
            data=json.loads(self.rfile.read(size));text=data['text']
            if set(data)!={'text'} or not isinstance(text,str) or not 1<=len(text)<=240 or any(ord(c)<32 for c in text):raise ValueError()
        except (ValueError,KeyError,TypeError):self.send_error(400);return
        if not lock.acquire(blocking=False):self.send_error(503);return
        try:
            out=io.BytesIO()
            with wave.open(out,'wb') as wav:voice.synthesize_wav(text,wav)
            raw=out.getvalue()
            if len(raw)>1_800_044:raise ValueError()
            self.send_response(200);self.send_header('Content-Type','audio/wav');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        except Exception:self.send_error(503)
        finally:lock.release()

ThreadingHTTPServer(('0.0.0.0',5000),Handler).serve_forever()
