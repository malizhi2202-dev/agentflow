"""Normalize authorized audio into bounded, contiguous PCM WAV segments.

This synchronous preprocessing layer does not transcribe, authenticate, publish,
or persist attachments. Consume files inside the context manager, off ASGI loop.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import json
import math
from pathlib import Path
import tempfile
import threading
import time
import wave

from services.group_video_processing import (FFMPEG, FFPROBE, VideoError, VideoLimits,
    _check, _copy_source, _number, _run)

_SLOTS = threading.BoundedSemaphore(2)
_FLAGS = ['-protocol_whitelist', 'file', '-format_whitelist', 'mov,matroska,webm,ogg,mp3,wav,flac', '-threads', '1']
_MOV_FLAGS = ['-enable_drefs', '0', '-use_absolute_path', '0']


class AudioError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(f'Audio preprocessing unavailable: {code}')


@dataclass(frozen=True)
class AudioLimits:
    max_input_bytes: int = 100 * 1024 * 1024
    max_duration_seconds: float = 120
    segment_seconds: int = 60


def _prepare(path, fd, root, limits, deadline, cancel):
    source = root / 'source.bin'
    digest = _copy_source(path, fd, source, VideoLimits(max_input_bytes=limits.max_input_bytes), deadline, cancel)
    _run([FFPROBE, '-v', 'error', *_FLAGS, *_MOV_FLAGS, '-show_entries',
        'format=format_name,duration:stream=index,codec_type,codec_name,sample_rate,channels,start_time,duration:stream_disposition=attached_pic',
        '-of', 'json', str(source)], root, deadline, cancel, capture=True)
    try:
        probe = json.loads((root / 'probe.json').read_bytes())
        streams = probe['streams']
        if not isinstance(streams, list) or len(streams) > 8:
            raise AudioError('stream_limit')
        if any(row.get('codec_type') == 'video' and not row.get('disposition', {}).get('attached_pic') for row in streams):
            raise AudioError('video_requires_preprocessing')
        audio = [row for row in streams if row.get('codec_type') == 'audio']
        if len(audio) != 1:
            raise AudioError('no_audio' if not audio else 'multiple_audio_tracks')
        track = audio[0]
        names = probe['format']['format_name'].split(',')
        content_type = next((mime for name, mime in (
            ('mov', 'audio/mp4'), ('matroska', 'audio/webm'), ('webm', 'audio/webm'),
            ('ogg', 'audio/ogg'), ('mp3', 'audio/mpeg'), ('wav', 'audio/wav'), ('flac', 'audio/flac')) if name in names), None)
        if content_type is None:
            raise AudioError('unsupported_format')
        durations = [_number(value) for value in (probe['format'].get('duration'), track.get('duration')) if value is not None]
        if not durations or max(durations) <= 0:
            raise AudioError('invalid_metadata')
        if max(durations) > limits.max_duration_seconds:
            raise AudioError('duration_limit')
        if (not 1 <= int(track['channels']) <= 8 or not 8000 <= int(track['sample_rate']) <= 192000):
            raise AudioError('audio_format_limit')
        origin = _number(track.get('start_time', 0))
        flags = _FLAGS + (_MOV_FLAGS if 'mov' in names else [])
    except (ValueError, TypeError, KeyError, AttributeError):
        raise AudioError('invalid_metadata') from None
    output = root / 'normalized.wav'
    # One second beyond the accepted cap detects understated container duration;
    # never silently accept a prefix clipped exactly to the permitted duration.
    _run([FFMPEG, '-nostdin', '-hide_banner', '-v', 'error', '-y', '-xerror',
        *flags, '-err_detect', 'explode', '-i', str(source), '-map', f"0:{track['index']}",
        '-vn', '-sn', '-dn', '-map_metadata', '-1', '-t', str(limits.max_duration_seconds + 1),
        '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', '-threads', '1', str(output)],
        root, deadline, cancel, capture=False)
    try:
        with wave.open(str(output), 'rb') as normalized:
            if ((normalized.getframerate(), normalized.getnchannels(), normalized.getsampwidth()) != (16000, 1, 2)
                    or normalized.getcomptype() != 'NONE'):
                raise AudioError('invalid_output')
            count = normalized.getnframes()
            if not 0 < count <= int(limits.max_duration_seconds * 16000):
                raise AudioError('duration_limit')
            segments, start = [], 0
            while start < count:
                _check(deadline, cancel)
                end = min(count, start + limits.segment_seconds * 16000)
                pcm = normalized.readframes(end - start)
                if len(pcm) != (end - start) * 2:
                    raise AudioError('invalid_output')
                segment = root / f'segment-{len(segments):03d}.wav'
                with wave.open(str(segment), 'wb') as target:
                    target.setparams((1, 2, 16000, 0, 'NONE', 'not compressed')); target.writeframes(pcm)
                segments.append({'path': str(segment), 'start_sample': start, 'end_sample': end,
                    'start_seconds': start / 16000, 'end_seconds': end / 16000})
                start = end
    except (OSError, wave.Error, EOFError):
        raise AudioError('invalid_output') from None
    _check(deadline, cancel)
    return {'source_content_type': content_type, 'source_sha256': digest, 'source_start_seconds': origin,
        'sample_rate': 16000, 'channels': 1, 'sample_width': 2, 'sample_count': count,
        'duration_seconds': count / 16000, 'normalized_path': str(output), 'segments': segments,
        'coverage': 'complete_normalized_audio', 'transcribed': False}


@contextmanager
def normalize_group_audio(path=None, *, fd=None, limits=None, timeout=90, cancel=None):
    limits = limits or AudioLimits()
    if (not isinstance(limits, AudioLimits) or type(limits.max_input_bytes) is not int
            or not 0 < limits.max_input_bytes <= 100 * 1024**2
            or type(limits.max_duration_seconds) not in (int, float)
            or not math.isfinite(limits.max_duration_seconds) or not 0 < limits.max_duration_seconds <= 120
            or type(limits.segment_seconds) is not int or not 1 <= limits.segment_seconds <= 60):
        raise AudioError('invalid_limits')
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 120:
        raise AudioError('invalid_timeout')
    deadline = time.monotonic() + timeout
    if not _SLOTS.acquire(blocking=False):
        raise AudioError('busy')
    try:
        with tempfile.TemporaryDirectory(prefix='af-audio-') as temporary:
            try:
                result = _prepare(path, fd, Path(temporary), limits, deadline, cancel)
            except VideoError as exc:
                raise AudioError(exc.code) from None
            yield result
    finally:
        _SLOTS.release()
