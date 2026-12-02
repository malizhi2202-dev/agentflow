"""Bounded image/PDF material creation, without vision inference or credentials.

Call in a thread with an authorized source. Files exist only inside the context.
The worker has resource limits, not an OS filesystem security sandbox.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import asdict, dataclass, fields
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

_SLOTS = threading.BoundedSemaphore(2)
_ERRORS = {'invalid_media', 'dependency_unavailable', 'encrypted_pdf', 'pixel_limit',
           'page_limit', 'invalid_pages', 'animated_image', 'output_limit', 'worker_failed'}


class VisionError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(f'Visual preprocessing unavailable: {code}')


@dataclass(frozen=True)
class VisionLimits:
    max_image_bytes: int = 20 * 1024 * 1024
    max_pdf_bytes: int = 100 * 1024 * 1024
    max_pixels: int = 40_000_000
    max_pdf_pages: int = 200
    max_render_pages: int = 20
    max_output_edge: int = 1536


def _check(deadline, cancel):
    if cancel is not None and cancel.is_set():
        raise VisionError('cancelled')
    if time.monotonic() >= deadline:
        raise VisionError('timeout')


def _stop(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


@contextmanager
def prepare_visual_material(path=None, *, fd=None, content_type, pages=None, limits=None,
                            python=None, timeout=60, cancel=None):
    from services.group_video_processing import VideoError, VideoLimits, _copy_source
    limits = limits or VisionLimits()
    if not isinstance(limits, VisionLimits) or any(type(getattr(limits, field.name)) is not int or
            not 0 < getattr(limits, field.name) <= getattr(VisionLimits(), field.name) for field in fields(limits)):
        raise VisionError('invalid_limits')
    if content_type not in ('image/png', 'image/jpeg', 'application/pdf'):
        raise VisionError('unsupported_format')
    if pages is not None and (content_type != 'application/pdf' or not isinstance(pages, list)
            or not 0 < len(pages) <= limits.max_render_pages or any(type(page) is not int or page < 1 for page in pages)
            or len(set(pages)) != len(pages)):
        raise VisionError('invalid_pages')
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 120:
        raise VisionError('invalid_timeout')
    python = python or sys.executable
    if not os.path.isabs(python) or not os.path.isfile(python) or not os.access(python, os.X_OK):
        raise VisionError('runtime_unavailable')
    deadline = time.monotonic() + timeout
    _check(deadline, cancel)
    if not _SLOTS.acquire(blocking=False):
        raise VisionError('busy')
    try:
        with ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='af-vision-')))
            source = root / 'source.bin'
            try:
                digest = _copy_source(path, fd, source, VideoLimits(max_input_bytes=
                    limits.max_pdf_bytes if content_type == 'application/pdf' else limits.max_image_bytes), deadline, cancel)
            except VideoError as exc:
                raise VisionError(exc.code) from None
            with source.open('rb') as stream:
                header = stream.read(8)
            detected = ('image/png' if header == b'\x89PNG\r\n\x1a\n' else
                        'image/jpeg' if header.startswith(b'\xff\xd8\xff') else
                        'application/pdf' if header.startswith(b'%PDF-') else None)
            if detected != content_type:
                raise VisionError('format_mismatch')
            request = root / 'request.json'
            request.write_text(json.dumps({'source': str(source), 'content_type': content_type,
                'pages': pages, 'limits': asdict(limits)}), encoding='utf-8')
            try:
                process = subprocess.Popen([python, '-I', str(Path(__file__).resolve()), '--vision-worker', str(request)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True, cwd=root, env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8',
                        'HOME': str(root), 'TMPDIR': str(root), 'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1'})
            except OSError:
                raise VisionError('runtime_unavailable') from None
            stopped = False
            def reap():
                nonlocal stopped
                if not stopped:
                    stopped = True
                    _stop(process)
            stack.callback(reap)
            while True:
                _check(deadline, cancel)
                outputs = [item for item in root.iterdir() if item.name not in ('source.bin', 'request.json')]
                if (any(item.stat().st_size > (256 * 1024 if item.name == 'result.json' else 5 * 1024**2) for item in outputs)
                        or sum(item.stat().st_size for item in outputs) > 64 * 1024**2):
                    raise VisionError('output_limit')
                if process.poll() is not None:
                    break
                time.sleep(.025)
            if process.returncode:
                raise VisionError('worker_failed')
            # Do not keep a PID-based kill callback armed while the caller
            # consumes files: the completed process PID may be reused meanwhile.
            reap()
            try:
                result = json.loads((root / 'result.json').read_bytes())
            except (OSError, ValueError, UnicodeError):
                raise VisionError('invalid_output') from None
            if not isinstance(result, dict):
                raise VisionError('invalid_output')
            if 'error' in result:
                raise VisionError(result['error'] if isinstance(result['error'], str) and result['error'] in _ERRORS else 'worker_failed')
            images = result.get('images')
            if not isinstance(images, list) or not 0 < len(images) <= limits.max_render_pages:
                raise VisionError('invalid_output')
            for item in images:
                if (not isinstance(item, dict) or not isinstance(item.get('filename'), str)
                        or not re.fullmatch(r'image-\d{4}\.jpg', item['filename'])):
                    raise VisionError('invalid_output')
                output = root / item.pop('filename')
                if (not output.is_file() or output.is_symlink() or not 0 < output.stat().st_size <= 5 * 1024**2
                        or any(type(item.get(side)) is not int or not 0 < item[side] <= limits.max_output_edge
                               for side in ('width', 'height'))):
                    raise VisionError('invalid_output')
                with output.open('rb') as image:
                    if image.read(3) != b'\xff\xd8\xff':
                        raise VisionError('invalid_output')
                item['path'] = str(output)
            result.update(source_sha256=digest, understood=False, coverage='rendered_images_only')
            yield result
    finally:
        _SLOTS.release()


def _save_image(image, root, number, page, limits):
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(image)
    if image.mode in ('RGBA', 'LA') or 'transparency' in image.info:
        rgba = image.convert('RGBA')
        rgb = Image.new('RGB', rgba.size, 'white');rgb.paste(rgba, mask=rgba.getchannel('A'))
    else:
        rgb = image.convert('RGB')
    rgb.thumbnail((limits.max_output_edge, limits.max_output_edge), Image.Resampling.LANCZOS)
    filename = f'image-{number:04d}.jpg'
    # Explicit fresh save drops EXIF, comments, ICC and other owner metadata.
    rgb.save(root / filename, format='JPEG', quality=85)
    item = {'filename': filename, 'page': page, 'width': rgb.width, 'height': rgb.height, 'content_type': 'image/jpeg'}
    rgb.close()
    return item


def _worker(request, root):
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
    resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
    resource.setrlimit(resource.RLIMIT_FSIZE, (5 * 1024**2, 5 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    from PIL import Image
    import warnings
    limits = VisionLimits(**request['limits'])
    Image.MAX_IMAGE_PIXELS = limits.max_pixels
    warnings.simplefilter('error', Image.DecompressionBombWarning)
    if request['content_type'] != 'application/pdf':
        try:
            with Image.open(request['source']) as image:
                if image.width * image.height > limits.max_pixels:
                    raise VisionError('pixel_limit')
                if image.format not in ('PNG', 'JPEG') or getattr(image, 'n_frames', 1) != 1:
                    raise VisionError('animated_image')
                image.verify()
            with Image.open(request['source']) as image:
                image.load();item = _save_image(image, root, 1, None, limits)
        except (Image.DecompressionBombWarning, Image.DecompressionBombError):
            raise VisionError('pixel_limit') from None
        return {'source_kind': 'image', 'images': [item], 'page_count': None,
                'omitted_pages': [], 'complete_render': True, 'gaps': ['image_not_interpreted']}
    import pypdfium2 as pdfium
    try:
        document = pdfium.PdfDocument(request['source'])
    except pdfium.PdfiumError as exc:
        raise VisionError('encrypted_pdf' if exc.err_code == 4 else 'invalid_media') from None
    with document:
        if pdfium.raw.FPDF_GetSecurityHandlerRevision(document) >= 0:
            raise VisionError('encrypted_pdf')
        count = len(document)
        if not 0 < count <= limits.max_pdf_pages:
            raise VisionError('page_limit')
        selected = request['pages'] or list(range(1, min(count, limits.max_render_pages) + 1))
        if any(number > count for number in selected):
            raise VisionError('invalid_pages')
        images = []
        for index, number in enumerate(selected, 1):
            page = document[number - 1]
            try:
                width, height = page.get_size()
                if (not all(math.isfinite(value) and value > 0 for value in (width, height))
                        or width * height > limits.max_pixels):
                    raise VisionError('pixel_limit')
                bitmap = page.render(scale=min(2, limits.max_output_edge / max(width, height)), may_draw_forms=False)
                try:
                    with bitmap.to_pil() as image:
                        images.append(_save_image(image, root, index, number, limits))
                finally:
                    bitmap.close()
            finally:
                page.close()
        omitted = [number for number in range(1, count + 1) if number not in selected]
        return {'source_kind': 'pdf', 'images': images, 'page_count': count, 'omitted_pages': omitted,
                'complete_render': not omitted, 'gaps': ['pages_not_interpreted', 'interactive_forms_not_rendered'] +
                    (['page_budget_incomplete'] if omitted else [])}


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--vision-worker':
        raise SystemExit(2)
    request_path = Path(sys.argv[2])
    try:
        result = _worker(json.loads(request_path.read_text(encoding='utf-8')), request_path.parent)
    except ImportError:
        result = {'error': 'dependency_unavailable'}
    except VisionError as exc:
        result = {'error': exc.code}
    except Exception:
        result = {'error': 'invalid_media'}
    (request_path.parent / 'result.json').write_text(json.dumps(result), encoding='utf-8')
