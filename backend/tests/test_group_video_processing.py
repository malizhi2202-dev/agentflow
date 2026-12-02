"""Actual ffmpeg-generated files; no model/ASR understanding is claimed."""
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
import wave
from unittest.mock import patch

from services.group_video_processing import VideoError, VideoLimits, preprocess_video


class VideoProcessingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        cls.silent=cls.root/'silent.mp4';cls.sound=cls.root/'sound.mp4'
        base=['/usr/bin/ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-f','lavfi',
            '-i','testsrc2=size=160x96:rate=10:duration=2']
        subprocess.run(base+['-an','-c:v','mpeg4','-threads','1',str(cls.silent)],check=True,timeout=15)
        subprocess.run(base+['-f','lavfi','-i','sine=frequency=440:sample_rate=16000:duration=2',
            '-c:v','mpeg4','-threads','1','-c:a','aac','-shortest',str(cls.sound)],check=True,timeout=15)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_real_silent_video_frames_have_positions_and_cleanup(self):
        with preprocess_video(self.silent,limits=VideoLimits(frame_interval_seconds=.5,max_frames=3)) as result:
            self.assertEqual(result['audio']['status'],'absent')
            self.assertEqual(result['coverage'],'sparse_frames_only')
            self.assertEqual(result['metadata']['width'],160)
            self.assertEqual(result['metadata']['height'],96)
            frames=result['frames'];self.assertEqual(len(frames),3)
            self.assertEqual([round(row['timestamp_seconds'],1) for row in frames],[0.0,.7,1.4])
            for frame in frames:self.assertTrue(Path(frame['path']).read_bytes().startswith(b'\xff\xd8'))
            root=Path(frames[0]['path']).parent
        self.assertFalse(root.exists());self.assertTrue(self.silent.exists())

    def test_real_video_audio_is_bounded_pcm_and_caller_exception_cleans(self):
        root=None
        with self.assertRaisesRegex(RuntimeError,'caller'):
            with preprocess_video(self.sound) as result:
                audio=result['audio'];self.assertEqual(audio['status'],'extracted')
                with wave.open(audio['path'],'rb') as wav:
                    self.assertEqual((wav.getframerate(),wav.getnchannels(),wav.getsampwidth()),(16000,1,2))
                    self.assertGreater(wav.getnframes(),16000)
                root=Path(audio['path']).parent
                raise RuntimeError('caller')
        self.assertFalse(root.exists())

    def test_authorized_fd_is_copied_without_closing_or_changing_offset(self):
        with self.silent.open('rb') as source:
            source.seek(10)
            with preprocess_video(fd=source.fileno()) as result:self.assertTrue(result['frames'])
            self.assertEqual(source.tell(),10)

    def test_duration_size_and_resolution_limits_fail_before_extraction(self):
        for limits,code in ((VideoLimits(max_duration_seconds=1),'duration_limit'),
                            (VideoLimits(max_input_bytes=10),'input_limit'),
                            (VideoLimits(max_dimension=100),'resolution_limit')):
            with self.subTest(code=code):
                with self.assertRaises(VideoError) as caught:
                    with preprocess_video(self.silent,limits=limits):self.fail('over quota')
                self.assertEqual(caught.exception.code,code)

    def test_corrupt_playlists_and_url_paths_are_rejected(self):
        for name,content in (('broken.mp4',b'not a video'),('network.m3u8',b'#EXTM3U\nhttp://127.0.0.1:9/private\n'),
                             ('files.ffconcat',b'ffconcat version 1.0\nfile /etc/passwd\n')):
            path=self.root/name;path.write_bytes(content)
            with self.subTest(name=name),self.assertRaises(VideoError):
                with preprocess_video(path):self.fail('unsafe source')
        with self.assertRaises(VideoError):
            with preprocess_video('https://example.com/movie.mp4'):self.fail('URL')

    def test_symlink_refused_and_limits_cannot_be_raised(self):
        link=self.root/'link.mp4';link.symlink_to(self.silent)
        with self.assertRaises(VideoError) as caught:
            with preprocess_video(link):self.fail('symlink')
        self.assertEqual(caught.exception.code,'invalid_input')
        with self.assertRaises(VideoError):
            with preprocess_video(self.silent,limits=VideoLimits(max_frames=61)):self.fail('raised limit')

    def test_timeout_cancel_and_missing_binary_leave_no_temporary_files(self):
        from services import group_video_processing as service
        temp_root=self.root/'jobs';temp_root.mkdir()
        original=tempfile.TemporaryDirectory
        with patch.object(service.tempfile,'TemporaryDirectory',side_effect=lambda **kw:original(dir=temp_root,**kw)):
            with self.assertRaises(VideoError) as caught:
                with preprocess_video(self.silent,timeout=.001):self.fail('timeout')
            self.assertEqual(caught.exception.code,'timeout')
            self.assertEqual(list(temp_root.iterdir()),[])
            cancel=threading.Event();cancel.set()
            with self.assertRaises(VideoError) as caught:
                with preprocess_video(self.silent,cancel=cancel):self.fail('cancel')
            self.assertEqual(caught.exception.code,'cancelled')
            with patch.object(service,'FFPROBE','/nonexistent/ffprobe'):
                with self.assertRaises(VideoError) as caught:
                    with preprocess_video(self.silent):self.fail('binary')
            self.assertEqual(caught.exception.code,'runtime_unavailable')
            self.assertEqual(list(temp_root.iterdir()),[])

    def test_active_cancel_reaps_worker_before_removing_artifacts(self):
        cancel=threading.Event();original=subprocess.Popen;captured=[]
        def launch(*args,**kwargs):
            process=original(*args,**kwargs);captured.append((process,kwargs['cwd']))
            cancel.set();return process
        with patch('services.group_video_processing.subprocess.Popen',side_effect=launch):
            with self.assertRaises(VideoError) as caught:
                with preprocess_video(self.sound,cancel=cancel):self.fail('cancel')
        self.assertEqual(caught.exception.code,'cancelled')
        self.assertIsNotNone(captured[0][0].poll());self.assertFalse(Path(captured[0][1]).exists())

    def test_real_webm_and_audio_only_container(self):
        webm=self.root/'small.webm';audio=self.root/'audio-only.mp4'
        subprocess.run(['/usr/bin/ffmpeg','-nostdin','-v','error','-y','-i',str(self.silent),
            '-c:v','libvpx','-threads','1',str(webm)],check=True,timeout=15)
        with preprocess_video(webm) as result:
            self.assertTrue(result['frames']);self.assertEqual(result['audio']['status'],'absent')
        subprocess.run(['/usr/bin/ffmpeg','-nostdin','-v','error','-y','-i',str(self.sound),
            '-vn','-c:a','copy',str(audio)],check=True,timeout=15)
        with self.assertRaises(VideoError) as caught:
            with preprocess_video(audio):self.fail('no video stream')
        self.assertEqual(caught.exception.code,'no_video')

    def test_concurrency_slot_is_bounded_and_released(self):
        from services.group_video_processing import _SLOTS
        _SLOTS.acquire();_SLOTS.acquire()
        try:
            with self.assertRaises(VideoError) as caught:
                with preprocess_video(self.silent):self.fail('busy')
            self.assertEqual(caught.exception.code,'busy')
        finally:_SLOTS.release();_SLOTS.release()
        with preprocess_video(self.silent) as result:self.assertTrue(result['frames'])


if __name__=='__main__':unittest.main()
