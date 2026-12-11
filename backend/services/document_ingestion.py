"""Shared text extraction and chunking for Agent and project knowledge files."""
from __future__ import annotations

import os
import re
import threading


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".py", ".js", ".json"}


def sanitize_filename(filename: str) -> str:
    basename = os.path.basename(filename or "")
    safe = re.sub(r"[^\w\u4e00-\u9fff\-.]", "_", basename)
    safe = re.sub(r"_+", "_", safe).strip("_.")
    return safe or "unnamed_file"


def extract_text(file_path: str, ext: str, *, data: bytes | None = None) -> str:
    ext = ext.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise RuntimeError(f"不支持的文件类型: {ext}")
    if ext in (".txt", ".md", ".py", ".js", ".json"):
        if data is not None:
            return data.decode("utf-8", errors="replace")
        with open(file_path, "r", encoding="utf-8", errors="replace") as file:
            return file.read()
    if ext == ".pdf":
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(file_path)
            return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        except Exception as exc:
            raise RuntimeError(f"PDF 解析失败: {exc}") from exc
    try:
        from docx import Document
        doc = Document(file_path)
        return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception as exc:
        raise RuntimeError(f"DOCX 解析失败: {exc}") from exc


def chunk_text(text: str, max_chars: int = 2000) -> list[str]:
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for paragraph in (text or "").split("\n\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) > max_chars:
            if current:
                chunks.append("\n\n".join(current))
                current, current_len = [], 0
            chunks.extend(paragraph[i:i + max_chars] for i in range(0, len(paragraph), max_chars))
            continue
        added = len(paragraph) + (2 if current else 0)
        if current and current_len + added > max_chars:
            chunks.append("\n\n".join(current))
            current, current_len = [paragraph], len(paragraph)
        else:
            current.append(paragraph)
            current_len += added
    if current:
        chunks.append("\n\n".join(current))
    return chunks


# 新入口用于群材料；旧 extract_text 的返回值与调用合同保持不变。
DOCUMENT_LIMITS = {'input_bytes': 100 * 1024 * 1024, 'pages': 200, 'cells': 10000,
                   'rows': 10000, 'columns': 256, 'sheets': 20, 'segments': 20000,
                   'text_chars': 500000, 'zip_bytes': 64 * 1024 * 1024,
                   'zip_entry_bytes': 16 * 1024 * 1024, 'zip_entries': 1000}
DOCUMENT_EXTENSIONS = SUPPORTED_EXTENSIONS | {'.csv', '.xlsx'}
_DOCUMENT_WORKERS = threading.BoundedSemaphore(2)


class DocumentParseError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__({'limit_exceeded': '文档超出解析上限', 'encrypted_document': '加密文档需要先解密',
            'invalid_encoding': '文档不是有效UTF-8文本', 'unsafe_document': '文档包含不安全的结构',
            'unsupported_format': '尚不支持该文件的内容解析', 'parse_timeout': '文档解析超时',
            'parser_unavailable': '文档解析依赖不可用', 'resource_limit': '文档解析达到进程资源上限',
            'invalid_document': '文档损坏或格式不正确'}.get(code, '文档解析失败'))


def _check_document_zip(stream, limits):
    import zipfile
    from defusedxml import ElementTree
    from defusedxml.common import DefusedXmlException
    stream.seek(0)
    with zipfile.ZipFile(stream) as archive:
        entries = archive.infolist()
        if len(entries) > limits['zip_entries'] or sum(i.file_size for i in entries) > limits['zip_bytes']:
            raise DocumentParseError('limit_exceeded')
        for entry in entries:
            if entry.flag_bits & 1:
                raise DocumentParseError('encrypted_document')
            if (entry.file_size > limits['zip_entry_bytes'] or
                    entry.file_size > max(1, entry.compress_size) * 1000):
                raise DocumentParseError('limit_exceeded')
            if (entry.filename.startswith(('/', '\\')) or '..' in entry.filename.replace('\\', '/').split('/')
                    or 'vbaproject' in entry.filename.lower()):
                raise DocumentParseError('unsafe_document')
            if entry.filename.endswith(('.xml', '.rels')):
                try:
                    ElementTree.fromstring(archive.read(entry), forbid_dtd=True, forbid_entities=True,
                                           forbid_external=True)
                except DefusedXmlException:
                    raise DocumentParseError('unsafe_document')
        return [entry.filename for entry in entries]


def _extract_document_stream(stream, ext, limits):
    """仅在受限子进程中调用；所有文本均为材料，不执行公式、宏或外链。"""
    segments, gaps = [], []
    chars = 0
    cells = 0

    def add(text, location, **extra):
        nonlocal chars
        text = str(text) if text is not None else ''
        if not text.strip():
            return
        chars += len(text)
        if chars > limits['text_chars'] or len(segments) >= limits['segments']:
            raise DocumentParseError('limit_exceeded')
        segments.append({'text': text, 'location': location, **extra})

    def cell(row, column):
        nonlocal cells
        cells += 1
        if cells > limits['cells'] or row > limits['rows'] or column > limits['columns']:
            raise DocumentParseError('limit_exceeded')

    if ext in ('.docx', '.xlsx'):
        if stream.read(8) == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
            raise DocumentParseError('encrypted_document')
        stream.seek(0)
        names = _check_document_zip(stream, limits)
        stream.seek(0)
    if ext in ('.txt', '.md', '.py', '.js', '.json', '.csv'):
        import io
        text = io.TextIOWrapper(stream, encoding='utf-8-sig', errors='strict', newline='')
        if ext == '.csv':
            import csv
            csv.field_size_limit(min(limits['text_chars'], 500000))
            reader = csv.reader(text, strict=True)
            previous = 0
            for row_id, values in enumerate(reader, 1):
                for col, value in enumerate(values, 1):
                    cell(row_id, col)
                    add(value, {'row': row_id, 'column': col, 'line_start': previous + 1, 'line_end': reader.line_num})
                previous = reader.line_num
                if row_id > limits['rows']:
                    raise DocumentParseError('limit_exceeded')
        else:
            for line, value in enumerate(text, 1):
                if line > limits['rows']:
                    raise DocumentParseError('limit_exceeded')
                add(value.rstrip('\r\n'), {'line_start': line, 'line_end': line})
    elif ext == '.pdf':
        from PyPDF2 import PdfReader
        reader = PdfReader(stream, strict=True)
        if reader.is_encrypted:
            raise DocumentParseError('encrypted_document')
        if len(reader.pages) > limits['pages']:
            raise DocumentParseError('limit_exceeded')
        for index, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ''
            add(text, {'page': index})
            if len(text.strip()) < 20:
                gaps.append({'code': 'page_requires_vision', 'location': {'page': index}})
            resources = page.get('/Resources', {})
            if hasattr(resources, 'get_object'):
                resources = resources.get_object()
            if resources.get('/XObject'):
                gaps.append({'code': 'page_visual_content_not_parsed', 'location': {'page': index}})
    elif ext == '.docx':
        from docx import Document
        from docx.text.paragraph import Paragraph
        from docx.table import Table
        from docx.oxml.ns import qn
        document = Document(stream)
        paragraph_id = table_id = 0
        for element in document.element.body:
            if element.tag == qn('w:p'):
                paragraph_id += 1
                if paragraph_id > limits['rows']:
                    raise DocumentParseError('limit_exceeded')
                add(Paragraph(element, document).text, {'paragraph': paragraph_id})
            elif element.tag == qn('w:tbl'):
                table_id += 1
                for row_id, row in enumerate(Table(element, document).rows, 1):
                    for col_id, value in enumerate(row.cells, 1):
                        cell(row_id, col_id)
                        add(value.text, {'table': table_id, 'row': row_id, 'column': col_id})
                        if value.tables:
                            gaps.append({'code': 'nested_table_not_parsed', 'location': {'table': table_id, 'row': row_id, 'column': col_id}})
        for name in names:
            if name.startswith(('word/media/', 'word/header', 'word/footer', 'word/footnotes', 'word/endnotes')):
                gaps.append({'code': 'non_body_content_not_parsed', 'location': {'part': name}})
    elif ext == '.xlsx':
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter
        import io
        data = stream.read(limits['input_bytes'] + 1)
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        values = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            if len(book.worksheets) > limits['sheets']:
                raise DocumentParseError('limit_exceeded')
            for sheet, cached in zip(book.worksheets, values.worksheets):
                if (sheet.max_row and sheet.max_row > limits['rows']) or (sheet.max_column and sheet.max_column > limits['columns']):
                    raise DocumentParseError('limit_exceeded')
                # 不信任声明为A1:A1的伪造dimension，逐行读实际单元格并限制总访问量。
                sheet.reset_dimensions(); cached.reset_dimensions()
                for row_id, (row, saved) in enumerate(zip(sheet.iter_rows(), cached.iter_rows()), 1):
                    if row_id > limits['rows']:
                        raise DocumentParseError('limit_exceeded')
                    for col_id, (value, cached_value) in enumerate(zip(row, saved), 1):
                        cell(row_id, col_id)
                        location = {'sheet': sheet.title, 'cell': f'{get_column_letter(col_id)}{row_id}',
                                    'row': row_id, 'column': col_id}
                        if value.data_type == 'f':
                            add(value.value, location, formula=value.value,
                                cached_value=str(cached_value.value) if cached_value.value is not None else None,
                                value_origin='cached_not_recalculated')
                            gaps.append({'code': 'formula_cache_missing' if cached_value.value is None else 'formula_cache_not_recalculated',
                                         'location': location})
                        else:
                            add(value.value, location)
            if any(name.startswith(('xl/drawings/', 'xl/charts/', 'xl/externalLinks/')) for name in names):
                gaps.append({'code': 'workbook_visual_or_external_content_not_parsed', 'location': {}})
        finally:
            book.close(); values.close()
    return {'status': 'empty' if not segments else 'partial' if gaps else 'complete',
            'segments': segments, 'gaps': gaps, 'text_chars': chars, 'format': ext.lstrip('.'), 'coverage': 'text_only'}


def extract_document(file_path, ext, *, fd=None, limits=None, timeout=15):
    """带位置的新入口：仅解析受限本地文件，不接受URL；可使用已鉴权的打开FD。"""
    import json
    import stat
    import subprocess
    import sys
    ext = ext.lower()
    if ext not in DOCUMENT_EXTENSIONS:
        raise DocumentParseError('unsupported_format')
    effective = dict(DOCUMENT_LIMITS)
    for name, value in (limits or {}).items():
        if name not in effective or type(value) is not int or value < 1 or value > effective[name]:
            raise ValueError('limits must only lower documented positive bounds')
        effective[name] = value
    owned = fd is None
    try:
        if owned:
            if os.path.islink(file_path):
                raise DocumentParseError('invalid_document')
            fd = os.open(file_path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise DocumentParseError('invalid_document')
        if info.st_size > effective['input_bytes']:
            raise DocumentParseError('limit_exceeded')
        if not _DOCUMENT_WORKERS.acquire(blocking=False):
            raise DocumentParseError('resource_limit')
        try:
            if os.name == 'nt' and ext in ('.txt', '.md', '.py', '.js', '.json'):
                # Windows cannot pass POSIX file descriptors to the resource-limited
                # worker. Plain UTF-8 text needs no document parser: keep its read
                # bounded before decoding and retain the shared segment/text limits.
                import io
                max_bytes = min(effective['input_bytes'], effective['text_chars'] * 4)
                if info.st_size > max_bytes:
                    raise DocumentParseError('limit_exceeded')
                os.lseek(fd, 0, os.SEEK_SET)
                with os.fdopen(os.dup(fd), 'rb') as stream:
                    data = stream.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise DocumentParseError('limit_exceeded')
                return _extract_document_stream(io.BytesIO(data), ext, effective)
            result = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--document-worker', str(fd), ext,
                json.dumps(effective)], pass_fds=(fd,), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=min(15, timeout), env={'LANG': 'C.UTF-8', 'OPENBLAS_NUM_THREADS': '1'})
        finally:
            _DOCUMENT_WORKERS.release()
        if result.returncode != 0:
            raise DocumentParseError('resource_limit')
        if len(result.stdout) > 8 * 1024 * 1024:
            raise DocumentParseError('limit_exceeded')
        payload = json.loads(result.stdout)
        if 'error' in payload:
            raise DocumentParseError(payload['error'])
        return payload
    except subprocess.TimeoutExpired:
        raise DocumentParseError('parse_timeout')
    except UnicodeError as exc:
        raise DocumentParseError('invalid_encoding') from exc
    except (OSError, ValueError) as exc:
        raise DocumentParseError('invalid_document') from exc
    finally:
        if owned and fd is not None:
            os.close(fd)


if __name__ == '__main__':
    import json
    import resource
    import sys
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        with os.fdopen(int(sys.argv[2]), 'rb') as source:
            source.seek(0)
            output = _extract_document_stream(source, sys.argv[3], json.loads(sys.argv[4]))
    except DocumentParseError as exc:
        output = {'error': exc.code}
    except UnicodeError:
        output = {'error': 'invalid_encoding'}
    except ImportError:
        output = {'error': 'parser_unavailable'}
    except MemoryError:
        output = {'error': 'resource_limit'}
    except Exception:
        output = {'error': 'invalid_document'}
    print(json.dumps(output, ensure_ascii=False))
