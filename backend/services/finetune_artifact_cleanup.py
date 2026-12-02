"""Durable, owner-scoped retries for revoked fine-tuning job directories."""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
import re
import shutil

from models.finetune_artifact_cleanup import FinetuneArtifactCleanup
from time_utils import utcnow

logger = logging.getLogger(__name__)


def enqueue_cleanup(db, owner_id: str, batch_id: int, directory_path: str | Path) -> int:
    row = FinetuneArtifactCleanup(
        owner_id=str(owner_id), batch_id=int(batch_id), directory_path=str(directory_path),
        status="pending", attempts=0, last_error="",
    )
    db.add(row)
    db.flush()
    return int(row.id)


def _remove_job_directory(owner_id: str, batch_id: int, directory_path: str) -> None:
    root = Path(os.environ.get("AGENTFLOW_FINETUNE_ROOT")
                or "~/.agentflow/finetune").expanduser().resolve()
    owner_name = hashlib.sha256(str(owner_id).encode("utf-8")).hexdigest()[:24]
    expected_owner = root / owner_name
    raw = Path(directory_path).expanduser()
    if not os.path.lexists(expected_owner):
        return
    if expected_owner.is_symlink():
        raise ValueError("拒绝清理符号链接用户目录")
    if raw.is_symlink():
        raise ValueError("拒绝清理符号链接目录")
    try:
        owner_dir = expected_owner.resolve(strict=True)
        directory = raw.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise OSError("无法解析训练目录") from exc
    if owner_dir != expected_owner or directory.parent != owner_dir:
        raise ValueError("训练目录不属于该用户的微调私有目录")
    if not re.fullmatch(rf"batch-{int(batch_id)}-attempt-[0-9]+-[0-9a-f]{{8}}", directory.name):
        raise ValueError("训练目录批次标识不匹配")
    # Missing directories mean an earlier attempt already completed successfully.
    if not os.path.lexists(directory):
        return
    if not directory.is_dir():
        raise ValueError("训练路径不是普通目录")
    shutil.rmtree(directory)


def process_pending_cleanup(db, *, limit: int = 100,
                            cleanup_ids: list[int] | None = None) -> int:
    """Delete revoked training directories; transient failures remain retryable."""
    query = db.query(FinetuneArtifactCleanup).filter_by(status="pending")
    if cleanup_ids is not None:
        ids = [int(value) for value in cleanup_ids]
        if not ids:
            return 0
        query = query.filter(FinetuneArtifactCleanup.id.in_(ids))
    rows = query.order_by(FinetuneArtifactCleanup.id.asc()).with_for_update(
        skip_locked=True,
    ).limit(max(1, min(int(limit), 500))).all()
    completed = 0
    for row in rows:
        row.attempts += 1
        row.updated_at = utcnow()
        try:
            _remove_job_directory(row.owner_id, row.batch_id, row.directory_path)
        except ValueError as exc:
            row.status = "blocked"
            row.last_error = str(exc)[:512]
            logger.error("Fine-tuning cleanup blocked id=%s batch_id=%s: %s",
                         row.id, row.batch_id, row.last_error)
        except OSError as exc:
            row.last_error = str(exc)[:512]
            logger.warning("Fine-tuning cleanup failed id=%s batch_id=%s attempt=%s: %s",
                           row.id, row.batch_id, row.attempts, row.last_error)
        else:
            db.delete(row)
            completed += 1
    db.commit()
    return completed
