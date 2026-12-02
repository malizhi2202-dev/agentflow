"""Durable, path-scoped cleanup for uncommitted source-context file clones."""
import logging
import os
import uuid
from datetime import timedelta

from sqlalchemy import and_, or_

from models.source_context_object_intent import SourceContextObjectIntent
from models.task_attachment import TaskAttachment
from services.task_attachments import read_task_upload, task_upload_path
from time_utils import utcnow

logger = logging.getLogger(__name__)

INTENT_SETTLE_DELAY = timedelta(hours=1)
INTENT_LEASE_TIME = timedelta(minutes=5)
INTENT_RETRY_DELAY = timedelta(minutes=5)
SOURCE_CONTEXT_CLEANUP_BATCH_SIZE = 50


def record_clone_intents(workspace_id: int, work_item_id: int,
                         files: list[tuple[str, str]]) -> dict[str, int]:
    """Commit cleanup intents before any cloned file is written to disk."""
    if not files:
        return {}
    from database import SessionLocal

    now = utcnow()
    db = SessionLocal()
    try:
        rows = [SourceContextObjectIntent(
            workspace_id=int(workspace_id), work_item_id=int(work_item_id),
            attachment_id=str(attachment_id), file_path=str(file_path),
            status="pending", not_before=now + INTENT_SETTLE_DELAY,
            attempts=0, last_error="", created_at=now, updated_at=now,
        ) for attachment_id, file_path in files]
        db.add_all(rows)
        db.commit()
        return {row.attachment_id: row.id for row in rows}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def consume_clone_intents_for_attach(db, intent_ids: list[int], *,
                                    workspace_id: int, work_item_id: int) -> None:
    """Fence the sweeper and attach file rows/snapshot in the caller's commit."""
    ids = [int(value) for value in intent_ids]
    if not ids:
        return
    rows = (db.query(SourceContextObjectIntent)
            .filter(SourceContextObjectIntent.id.in_(ids),
                    SourceContextObjectIntent.workspace_id == int(workspace_id),
                    SourceContextObjectIntent.work_item_id == int(work_item_id))
            .order_by(SourceContextObjectIntent.id.asc())
            .with_for_update().populate_existing().all())
    if len(rows) != len(ids) or any(row.status != "pending" for row in rows):
        raise RuntimeError("来源附件清理已接管本次克隆，子任务创建已取消")
    for row in rows:
        db.delete(row)


def _validated_path(row: SourceContextObjectIntent, path: str) -> str:
    expected = task_upload_path(row.workspace_id, row.work_item_id, row.attachment_id)
    allowed = {os.path.abspath(expected), os.path.abspath(expected + ".part")}
    if os.path.abspath(row.file_path) != os.path.abspath(expected) \
            or os.path.abspath(path) not in allowed:
        raise ValueError("source-context cleanup path does not match its task and attachment")
    if os.path.islink(path):
        raise ValueError("refusing to unlink a source-context clone symlink")
    return read_task_upload(row.workspace_id, row.work_item_id, path)


def _remove_clone_files(row: SourceContextObjectIntent, *, preserve_final: bool) -> None:
    expected = task_upload_path(row.workspace_id, row.work_item_id, row.attachment_id)
    paths = [expected + ".part"]
    if not preserve_final:
        paths.insert(0, expected)
    for path in paths:
        if os.path.lexists(path):
            safe_path = _validated_path(row, path)
            os.unlink(safe_path)
    try:
        os.rmdir(os.path.dirname(expected))
    except OSError:
        pass


def _release_failed_intent(db, row: SourceContextObjectIntent, *, error: Exception,
                           now) -> None:
    row.status = "pending"
    row.not_before = now + INTENT_RETRY_DELAY
    row.lease_token = None
    row.lease_expires_at = None
    row.last_error = str(error)[:512]
    row.updated_at = now


def process_pending_cleanup(db, *, limit: int = SOURCE_CONTEXT_CLEANUP_BATCH_SIZE,
                            now=None) -> int:
    """Claim due intents, preserve committed attachments, and retry failures."""
    now = now or utcnow()
    due = or_(
        SourceContextObjectIntent.status == "pending",
        and_(SourceContextObjectIntent.status == "cleaning",
             SourceContextObjectIntent.lease_expires_at <= now),
    )
    claimed = (db.query(SourceContextObjectIntent)
               .filter(SourceContextObjectIntent.not_before <= now, due)
               .order_by(SourceContextObjectIntent.id.asc())
               .with_for_update(skip_locked=True)
               .limit(max(1, min(int(limit), SOURCE_CONTEXT_CLEANUP_BATCH_SIZE))).all())
    leases: list[tuple[int, str]] = []
    for row in claimed:
        token = str(uuid.uuid4())
        row.status = "cleaning"
        row.lease_token = token
        row.lease_expires_at = now + INTENT_LEASE_TIME
        row.attempts += 1
        row.updated_at = now
        leases.append((row.id, token))
    db.commit()

    completed = 0
    for intent_id, token in leases:
        row = (db.query(SourceContextObjectIntent)
               .filter_by(id=intent_id, status="cleaning", lease_token=token)
               .with_for_update().populate_existing().one_or_none())
        if row is None:
            db.rollback()
            continue
        attached = db.query(TaskAttachment.id).filter_by(
            id=row.attachment_id, workspace_id=row.workspace_id,
            work_item_id=row.work_item_id,
        ).with_for_update().first()
        try:
            _remove_clone_files(row, preserve_final=attached is not None)
        except ValueError as exc:
            row.status = "blocked"
            row.lease_token = None
            row.lease_expires_at = None
            row.last_error = str(exc)[:512]
            row.updated_at = now
            logger.error("source-context cleanup blocked id=%s: %s", row.id, row.last_error)
            db.commit()
        except OSError as exc:
            _release_failed_intent(db, row, error=exc, now=now)
            logger.warning("source-context cleanup failed id=%s attempt=%s: %s",
                           row.id, row.attempts, row.last_error)
            db.commit()
        else:
            db.delete(row)
            db.commit()
            completed += 1
    return completed


def cleanup_clone_after_rollback(db, intent_id: int) -> bool:
    """Best-effort immediate cleanup while leaving failures for the sweeper."""
    row = (db.query(SourceContextObjectIntent).filter_by(id=int(intent_id))
           .with_for_update().populate_existing().one_or_none())
    if row is None:
        return True
    if row.status != "pending":
        db.rollback()
        return False
    attached = db.query(TaskAttachment.id).filter_by(
        id=row.attachment_id, workspace_id=row.workspace_id,
        work_item_id=row.work_item_id,
    ).with_for_update().first()
    if attached is not None:
        try:
            _remove_clone_files(row, preserve_final=True)
        except ValueError as exc:
            row.status = "blocked"
            row.last_error = str(exc)[:512]
            row.updated_at = utcnow()
            db.commit()
            return False
        except OSError as exc:
            _release_failed_intent(db, row, error=exc, now=utcnow())
            db.commit()
            return False
        db.delete(row)
        db.commit()
        return True
    try:
        _remove_clone_files(row, preserve_final=False)
    except ValueError as exc:
        row.status = "blocked"
        row.last_error = str(exc)[:512]
        row.updated_at = utcnow()
        db.commit()
        return False
    except OSError as exc:
        _release_failed_intent(db, row, error=exc, now=utcnow())
        db.commit()
        return False
    db.delete(row)
    db.commit()
    return True
