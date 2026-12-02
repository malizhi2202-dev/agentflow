"""Durable, Agent-scoped retries for detached knowledge-source uploads."""
import logging
import os

from models.agent_upload_cleanup import AgentUploadCleanup
from time_utils import utcnow

logger = logging.getLogger(__name__)


def enqueue_cleanup(db, agent_id: int, file_path: str) -> int:
    row = AgentUploadCleanup(
        agent_id=int(agent_id), file_path=str(file_path),
        status="pending", attempts=0, last_error="",
    )
    db.add(row)
    db.flush()
    return row.id


def _remove_upload(agent_id: int, file_path: str) -> None:
    # Import the route constant at call time so deployments and tests use the
    # same configured root as the upload endpoint.
    from routes.agent_knowledge_api import ALLOWED_EXTENSIONS, UPLOAD_BASE_DIR

    root = os.path.realpath(UPLOAD_BASE_DIR)
    allowed_dir = os.path.realpath(os.path.join(root, str(int(agent_id))))
    raw_path = os.path.abspath(file_path)
    if os.path.islink(raw_path):
        raise ValueError("refusing to unlink a symlink")
    stored_path = os.path.realpath(raw_path)
    try:
        root_contains_agent = os.path.commonpath((root, allowed_dir)) == root
        agent_contains_path = os.path.commonpath((allowed_dir, stored_path)) == allowed_dir
    except ValueError as exc:
        raise ValueError("upload path is outside its Agent directory") from exc
    if not root_contains_agent or allowed_dir == root:
        raise ValueError("invalid Agent upload scope")
    if not agent_contains_path or stored_path == allowed_dir:
        raise ValueError("upload path is outside its Agent directory")
    if os.path.splitext(stored_path)[1].lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("unsupported Agent upload extension")
    if not os.path.lexists(stored_path):
        return
    if not os.path.isfile(stored_path):
        raise ValueError("Agent upload path is not a regular file")
    os.unlink(stored_path)


def process_pending_cleanup(db, *, limit: int = 100, cleanup_ids: list[int] | None = None) -> int:
    """Idempotently unlink queued files; errors remain visible for retry."""
    query = db.query(AgentUploadCleanup).filter_by(status="pending")
    if cleanup_ids is not None:
        ids = [int(value) for value in cleanup_ids]
        if not ids:
            return 0
        query = query.filter(AgentUploadCleanup.id.in_(ids))
    rows = query.order_by(AgentUploadCleanup.id.asc()).with_for_update(
        skip_locked=True,
    ).limit(max(1, min(int(limit), 500))).all()
    completed = 0
    for row in rows:
        row.attempts += 1
        row.updated_at = utcnow()
        try:
            _remove_upload(row.agent_id, row.file_path)
        except ValueError as exc:
            # A scope/symlink violation must not be retried as if it were a
            # transient storage failure, and must not starve later queue rows.
            row.status = "blocked"
            row.last_error = str(exc)[:512]
            logger.error("Agent upload cleanup blocked id=%s agent_id=%s: %s",
                         row.id, row.agent_id, row.last_error)
        except OSError as exc:
            row.last_error = str(exc)[:512]
            logger.warning("Agent upload cleanup failed id=%s agent_id=%s attempt=%s: %s",
                           row.id, row.agent_id, row.attempts, row.last_error)
        else:
            db.delete(row)
            completed += 1
    db.commit()
    return completed
