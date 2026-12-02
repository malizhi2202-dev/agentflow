"""Bounded local speech transport; model quality is a separate real-device gate."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave

from services.speech_service import LocalSpeechService, SpeechConfig, SpeechError


def wav_bytes(seconds=0.1, rate=16000, channels=1):
    target=io.BytesIO()
    with wave.open(target,'wb') as wav:
        wav.setparams((channels,2,rate,0,'NONE','not compressed'))
        wav.writeframes(b'\0' * int(seconds*rate)*channels*2)
    return target.getvalue()


class SpeechServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.model=root/'asr';self.model.mkdir()
        for name in ('model.bin','config.json','tokenizer.json'):(self.model/name).write_text('{}')
        self.voice=root/'voice.onnx';self.voice.write_bytes(b'fixture')
        Path(str(self.voice)+'.json').write_text('{}')
        self.config=SpeechConfig(python=sys.executable,asr_model=str(self.model),tts_model=str(self.voice))
        self.service=LocalSpeechService(self.config)
        self.script=root/'fixture.py'

    def worker(self,body):
        self.script.write_text('import json,sys,time,os,wave\nfrom pathlib import Path\n'
            'request=json.loads(Path(sys.argv[2]).read_text())\n'
            'result=Path(sys.argv[3]); audio=Path(sys.argv[4])\n'+body)
        return patch('services.speech_service._WORKER_FILE',str(self.script))

    def test_unconfigured_health_and_calls_are_explicit(self):
        service=LocalSpeechService(SpeechConfig())
        health=service.health()
        self.assertFalse(health['qualified'])
        self.assertEqual(health['asr']['reason_code'],'not_configured')
        self.assertEqual(health['tts']['reason_code'],'not_configured')
        with self.assertRaises(SpeechError) as caught:service.transcribe(wav_bytes())
        self.assertEqual(caught.exception.code,'not_configured')

    def test_invalid_input_refused_before_worker(self):
        with patch('services.speech_service.subprocess.Popen') as process:
            for data in (b'not audio',wav_bytes(rate=8000),wav_bytes(channels=2),wav_bytes(seconds=61)):
                with self.subTest(size=len(data)):
                    with self.assertRaises(SpeechError):self.service.transcribe(data)
            for text in ('','x'*2001,'\x00secret','\ud800'):
                with self.assertRaises(SpeechError):self.service.synthesize(text)
            process.assert_not_called()

    def test_asr_timestamps_and_silence(self):
        with self.worker("result.write_text(json.dumps({'text':'你好','segments':[{'start':0.0,'end':0.1,'text':'你好'}],'language':'zh'}))"):
            result=self.service.transcribe(wav_bytes())
        self.assertEqual(result['text'],'你好');self.assertEqual(result['status'],'complete')
        with self.worker("result.write_text(json.dumps({'text':'','segments':[],'language':'zh'}))"):
            self.assertEqual(self.service.transcribe(wav_bytes())['status'],'no_speech')

    def test_tts_wav_and_minimal_environment(self):
        body="""assert 'SPEECH_TEST_SECRET' not in os.environ
assert 'HTTP_PROXY' not in os.environ
assert os.environ['HF_HUB_OFFLINE']=='1'
assert request['text']=='你好'
with wave.open(str(audio),'wb') as wav:
    wav.setparams((1,2,22050,0,'NONE','not compressed'));wav.writeframes(b'\\0'*4410)
