"""Private, path-scoped storage for task attachments."""
import os
import stat
import uuid
from pathlib import Path

import config
from models.task_attachment import TaskAttachmentCleanup
from time_utils import utcnow


MAX_TASK_ATTACHMENT_BYTES = 100 * 1024 * 1024


def task_upload_path(workspace_id: int, task_id: int, attachment_id: str) -> str:
    root = os.path.realpath(config.TASK_ATTACHMENT_UPLOAD_ROOT)
    directory = os.path.realpath(os.path.join(root, str(int(workspace_id)), str(int(task_id))))
    if os.path.commonpath((root, directory)) != root or directory == root:
        raise ValueError("invalid task attachment storage scope")
    return os.path.join(directory, f"{attachment_id}.upload")


def store_task_upload(workspace_id: int, task_id: int, attachment_id: str, data: bytes) -> str:
    path = task_upload_path(workspace_id, task_id, attachment_id)
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    real_directory = os.path.realpath(directory)
    root = os.path.realpath(config.TASK_ATTACHMENT_UPLOAD_ROOT)
    if os.path.commonpath((root, real_directory)) != root or real_directory == root:
        raise ValueError("task attachment directory escaped its storage root")
    temporary = path + ".part"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(temporary, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    return path


def read_task_upload(workspace_id: int, task_id: int, file_path: str) -> str:
    root = os.path.realpath(config.TASK_ATTACHMENT_UPLOAD_ROOT)
    expected_dir = os.path.realpath(os.path.join(root, str(int(workspace_id)), str(int(task_id))))
    actual_path = os.path.realpath(file_path)
    if os.path.commonpath((root, expected_dir)) != root or expected_dir == root:
        raise ValueError("invalid task attachment storage scope")
    if os.path.commonpath((expected_dir, actual_path)) != expected_dir or actual_path == expected_dir:
        raise ValueError("task attachment file is outside its task directory")
    if os.path.islink(file_path) or not os.path.isfile(actual_path):
        raise FileNotFoundError("task attachment file is missing")
    return actual_path


def clone_task_upload(source_workspace_id: int, source_task_id: int, source_path: str,
                      target_workspace_id: int, target_task_id: int, attachment_id: str,
                      *, max_bytes: int = MAX_TASK_ATTACHMENT_BYTES) -> tuple[str, bytes]:
    """Copy a task attachment into a new task-owned path without following symlinks."""
    safe_path = read_task_upload(source_workspace_id, source_task_id, source_path)
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(safe_path, flags)
    try:
        metadata = os.fstat(fd)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > max_bytes:
            raise ValueError("task attachment is not a regular file or exceeds the clone limit")
        with os.fdopen(fd, "rb") as source:
            contents = source.read(max_bytes + 1)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    if len(contents) > max_bytes:
        raise ValueError("task attachment exceeds the clone limit")
    target_path = store_task_upload(
        target_workspace_id, target_task_id, attachment_id, contents,
    )
    return target_path, contents


def enqueue_cleanup(db, rows: list[tuple[int, int, str]]) -> int:
    for workspace_id, task_id, file_path in rows:
        db.add(TaskAttachmentCleanup(
            workspace_id=int(workspace_id), work_item_id=int(task_id), file_path=str(file_path),
            status="pending", attempts=0, last_error="",
        ))
    db.flush()
    return len(rows)


def process_pending_cleanup(db, *, limit: int = 100) -> int:
    rows = db.query(TaskAttachmentCleanup).filter_by(status="pending").order_by(
        TaskAttachmentCleanup.id.asc(),
    ).with_for_update(skip_locked=True).limit(max(1, min(int(limit), 500))).all()
    completed = 0
    for row in rows:
        row.attempts += 1
        row.updated_at = utcnow()
        try:
            path = read_task_upload(row.workspace_id, row.work_item_id, row.file_path)
            os.unlink(path)
            directory = os.path.dirname(path)
            try:
                os.rmdir(directory)
            except OSError:
                pass
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            row.last_error = str(exc)[:512]
        else:
            db.delete(row)
            completed += 1
    db.commit()
    return completed


def sanitize_filename(filename: str) -> str:
    normalized = str(filename or "").replace("\\", "/")
    name = Path(normalized).name
    name = "".join(char for char in name if char >= " " and char != "\x7f").strip()
    return name[:255]


def new_attachment_id() -> str:
    return str(uuid.uuid4())
