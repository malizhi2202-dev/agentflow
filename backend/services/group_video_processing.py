"""Finite local video preprocessing; no ACL, persistence, ASR or vision inference.

Use in a thread, with an already-authorized source. Derived files are valid only
inside the context manager. Resource limits and protocol restrictions are not
an OS filesystem sandbox. Only trusted deployment binaries may be configured.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass, fields
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import wave

FFPROBE = '/usr/bin/ffprobe'
FFMPEG = '/usr/bin/ffmpeg'
_SLOTS = threading.BoundedSemaphore(2)
_FORMATS = 'mov,matroska,webm,avi,mpegts,ogg,mpeg'
_INPUT_FLAGS = ['-protocol_whitelist', 'file', '-format_whitelist', _FORMATS,
                '-threads', '1']
_MOV_FLAGS = ['-enable_drefs', '0', '-use_absolute_path', '0']


class VideoError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(f'Video preprocessing unavailable: {code}')


@dataclass(frozen=True)
class VideoLimits:
    max_input_bytes: int = 100 * 1024 * 1024
    max_duration_seconds: float = 600
    max_dimension: int = 4096
    max_pixels: int = 4096 * 2160
    max_frames: int = 60
    frame_interval_seconds: float = 10


def _validate_limits(limits):
    defaults = VideoLimits()
    if not isinstance(limits, VideoLimits):
        raise VideoError('invalid_limits')
    for field in fields(limits):
        value = getattr(limits, field.name)
        ceiling = 600 if field.name == 'frame_interval_seconds' else getattr(defaults, field.name)
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= ceiling:
            raise VideoError('invalid_limits')
        if field.name not in ('max_duration_seconds', 'frame_interval_seconds') and type(value) is not int:
            raise VideoError('invalid_limits')


def _check(deadline, cancel):
    if cancel is not None and cancel.is_set():
        raise VideoError('cancelled')
    if time.monotonic() >= deadline:
        raise VideoError('timeout')


def _stop(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def _run(args, root, deadline, cancel, *, capture):
    _check(deadline, cancel)
    if not os.path.isfile(args[0]) or not os.access(args[0], os.X_OK):
        raise VideoError('runtime_unavailable')
    # Logs are private, bounded and never returned as an error message.
    with ExitStack() as stack:
        log = stack.enter_context(open(root / 'process.log', 'w+b'))
        out = stack.enter_context(open(root / 'probe.json', 'w+b')) if capture else subprocess.DEVNULL
        try:
            process = subprocess.Popen([sys.executable, '-I', str(Path(__file__).resolve()), '--limited-exec', *args],
                stdin=subprocess.DEVNULL, stdout=out, stderr=log, cwd=root,
                start_new_session=True, env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8',
                    'HOME': str(root), 'TMPDIR': str(root), 'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1'})
        except OSError:
            raise VideoError('runtime_unavailable') from None
        stack.callback(_stop, process)
        while True:
            _check(deadline, cancel)
            sizes = {path.name: path.stat().st_size for path in root.iterdir() if path.is_file()}
            if (sizes.get('process.log', 0) > 256 * 1024 or sizes.get('probe.json', 0) > 256 * 1024
                    or any(size > 1024 * 1024 for name, size in sizes.items() if name.endswith('.jpg'))
                    or sum(size for name, size in sizes.items() if name != 'source.bin') > 64 * 1024 * 1024):
                raise VideoError('output_limit')
            if process.poll() is not None:
                break
            time.sleep(.025)
        if process.returncode:
            raise VideoError('invalid_media')
        log.seek(0)
        return log.read(256 * 1024)


def _copy_source(path, fd, target, limits, deadline, cancel):
    if (path is None) == (fd is None):
        raise VideoError('invalid_input')
    handle = None
    try:
        if fd is None and os.path.islink(path):
            raise VideoError('invalid_input')
        handle = os.dup(fd) if fd is not None else os.open(
            path,
            os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0),
        )
        info = os.fstat(handle)
        if not stat.S_ISREG(info.st_mode) or info.st_size < 1:
            raise VideoError('invalid_input')
        if info.st_size > limits.max_input_bytes:
            raise VideoError('input_limit')
        digest, count = hashlib.sha256(), 0
        with target.open('wb') as output:
            while True:
                _check(deadline, cancel)
                chunk = os.pread(handle, 64 * 1024, count)
                if not chunk:
                    break
                count += len(chunk)
                if count > limits.max_input_bytes:
                    raise VideoError('input_limit')
                digest.update(chunk); output.write(chunk)
        if count != info.st_size:
            raise VideoError('source_changed')
        return digest.hexdigest()
    except (OSError, TypeError, ValueError):
        raise VideoError('invalid_input') from None
    finally:
        if handle is not None:
            os.close(handle)


def _number(value):
    try:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError()
        return number
    except (ValueError, TypeError):
        raise VideoError('invalid_metadata') from None


@contextmanager
def preprocess_video(path=None, *, fd=None, limits=None, timeout=90, cancel=None):
    limits = limits or VideoLimits()
    _validate_limits(limits)
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 120:
        raise VideoError('invalid_timeout')
    deadline = time.monotonic() + timeout
    _check(deadline, cancel)
    if not _SLOTS.acquire(blocking=False):
        raise VideoError('busy')
    try:
        with tempfile.TemporaryDirectory(prefix='af-video-') as temporary:
            root = Path(temporary)
            source = root / 'source.bin'
            digest = _copy_source(path, fd, source, limits, deadline, cancel)
            _run([FFPROBE, '-v', 'error', *_INPUT_FLAGS, *_MOV_FLAGS, '-show_entries',
                'format=duration,start_time,format_name:stream=index,codec_type,width,height,start_time',
                '-of', 'json', str(source)], root, deadline, cancel, capture=True)
            try:
                probe = json.loads((root / 'probe.json').read_bytes())
                streams = probe['streams']
                if not isinstance(streams, list) or len(streams) > 8:
                    raise VideoError('stream_limit')
                video = next((row for row in streams if row.get('codec_type') == 'video'), None)
                if video is None:
                    raise VideoError('no_video')
                audio = next((row for row in streams if row.get('codec_type') == 'audio'), None)
                duration = _number(probe['format'].get('duration'))
                width, height = video['width'], video['height']
                if type(width) is not int or type(height) is not int or min(width, height) < 1 or duration <= 0:
                    raise VideoError('invalid_metadata')
                if duration > limits.max_duration_seconds:
                    raise VideoError('duration_limit')
                if max(width, height) > limits.max_dimension or width * height > limits.max_pixels:
                    raise VideoError('resolution_limit')
                origin = _number(video.get('start_time', 0))
                input_flags = _INPUT_FLAGS + (_MOV_FLAGS if 'mov' in probe['format']['format_name'].split(',') else [])
            except (KeyError, ValueError, TypeError, AttributeError):
                raise VideoError('invalid_metadata') from None
            interval = max(limits.frame_interval_seconds, duration / limits.max_frames)
            # Select real decoded frames, then show their PTS, not requested seek times.
            filters = (f"setpts=PTS-STARTPTS,select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval})',"
                "scale=w='min(768,iw)':h='min(768,ih)':force_original_aspect_ratio=decrease,showinfo")
            logs = _run([FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'info', '-y', *input_flags,
                '-i', str(source), '-map', f"0:{video['index']}", '-an', '-sn', '-dn', '-vf', filters,
                '-vsync', '0', '-frames:v', str(limits.max_frames), '-threads', '1', '-q:v', '4',
                str(root / 'frame-%03d.jpg')], root, deadline, cancel, capture=False)
            timestamps = {}
            for match in re.finditer(rb'\bn:\s*(\d+)\s+pts:.*?pts_time:([\d.e+\-]+)', logs):
                timestamps[int(match[1])] = _number(match[2])
            frames = []
            for index, frame in enumerate(sorted(root.glob('frame-*.jpg'))):
                stamp = timestamps.get(index)
                if stamp is None or not 0 <= stamp <= duration + .1 or not frame.stat().st_size:
                    raise VideoError('invalid_output')
                frames.append({'path': str(frame), 'timestamp_seconds': stamp})
            if not frames or len(frames) > limits.max_frames:
                raise VideoError('invalid_output')
            track = {'status': 'absent'}
            gaps = ['sparse_frames_not_full_visual_coverage']
            if audio is not None:
                output = root / 'audio.wav'
                _run([FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', *input_flags,
                    '-i', str(source), '-map', f"0:{audio['index']}", '-vn', '-sn', '-dn',
                    '-t', str(limits.max_duration_seconds), '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le',
                    '-threads', '1', str(output)], root, deadline, cancel, capture=False)
                try:
                    with wave.open(str(output), 'rb') as wav:
                        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
                            raise VideoError('invalid_output')
                        seconds = wav.getnframes() / 16000
                        if not 0 < seconds <= limits.max_duration_seconds + .1:
                            raise VideoError('invalid_output')
                        if len(wav.readframes(wav.getnframes())) != wav.getnframes() * 2:
                            raise VideoError('invalid_output')
                except (wave.Error, EOFError):
                    raise VideoError('invalid_output') from None
                track = {'status': 'extracted', 'path': str(output), 'sample_rate': 16000,
                    'duration_seconds': seconds, 'start_offset_seconds': _number(audio.get('start_time', 0)) - origin}
                gaps.append('audio_not_transcribed')
            _check(deadline, cancel)
            yield {'metadata': {'duration_seconds': duration, 'width': width, 'height': height,
                'source_sha256': digest, 'timeline_origin_seconds': origin}, 'frames': frames, 'audio': track,
                'coverage': 'sparse_frames_only', 'gaps': gaps, 'sampling_interval_seconds': interval}
    finally:
        _SLOTS.release()


if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] != '--limited-exec':
        raise SystemExit(2)
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
    resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
    resource.setrlimit(resource.RLIMIT_FSIZE, (24 * 1024**2, 24 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.execv(sys.argv[2], sys.argv[2:])