result.write_text(json.dumps({'sample_rate':22050}))
"""
        with patch.dict(os.environ,{'SPEECH_TEST_SECRET':'not for worker','HTTP_PROXY':'secret'}),self.worker(body):
            result=self.service.synthesize('你好')
        self.assertEqual(result['content_type'],'audio/wav')
        with wave.open(io.BytesIO(result['audio']),'rb') as wav:self.assertEqual(wav.getframerate(),22050)

    def test_timeout_and_cancellation_kill_worker(self):
        with self.worker('time.sleep(30)'):
            with self.assertRaises(SpeechError) as caught:self.service.transcribe(wav_bytes(),timeout=0.15)
        self.assertEqual(caught.exception.code,'timeout')
        cancel=threading.Event();timer=threading.Timer(.1,cancel.set);timer.start();self.addCleanup(timer.cancel)
        with self.worker('time.sleep(30)'):
            with self.assertRaises(SpeechError) as caught:self.service.synthesize('你好',cancel=cancel)
        self.assertEqual(caught.exception.code,'cancelled')

    def test_cancel_reaps_process_and_removes_private_temporary_files(self):
        import subprocess
        started=threading.Event();cancel=threading.Event();captured=[];original=subprocess.Popen
        def launch(*args,**kwargs):
            process=original(*args,**kwargs);captured.append((process,kwargs['cwd']));started.set();return process
        def stop():
            started.wait(3);cancel.set()
        thread=threading.Thread(target=stop);thread.start()
        with self.worker('time.sleep(30)'),patch('services.speech_service.subprocess.Popen',side_effect=launch):
            with self.assertRaises(SpeechError) as caught:self.service.synthesize('你好',cancel=cancel)
        thread.join(3)
        self.assertEqual(caught.exception.code,'cancelled')
        self.assertIsNotNone(captured[0][0].poll())
        self.assertFalse(Path(captured[0][1]).exists())

    def test_oversized_tts_and_invalid_audio_are_refused(self):
        for body,code in (("audio.write_bytes(b'x'*13000000);result.write_text('{}')",'output_limit'),
                          ("audio.write_bytes(b'not WAV');result.write_text('{}')",'invalid_output')):
            with self.subTest(code=code),self.worker(body):
                with self.assertRaises(SpeechError) as caught:self.service.synthesize('你好')
                self.assertEqual(caught.exception.code,code)

    def test_missing_model_does_not_start_worker_and_reports_safe_health(self):
        self.voice.unlink()
        with patch('services.speech_service.subprocess.Popen') as process:
            with self.assertRaises(SpeechError) as caught:self.service.synthesize('你好')
            self.assertEqual(caught.exception.code,'model_unavailable');process.assert_not_called()

    def test_worker_faults_and_malformed_results_never_echo_private_errors(self):
        cases=(('raise RuntimeError("SECRET /home/private")','worker_failed'),
            ("result.write_text('SECRET invalid JSON')",'invalid_output'),
            ("result.write_text(json.dumps({'error':'SECRET'}))",'worker_failed'),
            ("result.write_text(json.dumps({'text':'x','segments':[{'start':0,'end':999,'text':'x'}],'language':'zh'}))",'invalid_output'),
            ("result.write_text('x'*300000)",'output_limit'))
        for body,code in cases:
            with self.subTest(code=code),self.worker(body):
                with self.assertRaises(SpeechError) as caught:self.service.transcribe(wav_bytes())
                self.assertEqual(caught.exception.code,code)
                self.assertNotIn('SECRET',str(caught.exception))

    def test_busy_is_fail_fast_and_slot_released_after_error(self):
        from services.speech_service import _SLOTS
        _SLOTS.acquire();_SLOTS.acquire()
        try:
            with self.assertRaises(SpeechError) as caught:self.service.transcribe(wav_bytes())
            self.assertEqual(caught.exception.code,'busy')
        finally:_SLOTS.release();_SLOTS.release()
        with self.worker("result.write_text(json.dumps({'text':'','segments':[],'language':'zh'}))"):
            self.assertEqual(self.service.transcribe(wav_bytes())['status'],'no_speech')

    def test_health_probes_dependencies_without_claiming_model_qualification(self):
        with self.worker("result.write_text(json.dumps({'dependency_version':'fixture-version'}))"):
            health=self.service.health()
        self.assertFalse(health['qualified'])
        self.assertTrue(health['asr']['available']);self.assertTrue(health['tts']['available'])
        self.assertNotIn(str(self.model),json.dumps(health))


if __name__=='__main__':unittest.main()
