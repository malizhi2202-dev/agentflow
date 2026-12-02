"""Real FFmpeg audio containers and exact PCM segmentation."""
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
import wave
from unittest.mock import patch
from services.group_audio_processing import AudioError, AudioLimits, normalize_group_audio


class AudioProcessingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        cls.wav=cls.root/'source.wav'
        subprocess.run(['/usr/bin/ffmpeg','-nostdin','-v','error','-f','lavfi','-i',
            'sine=frequency=440:sample_rate=48000:duration=2.3','-ac','2',str(cls.wav)],check=True,timeout=15)
        cls.formats={'.webm':('libopus','audio/webm'),'.ogg':('libopus','audio/ogg'),
            '.m4a':('aac','audio/mp4'),'.mp3':('libmp3lame','audio/mpeg'),'.flac':('flac','audio/flac')}
        for ext,(codec,_) in cls.formats.items():
            subprocess.run(['/usr/bin/ffmpeg','-nostdin','-v','error','-i',str(cls.wav),
                '-c:a',codec,'-threads','1',str(cls.root/('source'+ext))],check=True,timeout=15)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_actual_supported_containers_are_detected_and_normalized(self):
        files=[(self.wav,'audio/wav')]+[(self.root/('source'+ext),mime) for ext,(_,mime) in self.formats.items()]
        for path,mime in files:
            with self.subTest(mime=mime):
                with normalize_group_audio(path) as result:
                    self.assertEqual(result['source_content_type'],mime);self.assertFalse(result['transcribed'])
                    self.assertGreater(result['duration_seconds'],2)
                    for segment in result['segments']:
                        with wave.open(segment['path'],'rb') as audio:
                            self.assertEqual((audio.getframerate(),audio.getnchannels(),audio.getsampwidth()),(16000,1,2))
                            self.assertEqual(audio.getnframes(),segment['end_sample']-segment['start_sample'])
                    root=Path(result['segments'][0]['path']).parent
                self.assertFalse(root.exists())

    def test_pcm_segmentation_has_no_gaps_overlap_or_dropped_tail(self):
        with normalize_group_audio(self.wav,limits=AudioLimits(segment_seconds=1)) as result:
            self.assertEqual(len(result['segments']),3)
            with wave.open(result['normalized_path'],'rb') as normalized:expected=normalized.readframes(normalized.getnframes())
            actual=b'';end=0
            for segment in result['segments']:
                self.assertEqual(segment['start_sample'],end)
                self.assertEqual(segment['start_seconds'],end/16000)
                self.assertLessEqual(segment['end_seconds']-segment['start_seconds'],1)
                with wave.open(segment['path'],'rb') as audio:actual+=audio.readframes(audio.getnframes())
                end=segment['end_sample']
            self.assertEqual(end,result['sample_count']);self.assertEqual(actual,expected)

    def test_default_split_keeps_sixty_second_boundary_and_short_tail(self):
        long=self.root/'long.wav'
        with wave.open(str(long),'wb') as audio:
            audio.setparams((1,2,16000,0,'NONE','not compressed'));audio.writeframes(b'\0'*(16000*60+4000)*2)
        with normalize_group_audio(long) as result:
            self.assertEqual([item['start_seconds'] for item in result['segments']],[0,60])
            self.assertEqual(result['segments'][1]['end_seconds'],60.25)

    def test_content_not_extension_and_descriptor_offset_preserved(self):
        renamed=self.root/'actually-mp3.wav';renamed.write_bytes((self.root/'source.mp3').read_bytes())
        with renamed.open('rb') as source:
            source.seek(7)
            with normalize_group_audio(fd=source.fileno()) as result:self.assertEqual(result['source_content_type'],'audio/mpeg')
            self.assertEqual(source.tell(),7)

    def test_invalid_sources_and_limits_are_refused(self):
        invalid=self.root/'corrupt.wav';invalid.write_bytes(b'RIFF not audio')
        playlist=self.root/'network.m3u8';playlist.write_bytes(b'#EXTM3U\nhttp://127.0.0.1:9/secret\n')
        for path in (invalid,playlist):
            with self.assertRaises(AudioError):
                with normalize_group_audio(path):pass
        for limits,code in ((AudioLimits(max_input_bytes=10),'input_limit'),
                            (AudioLimits(max_duration_seconds=1),'duration_limit'),
                            (AudioLimits(segment_seconds=61),'invalid_limits')):
            with self.subTest(code=code),self.assertRaises(AudioError) as caught:
                with normalize_group_audio(self.wav,limits=limits):pass
            self.assertEqual(caught.exception.code,code)

    def test_real_video_requires_video_preprocessing(self):
        video=self.root/'video.mp4'
        subprocess.run(['/usr/bin/ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=size=32x32:duration=1',
            '-i',str(self.wav),'-c:v','mpeg4','-threads','1','-c:a','aac','-shortest',str(video)],check=True,timeout=15)
        with self.assertRaises(AudioError) as caught:
            with normalize_group_audio(video):pass
        self.assertEqual(caught.exception.code,'video_requires_preprocessing')

    def test_timeout_active_cancel_and_caller_exception_cleanup(self):
        with self.assertRaises(AudioError) as caught:
            with normalize_group_audio(self.wav,timeout=.001):pass
        self.assertEqual(caught.exception.code,'timeout')
        cancel=threading.Event();children=[];original=subprocess.Popen
        def launch(*args,**kwargs):
            child=original(*args,**kwargs);children.append((child,kwargs['cwd']));cancel.set();return child
        with patch('services.group_video_processing.subprocess.Popen',side_effect=launch):
            with self.assertRaises(AudioError) as caught:
                with normalize_group_audio(self.wav,cancel=cancel):pass
        self.assertEqual(caught.exception.code,'cancelled')
        self.assertIsNotNone(children[0][0].poll());self.assertFalse(Path(children[0][1]).exists())
        with self.assertRaisesRegex(RuntimeError,'caller'):
            with normalize_group_audio(self.wav) as result:
                output=Path(result['normalized_path']);raise RuntimeError('caller')
        self.assertFalse(output.exists())

    def test_understated_probe_duration_cannot_silently_clip_long_audio(self):
        import json
        from services import group_audio_processing as service
        long=self.root/'over-limit.wav'
        with wave.open(str(long),'wb') as audio:
            audio.setparams((1,2,16000,0,'NONE','not compressed'));audio.writeframes(b'\0'*16000*121*2)
        with self.assertRaises(AudioError) as caught:
            with normalize_group_audio(long):pass
        self.assertEqual(caught.exception.code,'duration_limit')
        original=service._run
        def understated(args,root,*a,**kw):
            result=original(args,root,*a,**kw)
            if kw.get('capture'):
                metadata=json.loads((root/'probe.json').read_bytes());metadata['format']['duration']='1'
                for stream in metadata['streams']:stream['duration']='1'
                (root/'probe.json').write_text(json.dumps(metadata))
            return result
        with patch.object(service,'_run',side_effect=understated):
            with self.assertRaises(AudioError) as caught:
                with normalize_group_audio(long):self.fail('must reject decoded duration, not silently truncate')
        self.assertEqual(caught.exception.code,'duration_limit')

    def test_symlink_missing_binary_and_concurrency_limit(self):
        from services import group_audio_processing as service
        link=self.root/'linked.wav';link.symlink_to(self.wav)
        with self.assertRaises(AudioError) as caught:
            with normalize_group_audio(link):pass
        self.assertEqual(caught.exception.code,'invalid_input')
        with patch.object(service,'FFPROBE','/no/ffprobe'):
            with self.assertRaises(AudioError) as caught:
                with normalize_group_audio(self.wav):pass
        self.assertEqual(caught.exception.code,'runtime_unavailable')
        service._SLOTS.acquire();service._SLOTS.acquire()
        try:
            with self.assertRaises(AudioError) as caught:
                with normalize_group_audio(self.wav):pass
            self.assertEqual(caught.exception.code,'busy')
        finally:service._SLOTS.release();service._SLOTS.release()


if __name__=='__main__':unittest.main()
