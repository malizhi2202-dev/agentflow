"""Presentation metadata derived from authorized project documents."""
import json

def document_metadata(document):
    generated = document.file_path.startswith('project-source://')
    try:
        meta = json.loads(document.description or '{}') if generated else {}
        if not isinstance(meta, dict):
            meta = {}
    except (ValueError, TypeError):
        meta = {}
    kind = meta.get('kind')
    category = ('summary' if kind in ('project', 'run') else 'code') if generated else 'external'
    return {'category': category, 'source_kind': kind if generated else 'upload',
            'source_id': meta.get('id'), 'version': meta.get('version') or meta.get('sha256')}
