"""Bounded local speech workers. Callers own authorization and media persistence.

This is a synchronous, finite-chunk adapter, not a realtime session protocol.
Run it off the ASGI event loop. Models and Python are trusted operator config;
workers do not inherit application credentials or download missing models.
Process resource limits are not a host/filesystem security sandbox.
"""
from dataclasses import dataclass
from contextlib import ExitStack
import io
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave

MAX_ASR_SECONDS = 60
MAX_AUDIO_BYTES = 12 * 1024 * 1024
MAX_RESULT_BYTES = 256 * 1024
MAX_TTS_SECONDS = 120
MAX_TEXT_CHARS = 2000
MAX_WALL_SECONDS = 120
_SLOTS = threading.BoundedSemaphore(2)  # per application process
_WORKER_FILE = str(Path(__file__).resolve())
_SAFE_ERRORS = {'dependency_unavailable', 'model_unavailable', 'output_limit', 'invalid_input', 'worker_failed'}


def _stop_worker(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


class SpeechError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(f'Local speech unavailable: {code}')


@dataclass(frozen=True)
class SpeechConfig:
    python: str | None = None
    asr_model: str | None = None
    tts_model: str | None = None


def _wav(data, *, asr=False):
    if not isinstance(data, bytes) or not data or len(data) > MAX_AUDIO_BYTES:
        raise SpeechError('input_limit' if asr else 'invalid_output')
    try:
        with wave.open(io.BytesIO(data), 'rb') as wav:
            rate, frames = wav.getframerate(), wav.getnframes()
            if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getcomptype() != 'NONE'
                    or not 8000 <= rate <= 48000 or (asr and rate != 16000) or frames < 1):
                raise ValueError('format')
            duration = frames / rate
            if duration > (MAX_ASR_SECONDS if asr else MAX_TTS_SECONDS):
                raise ValueError('duration')
            if len(wav.readframes(frames)) != frames * 2:
                raise ValueError('truncated')
            return rate, duration
    except (wave.Error, EOFError, ValueError, OverflowError):
        raise SpeechError('invalid_input' if asr else 'invalid_output') from None


class LocalSpeechService:
    def __init__(self, config=None):
        self.config = config or SpeechConfig()

    def _configured(self, kind):
        cfg = self.config
        model = cfg.asr_model if kind == 'asr' else cfg.tts_model
        if not cfg.python or not model:
            raise SpeechError('not_configured')
        if not os.path.isabs(cfg.python) or not os.path.isfile(cfg.python) or not os.access(cfg.python, os.X_OK):
            raise SpeechError('runtime_unavailable')
        path = Path(model)
        if not path.is_absolute():
            raise SpeechError('model_unavailable')
        files = [path / name for name in ('model.bin', 'config.json', 'tokenizer.json')] if kind == 'asr' else [path, Path(str(path) + '.json')]
        if any(not item.is_file() or not os.access(item, os.R_OK) for item in files):
            raise SpeechError('model_unavailable')
        return str(path)

    def health(self):
        health = {'qualified': False, 'mode': 'local_bounded_chunks'}
        for kind in ('asr', 'tts'):
            try:
                model = self._configured(kind)
                result, _ = self._run({'operation': 'health', 'kind': kind, 'model': model}, timeout=15)
                version = result.get('dependency_version')
                if not isinstance(version, str) or not 0 < len(version) <= 64:
                    raise SpeechError('invalid_output')
                health[kind] = {'available': True, 'reason_code': 'dependencies_ready', 'dependency_version': version,
                                'model_loaded': False}
            except SpeechError as exc:
                health[kind] = {'available': False, 'reason_code': exc.code, 'model_loaded': False}
        return health

    def transcribe(self, audio, *, timeout=90, cancel=None):
        model = self._configured('asr')
        _, duration = _wav(audio, asr=True)
        result, _ = self._run({'operation': 'asr', 'model': model}, audio=audio, timeout=timeout, cancel=cancel)
        segments = result.get('segments')
        text = result.get('text')
        if (not isinstance(text, str) or len(text) > 16000 or result.get('language') != 'zh'
                or not isinstance(segments, list) or len(segments) > 256):
            raise SpeechError('invalid_output')
        last = 0.0
        for segment in segments:
            if not isinstance(segment, dict) or set(segment) != {'start', 'end', 'text'}:
                raise SpeechError('invalid_output')
            start, end = segment['start'], segment['end']
            if (type(start) not in (int, float) or type(end) not in (int, float)
                    or not math.isfinite(start) or not math.isfinite(end)
                    or not last <= start <= end <= duration + .1
                    or not isinstance(segment['text'], str) or len(segment['text']) > 16000):
                raise SpeechError('invalid_output')
            last = end
        if text != ''.join(segment['text'] for segment in segments).strip():
            raise SpeechError('invalid_output')
        return {'status': 'complete' if text else 'no_speech', 'text': text, 'segments': segments,
                'language': 'zh', 'duration_seconds': duration, 'coverage': 'audio_transcription'}

    def synthesize(self, text, *, timeout=90, cancel=None):
        model = self._configured('tts')
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS or '\x00' in text:
            raise SpeechError('invalid_input')
        try:
            if len(text.encode('utf-8')) > 8000:
                raise SpeechError('invalid_input')
        except UnicodeError:
            raise SpeechError('invalid_input') from None
        result, audio = self._run({'operation': 'tts', 'model': model, 'text': text.strip()}, timeout=timeout, cancel=cancel)
        rate, duration = _wav(audio)
        if result.get('sample_rate') != rate:
            raise SpeechError('invalid_output')
        return {'audio': audio, 'content_type': 'audio/wav', 'sample_rate': rate,
                'duration_seconds': duration, 'voice': 'configured_local_voice'}

    def _run(self, request, *, audio=None, timeout=90, cancel=None):
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= MAX_WALL_SECONDS:
            raise SpeechError('invalid_timeout')
        if cancel is not None and cancel.is_set():
            raise SpeechError('cancelled')
        if not _SLOTS.acquire(blocking=False):
            raise SpeechError('busy')
        try:
            with ExitStack() as stack:
                temporary = stack.enter_context(tempfile.TemporaryDirectory(prefix='af-speech-'))
                root = Path(temporary)
                if audio is not None:
                    (root / 'input.wav').write_bytes(audio)
                    request = {**request, 'audio_path': str(root / 'input.wav')}
                config = root / 'request.json'
                config.write_text(json.dumps(request, ensure_ascii=False), encoding='utf-8')
                result, output = root / 'result.json', root / 'output.wav'
                env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': temporary, 'TMPDIR': temporary,
                    'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1', 'OMP_NUM_THREADS': '2',
                    'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '2', 'TOKENIZERS_PARALLELISM': 'false'}
                started = time.monotonic()
                process = subprocess.Popen([self.config.python, '-I', _WORKER_FILE, '--speech-worker',
                    str(config), str(result), str(output)], cwd=temporary, env=env,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True)
                # LIFO: terminate and reap before removing the request/audio files.
                stack.callback(_stop_worker, process)
                while True:
                    if cancel is not None and cancel.is_set():
                        raise SpeechError('cancelled')
                    if time.monotonic() - started > timeout:
                        raise SpeechError('timeout')
                    for path, limit in ((result, MAX_RESULT_BYTES), (output, MAX_AUDIO_BYTES)):
                        if path.exists() and path.stat().st_size > limit:
                            raise SpeechError('output_limit')
                    if process.poll() is not None:
                        break
                    time.sleep(.025)
                if process.returncode != 0:
                    raise SpeechError('worker_failed')
                try:
                    value = json.loads(result.read_bytes())
                except (OSError, ValueError, UnicodeError):
                    raise SpeechError('invalid_output') from None
                if not isinstance(value, dict):
                    raise SpeechError('invalid_output')
                if 'error' in value:
                    raise SpeechError(value['error'] if isinstance(value['error'], str) and value['error'] in _SAFE_ERRORS else 'worker_failed')
                return value, output.read_bytes() if output.exists() else b''
        except OSError:
            raise SpeechError('runtime_unavailable') from None
        finally:
            _SLOTS.release()


