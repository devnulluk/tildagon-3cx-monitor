import asyncio
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from bridge.voice_install import install_voice
from bridge.announcements import Announcements

def archive(unsafe=False,valid=True):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        z.writestr('../escape.onnx' if unsafe else 'voice.onnx',b'example-model')
        z.writestr('voice.onnx.json',json.dumps({'audio':{'sample_rate':22050}}) if valid else '{}')
    return b.getvalue()

class Response(io.BytesIO):
    url='https://release-assets.githubusercontent.com/example'
    def __init__(self,raw):super().__init__(raw);self.headers={'Content-Length':str(len(raw))}

class InstallerTests(unittest.TestCase):
    def test_installs_named_pair_without_extracting_paths_or_changing_other_files(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);(p/'service.token').write_text('keep-private');state={}
            with patch('bridge.voice_install.urllib.request.urlopen',return_value=Response(archive())):
                install_voice(p,'optimus',{'archive':'OptimusPrime.zip'},state,threading.Event())
            self.assertEqual((p/'optimus.onnx').read_bytes(),b'example-model')
            self.assertEqual((p/'service.token').read_text(),'keep-private')
            self.assertFalse(list(p.glob('.voice-install-*')))
    def test_rejects_traversal_bad_config_and_cancellation_without_partial_install(self):
        for raw,cancel in [(archive(unsafe=True),False),(archive(valid=False),False),(archive(),True)]:
            with tempfile.TemporaryDirectory() as temp:
                p=Path(temp);event=threading.Event()
                if cancel:event.set()
                with patch('bridge.voice_install.urllib.request.urlopen',return_value=Response(raw)):
                    with self.assertRaises(ValueError):install_voice(p,'optimus',{'archive':'OptimusPrime.zip'},{},event)
                self.assertFalse(list(p.iterdir()))
    def test_rejects_untrusted_identifier_and_url(self):
        with tempfile.TemporaryDirectory() as temp:
            for identifier,entry in [('../secret',{'archive':'OptimusPrime.zip'}),('optimus',{'archive':'https://example.com/voice.zip'})]:
                with self.assertRaises(ValueError):install_voice(temp,identifier,entry,{},threading.Event())

class InstallWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_background_install_appears_without_restart_and_keeps_selected_voice(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);models=p/'models';models.mkdir();(p/'token').write_text('x'*40)
            for suffix in ('.onnx','.onnx.json'):(models/('majel'+suffix)).write_text('existing')
            speech=Announcements(p/'speech.db','http://localhost:5000',p/'token',models_dir=models)
            def fake(root,identifier,entry,progress,cancelled):
                for suffix in ('.onnx','.onnx.json'):(root/(identifier+suffix)).write_text('new')
            try:
                before=speech.snapshot();self.assertNotIn('optimus',[v['id'] for v in before['voices']])
                with patch('bridge.voice_install.install_voice',side_effect=fake):
                    self.assertEqual(speech.start_install({'voice':'optimus'})['status'],'queued')
                    await speech.install_task
                after=speech.snapshot();self.assertIn('optimus',[v['id'] for v in after['voices']])
                self.assertEqual(after['voice'],'majel');self.assertEqual(after['voice_install']['stage'],'installed')
                self.assertEqual(speech.start_install({'voice':'optimus'})['status'],'already_installed')
                with self.assertRaises(ValueError):speech.start_install({'voice':'../../secret'})
            finally:await speech.close()

if __name__=='__main__':unittest.main()
