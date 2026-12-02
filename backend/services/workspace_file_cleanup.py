"""Durable and path-scoped cleanup for workspace-owned uploads."""
import os

import config
from models.workspace_file_cleanup import WorkspaceFileCleanup
from time_utils import utcnow


def enqueue_cleanup(db, documents: list[tuple[int, str]]) -> int:
    """Record upload paths before their owning workspace graph is deleted."""
    for memory_space_id, file_path in documents:
        db.add(WorkspaceFileCleanup(
            memory_space_id=int(memory_space_id), file_path=str(file_path),
            status="pending", attempts=0, last_error="",
        ))
    db.flush()
    return len(documents)


def _remove_upload(memory_space_id: int, file_path: str) -> None:
    root = os.path.realpath(config.MEMORY_UPLOAD_ROOT)
    allowed_dir = os.path.realpath(os.path.join(root, str(memory_space_id)))
    stored_path = os.path.realpath(file_path)
    if os.path.commonpath((root, allowed_dir)) != root or allowed_dir == root:
        raise ValueError("invalid memory space storage scope")
    if os.path.commonpath((allowed_dir, stored_path)) != allowed_dir or stored_path == allowed_dir:
        raise ValueError("upload path is outside its memory space")
    if os.path.isfile(stored_path):
        os.unlink(stored_path)


def process_pending_cleanup(db, *, limit: int = 100) -> int:
    """Idempotently unlink queued files; failed paths remain for later retry."""
    rows = db.query(WorkspaceFileCleanup).filter_by(status="pending").order_by(
        WorkspaceFileCleanup.id.asc(),
    ).with_for_update(skip_locked=True).limit(max(1, min(int(limit), 500))).all()
    completed = 0
    for row in rows:
        row.attempts += 1
        row.updated_at = utcnow()
        try:
            _remove_upload(row.memory_space_id, row.file_path)
        except (OSError, ValueError) as exc:
            row.last_error = str(exc)[:512]
        else:
            db.delete(row)
            completed += 1
    db.commit()
    return completed