def _worker(request, output):
    # Applied before importing native model libraries; no application imports.
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (4 * 1024**3, 4 * 1024**3))
    resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_AUDIO_BYTES, MAX_AUDIO_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if request['operation'] == 'health':
        from importlib.metadata import version
        if request['kind'] == 'asr':
            from faster_whisper import WhisperModel
            package = 'faster-whisper'
        else:
            from piper import PiperVoice
            package = 'piper-tts'
        return {'dependency_version': version(package)}
    if request['operation'] == 'asr':
        import numpy as np
        from faster_whisper import WhisperModel
        with wave.open(request['audio_path'], 'rb') as wav:
            audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2').astype(np.float32) / 32768.0
        model = WhisperModel(request['model'], device='cpu', compute_type='int8',
            cpu_threads=2, num_workers=1, local_files_only=True)
        source, _ = model.transcribe(audio, language='zh', beam_size=1,
            vad_filter=True, condition_on_previous_text=False)
        segments = []
        for row in source:
            segments.append({'start': row.start, 'end': row.end, 'text': row.text})
            if len(segments) > 256 or sum(len(item['text']) for item in segments) > 16000:
                raise SpeechError('output_limit')
        return {'text': ''.join(row['text'] for row in segments).strip(), 'segments': segments, 'language': 'zh'}
    if request['operation'] == 'tts':
        from piper import PiperVoice
        voice = PiperVoice.load(request['model'], use_cuda=False)
        with wave.open(str(output), 'wb') as wav:
            voice.synthesize_wav(request['text'], wav)
        with wave.open(str(output), 'rb') as wav:
            return {'sample_rate': wav.getframerate()}
    raise SpeechError('invalid_input')


if __name__ == '__main__':
    if len(sys.argv) != 5 or sys.argv[1] != '--speech-worker':
        raise SystemExit(2)
    try:
        value = _worker(json.loads(Path(sys.argv[2]).read_text(encoding='utf-8')), Path(sys.argv[4]))
    except ImportError:
        value = {'error': 'dependency_unavailable'}
    except SpeechError as exc:
        value = {'error': exc.code}
    except Exception:
        value = {'error': 'worker_failed'}
    Path(sys.argv[3]).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
