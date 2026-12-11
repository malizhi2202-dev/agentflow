"""Per-run project checkout for local DSh/Codex executors.

Repository URLs are treated as untrusted input. Only approved Git hosts over
HTTPS/SSH are accepted; embedded credentials, local transports and non-public
DNS targets are rejected. Git can use the executor owner's local credential
helper without exposing it to the Agent process or the platform database.
"""
from __future__ import annotations

import ipaddress
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit


class WorkspaceError(RuntimeError):
    pass


MAX_FILE_BYTES = 120000


class WorkspaceCancelled(WorkspaceError):
    """The server revoked or stopped a run while a repository was being prepared."""


def scoped_execution_directory(project_root, subdirectory):
    root=Path(project_root).resolve(strict=True)
    if (not isinstance(subdirectory,str) or subdirectory in ('','.','..')
            or len(subdirectory)>512 or any(c in subdirectory for c in '/\\:\x00')
            or any(ord(c)<32 for c in subdirectory)):
        raise WorkspaceError('执行写入范围必须是一个明确的项目子目录')
    target=root/subdirectory
    if target.is_symlink() or (hasattr(target,'is_junction') and target.is_junction()):
        raise WorkspaceError('执行写入范围不能经过目录链接')
    try:
        target.mkdir(exist_ok=True)
        if target.resolve(strict=True)!=target or not target.is_dir():
            raise WorkspaceError('执行写入范围已变化')
    except OSError as exc:
        raise WorkspaceError('无法建立受限执行子目录') from exc
    return target


_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,180}$")
_SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]+")
def _local_directory_protected_roots() -> tuple[Path, ...]:
    if os.name == "nt":
        drive = os.environ.get("SystemDrive", "C:").rstrip("\\/")
        return tuple(Path(drive + suffix) for suffix in (
            "\\Users", "\\ProgramData", "\\Program Files", "\\Program Files (x86)",
            "\\Windows",
        ))
    return tuple(Path(value) for value in (
        "/", "/Users", "/Users/Shared", "/home", "/root", "/var", "/etc", "/tmp",
        "/usr", "/opt",
    ))


def validate_local_directory(path: str) -> Path:
    """Resolve and validate a directory on this executor, never on the API host."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("本地目录路径不能为空")
    raw = Path(path.strip()).expanduser()
    if not raw.is_absolute():
        raise ValueError("本地目录路径必须是绝对路径")
    cleaned = Path(os.path.abspath(raw))
    home = Path.home().resolve()
    protected = set(_local_directory_protected_roots())
    protected.add(Path.home())
    drive_root = bool(cleaned.anchor and cleaned == Path(cleaned.anchor))
    if drive_root or cleaned in protected or cleaned == home:
        raise ValueError(f"本地目录不能选择受保护的系统或用户根目录：{cleaned}")
    try:
        real = cleaned.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"本地目录不存在或无法解析：{cleaned}") from exc
    real_drive_root = bool(real.anchor and real == Path(real.anchor))
    if real_drive_root or real in protected or real == home:
        raise ValueError(f"本地目录符号链接指向受保护的系统或用户根目录：{real}")
    if not real.is_dir():
        raise ValueError("本地目录路径不是目录")
    try:
        with os.scandir(real):
            pass
        with tempfile.NamedTemporaryFile(prefix=".agentflow-rwcheck-", dir=real, delete=True):
            pass
    except OSError as exc:
        raise ValueError(f"执行器对本地目录没有读写权限：{real}") from exc
    return real


def create_file_in_local_directory(directory: str, relative_path: str, content: str) -> dict:
    """Create one UTF-8 project file without following links or overwriting data."""
    root = validate_local_directory(directory)
    if (not isinstance(relative_path, str) or not relative_path or len(relative_path) > 512
            or relative_path.startswith(("/", "\\\\")) or "\\\\" in relative_path
            or any(ord(char) < 32 for char in relative_path)):
        raise WorkspaceError("文件路径必须是项目目录内的相对路径")
    parts = relative_path.split("/")
    if any(part in ("", ".", "..") or ":" in part for part in parts):
        raise WorkspaceError("文件路径包含无效目录段")
    if not isinstance(content, str) or not content or len(content) > 30000 or "\x00" in content:
        raise WorkspaceError("文件内容为空、过长或包含 NUL 字符")
    try:
        encoded = content.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise WorkspaceError("文件内容不是有效 UTF-8 文本") from exc
    if len(encoded) > 120000:
        raise WorkspaceError("文件内容超过 120 KB")

    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        parent = root
        for segment in parts[:-1]:
            parent = parent / segment
            if not parent.exists():
                parent.mkdir(mode=0o755)
            if parent.is_symlink() or not parent.is_dir():
                raise WorkspaceError("文件父目录不存在或包含符号链接")
        target = parent / parts[-1]
        if target.is_symlink():
            raise WorkspaceError("拒绝写入符号链接")
        if target.exists():
            if target.is_file() and target.read_bytes() == encoded:
                return {"path": "/".join(parts), "bytes": len(encoded),
                        "sha256": hashlib.sha256(encoded).hexdigest(), "already_exists": True}
            raise WorkspaceError("文件已存在且内容不同，拒绝覆盖")
        try:
            with target.open("xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError as exc:
            raise WorkspaceError("文件已存在，拒绝覆盖") from exc
        return {"path": "/".join(parts), "bytes": len(encoded),
                "sha256": hashlib.sha256(encoded).hexdigest()}

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_NOFOLLOW
    root_fd = os.open(root, flags)
    parent_fd = root_fd
    opened_fds = []
    try:
        for segment in parts[:-1]:
            try:
                child_fd = os.open(segment, flags, dir_fd=parent_fd)
            except FileNotFoundError:
                try:
                    os.mkdir(segment, 0o755, dir_fd=parent_fd)
                    child_fd = os.open(segment, flags, dir_fd=parent_fd)
                except OSError as exc:
                    raise WorkspaceError("文件父目录创建失败或包含符号链接") from exc
            except (NotADirectoryError, OSError) as exc:
                raise WorkspaceError("文件父目录不存在或包含符号链接") from exc
            opened_fds.append(child_fd)
            parent_fd = child_fd
        file_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            file_fd = os.open(parts[-1], file_flags, 0o644, dir_fd=parent_fd)
        except FileExistsError as exc:
            try:
                existing_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW
                                      | getattr(os, "O_NONBLOCK", 0), dir_fd=parent_fd)
            except OSError:
                raise WorkspaceError("文件已存在，拒绝覆盖") from exc
            try:
                existing_stat = os.fstat(existing_fd)
                existing = os.read(existing_fd, MAX_FILE_BYTES + 1)
                if (stat.S_ISREG(existing_stat.st_mode) and len(existing) <= MAX_FILE_BYTES
                        and existing == encoded):
                    return {"path": "/".join(parts), "bytes": len(encoded),
                            "sha256": hashlib.sha256(encoded).hexdigest(), "already_exists": True}
            finally:
                os.close(existing_fd)
            raise WorkspaceError("文件已存在且内容不同，拒绝覆盖") from exc
        try:
            view = memoryview(encoded)
            while view:
                written = os.write(file_fd, view)
                if written <= 0:
                    raise WorkspaceError("文件写入未完成")
                view = view[written:]
            os.fsync(file_fd)
        except Exception:
            try:
                os.unlink(parts[-1], dir_fd=parent_fd)
            except OSError:
                pass
            raise
        finally:
            os.close(file_fd)
    finally:
        for fd in reversed(opened_fds):
            os.close(fd)
        os.close(root_fd)
    return {"path": "/".join(parts), "bytes": len(encoded),
            "sha256": hashlib.sha256(encoded).hexdigest()}


class LocalDirectoryLock:
    """Cross-process lock keyed by canonical local-directory path."""

    def __init__(self, directory: Path, lock_root: Path):
        self.directory = Path(directory).resolve(strict=True)
        self.lock_root = ensure_workspace_root(lock_root) / ".local-directory-locks"
        self.key = hashlib.sha256(os.fsencode(os.path.normcase(str(self.directory)))).hexdigest()
        self._handle = None

    def try_acquire(self) -> bool:
        if self._handle is not None:
            return True
        self.lock_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        # A canonical-path registry prevents a parent directory and its child
        # from acquiring different lock keys. Probe OS locks, never PID/TTL.
        with _repo_lock(self.lock_root / 'registry.guard'):
            mine = os.path.normcase(str(self.directory))
            for manifest in self.lock_root.glob('*.scope.json'):
                if manifest.name == self.key + '.scope.json':
                    continue
                try:
                    if manifest.stat().st_size > 8192:
                        return False
                    other = json.loads(manifest.read_text(encoding='utf-8'))['directory']
                    normalized = os.path.normcase(other)
                    try:
                        overlap = os.path.commonpath([mine, normalized]) in (mine, normalized)
                    except ValueError:
                        overlap = False
                    if not overlap:
                        continue
                    probe = object.__new__(LocalDirectoryLock)
                    probe.lock_root, probe.key, probe._handle = self.lock_root, manifest.name[:-11], None
                    if not probe._try_acquire_exact():
                        return False
                    probe.release()
                    manifest.unlink(missing_ok=True)
                except (OSError, ValueError, KeyError, TypeError):
                    return False
            if not self._try_acquire_exact():
                return False
            try:
                target = self.lock_root / (self.key + '.scope.json')
                temporary = self.lock_root / (self.key + '.scope.tmp')
                temporary.write_text(json.dumps({'directory':str(self.directory)}), encoding='utf-8')
                os.replace(temporary, target)
            except Exception:
                self.release()
                raise
            return True

    def _try_acquire_exact(self) -> bool:
        if self._handle is not None:
            return True
        self.lock_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.lock_root / f"{self.key}.lock"
        handle = path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    handle.close()
                    return False
            else:
                import fcntl
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    handle.close()
                    return False
            self._handle = handle
            return True
        except Exception:
            handle.close()
            raise

    def inherited_fds(self):
        return (self._handle.fileno(),) if self._handle is not None else ()

    def release(self) -> None:
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


class TaskWorkspaceLock:
    """Prevent a stale executor process and its retry sharing one task branch."""

    def __init__(self, root, *, resource_id: int, task_id: int):
        self.workspace_root = ensure_workspace_root(root)
        self.root = self.workspace_root / ".task-workspace-locks"
        self._resource_id = int(resource_id)
        self._task_id = int(task_id)
        key = hashlib.sha256(f"{self._resource_id}:{self._task_id}".encode()).hexdigest()
        self.path = self.root / f"{key}.lock"
        self._handle = None

    def try_acquire(self) -> bool:
        if self._handle is not None:
            return True
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    handle.close()
                    return False
            else:
                import fcntl
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    handle.close()
                    return False
            self._handle = handle
            return True
        except Exception:
            handle.close()
            raise

    def inherited_fds(self) -> tuple[int, ...]:
        if os.name != "nt" and self._handle is not None:
            return (self._handle.fileno(),)
        return ()

    def touch_manifest(self) -> None:
        touch_workspace_manifest(self.root.parent, self._resource_id, self._task_id)

    def release(self) -> None:
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


class TaskWorkspaceLockGroup:
    """Acquire all project worktree locks in stable resource order."""

    def __init__(self, root, *, resource_ids, task_id: int):
        unique_ids = sorted({int(resource_id) for resource_id in resource_ids})
        self.locks = [TaskWorkspaceLock(root, resource_id=resource_id, task_id=task_id)
                      for resource_id in unique_ids]

    def try_acquire(self) -> bool:
        acquired = []
        for lock in self.locks:
            if not lock.try_acquire():
                for held in reversed(acquired):
                    held.release()
                return False
            acquired.append(lock)
        return True

    def inherited_fds(self) -> tuple[int, ...]:
        return tuple(fd for lock in self.locks for fd in lock.inherited_fds())

    def touch_manifest(self) -> None:
        for lock in self.locks:
            lock.touch_manifest()

    def release(self) -> None:
        for lock in reversed(self.locks):
            lock.release()


def _public_host(host: str, port: int, resolver=socket.getaddrinfo) -> None:
    try:
        try:
            records = resolver(host, port, type=socket.SOCK_STREAM)
        except TypeError:  # injectable test resolvers may expose only host/port
            records = resolver(host, port)
    except OSError as exc:
        raise ValueError("无法解析 Git 仓库主机") from exc
    addresses = {record[4][0] for record in records}
    if not addresses:
        raise ValueError("Git 仓库主机没有可用地址")
    for raw in addresses:
        try:
            address = ipaddress.ip_address(raw.split("%", 1)[0])
        except ValueError as exc:
            raise ValueError("Git 仓库主机地址无效") from exc
        if not address.is_global:
            raise ValueError("Git 仓库不能指向本机或私有网络地址")


def validate_repository_url(url: str, *, resolver=socket.getaddrinfo,
                            allowed_hosts=None) -> str:
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("Git 仓库地址无效")
    value = url.strip()
    if value.startswith("git@"):
        match = re.fullmatch(r"git@([A-Za-z0-9.-]+):([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?", value)
        if not match:
            raise ValueError("仅支持公开 Git 仓库 SSH 地址")
        host = match.group(1).lower()
        if host not in (allowed_hosts or {"github.com", "gitlab.com", "bitbucket.org"}):
            raise ValueError("Git 仓库主机不在允许列表中")
        _public_host(host, 22, resolver)
        return value
    parsed = urlsplit(value)
    allowed = allowed_hosts or {"github.com", "gitlab.com", "bitbucket.org"}
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.port not in (None, 443)
            or parsed.hostname.lower() not in allowed
            or not re.fullmatch(r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?/?", parsed.path)):
        raise ValueError("仅支持 GitHub、GitLab 或 Bitbucket 的 HTTPS 仓库地址")
    _public_host(parsed.hostname.lower(), 443, resolver)
    return value


def validate_ref(ref: str) -> str:
    value = (ref or "").strip()
    if (not value or not _SAFE_REF.fullmatch(value) or value.startswith("-")
            or value.endswith((".", ".lock", "/")) or ".." in value
            or "//" in value or "@{" in value or "\\" in value):
        raise ValueError("Git 分支或标签名无效")
    return value


def ensure_workspace_root(root) -> Path:
    path = Path(root).expanduser()
    if path.exists() and path.is_symlink():
        raise ValueError("执行工作区根目录不能是符号链接")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    resolved = path.resolve(strict=True)
    if not resolved.is_dir():
        raise ValueError("执行工作区根目录无效")
    try:
        os.chmod(resolved, 0o700)
    except OSError:
        pass
    return resolved


_CREDENTIAL_HELPER_KEY = re.compile(r"^credential(?:\..+)?\.helper$", re.IGNORECASE)


def git_environment(env=None) -> dict[str, str]:
    """Isolate Git config while retaining only the executor's credential helpers."""
    probe_env = dict(os.environ)
    if env:
        probe_env.update(env)
    probe_env["GIT_CONFIG_NOSYSTEM"] = "1"
    probe = subprocess.run(
        ["git", "config", "--global", "--null", "--get-regexp",
         r"^credential(\..*)?\.helper$"],
        env=probe_env, capture_output=True, text=False, check=False,
    )
    if probe.returncode not in (0, 1):
        raise WorkspaceError("无法读取执行器的 Git 凭据助手配置")
    helpers: list[tuple[str, str]] = []
    for record in probe.stdout.split(b"\0"):
        if not record:
            continue
        key, separator, value = record.partition(b"\n")
        key_text, value_text = key.decode("utf-8", "replace"), value.decode("utf-8", "replace")
        if separator and _CREDENTIAL_HELPER_KEY.fullmatch(key_text):
            helpers.append((key_text, value_text))

    process_env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="https:ssh")
    if env:
        process_env.update(env)
    if helpers:
        try:
            count = int(process_env.get("GIT_CONFIG_COUNT", "0"))
        except ValueError as exc:
            raise WorkspaceError("执行器 Git 配置计数无效") from exc
        for offset, (key, value) in enumerate(helpers):
            index = count + offset
            process_env[f"GIT_CONFIG_KEY_{index}"] = key
            process_env[f"GIT_CONFIG_VALUE_{index}"] = value
        process_env["GIT_CONFIG_COUNT"] = str(count + len(helpers))
    return process_env


def _git(args, *, cwd=None, env=None, timeout=120, on_progress=None,
         progress_interval=5.0):
    process_env = git_environment(env)
    command = ["git", *args]
    options = {"cwd": cwd, "env": process_env, "stdout": subprocess.PIPE,
               "stderr": subprocess.PIPE, "text": True}
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        options["start_new_session"] = True
    proc = subprocess.Popen(command, **options)
    deadline = time.monotonic() + timeout
    last_progress = time.monotonic()
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                stdout, stderr = proc.communicate(timeout=min(1.0, remaining))
                break
            except subprocess.TimeoutExpired:
                now = time.monotonic()
                if on_progress is not None and now - last_progress >= max(0.01, progress_interval):
                    last_progress = now
                    if on_progress() is False:
                        raise WorkspaceCancelled("运行在仓库准备期间被停止")
    except BaseException:
        if proc.poll() is None:
            try:
                if os.name == "nt":
                    proc.terminate()
                else:
                    import signal
                    os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.communicate(timeout=0.5)
            except subprocess.TimeoutExpired:
                try:
                    if os.name == "nt":
                        proc.kill()
                    else:
                        import signal
                        os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.communicate()
        raise
    if proc.returncode:
        message = (stderr or stdout or "git 操作失败").strip()
        raise WorkspaceError(message[-1500:])
    return stdout.strip()


@contextmanager
def _repo_lock(lock_path: Path):
    """Serialize bare-cache fetch/worktree registration across daemon processes."""
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with lock_path.open("a+b") as handle:
        try:
            import fcntl
        except ImportError:  # Windows DSh hosts
            fcntl = None
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        else:
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def prepare_workspace(resource: dict, task: dict, run_id: str, root, *,
                      resolver=socket.getaddrinfo, git=_git, resume: dict | None = None,
                      worktree_parent=None, checkout_name=None, branch_suffix="",
                      on_progress=None) -> dict:
    if on_progress is not None and git is _git:
        raw_git = git

        def git(args, **kwargs):
            return raw_git(args, on_progress=on_progress, **kwargs)

    if isinstance(resource, dict) and resource.get("type") == "local_directory":
        mode = resource.get("execution_mode") or "in_place"
        directory = validate_local_directory(resource.get("url", ""))
        if mode == "in_place":
            return {"path": str(directory), "mode": "in_place",
                    "resource_id": resource.get("id"), "execution_mode": mode}
        if mode != "worktree":
            raise WorkspaceError(f"不支持本地目录执行模式：{mode}")
        return prepare_local_worktree(resource, task, run_id, root,
                                      source=directory, git=git, resume=resume,
                                      worktree_parent=worktree_parent, checkout_name=checkout_name,
                                      branch_suffix=branch_suffix)
    if not isinstance(resource, dict) or resource.get("type") != "github_repo":
        raise WorkspaceError("项目没有可用的 Git 仓库映射")
    url = validate_repository_url(resource.get("url", ""), resolver=resolver)
    ref = validate_ref(resource.get("ref") or resource.get("default_branch_hint") or "main")
    base = ensure_workspace_root(root)
    repos = base / ".repos"
    if repos.is_symlink():
        raise ValueError("仓库缓存目录不能是符号链接")
    repos.mkdir(mode=0o700, exist_ok=True)
    cache_key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    bare_repo = repos / f"{cache_key}.git"
    task_id = int(task["id"])
    safe_run = _SAFE_ID.sub("-", str(run_id))[:80].strip(".-") or "run"
    while ".." in safe_run:
        safe_run = safe_run.replace("..", ".-")
    if safe_run.endswith(".lock"):
        safe_run += "-run"
    checkout_parent = ensure_workspace_root(worktree_parent) if worktree_parent else base
    checkout = checkout_parent / (checkout_name or f"task-{task_id}-{safe_run}{branch_suffix}")
    if checkout.exists() or checkout.is_symlink():
        raise WorkspaceError("该运行的隔离工作区已存在")
    checkout.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    branch = f"agentflow/task-{task_id}-{safe_run}{branch_suffix}"[:240]
    resume_commit = None
    resume_base = None
    if resume:
        branch = validate_ref(resume.get("branch", ""))
        resume_commit = str(resume.get("commit") or "")
        resume_base = str(resume.get("base_commit") or "")
        if not re.fullmatch(r"[0-9a-fA-F]{40,64}", resume_commit):
            raise ValueError("续跑提交标识无效")
        if not re.fullmatch(r"[0-9a-fA-F]{40,64}", resume_base):
            resume_base = resume_commit
    with _repo_lock(repos / f"{cache_key}.lock"):
        try:
            if bare_repo.is_symlink():
                raise WorkspaceError("仓库缓存不能是符号链接")
            if not bare_repo.exists():
                staging = repos / f".{cache_key}.{safe_run}.staging.git"
                if staging.exists():
                    import shutil
                    shutil.rmtree(staging)
                git(["-c", "protocol.file.allow=never", "clone", "--bare", "--no-tags",
                     "--", url, str(staging)])
                try:
                    staging.rename(bare_repo)
                except FileExistsError:  # another process initialized it before the lock
                    import shutil
                    shutil.rmtree(staging, ignore_errors=True)
            is_bare = git(["--git-dir", str(bare_repo), "rev-parse", "--is-bare-repository"])
            remote = git(["--git-dir", str(bare_repo), "config", "--get", "remote.origin.url"])
            if is_bare != "true" or remote != url:
                raise WorkspaceError("仓库缓存元数据与项目资源不匹配")
            git(["-c", "protocol.file.allow=never", "--git-dir", str(bare_repo),
                 "fetch", "--no-tags", "origin", ref])
            if resume_commit:
                actual = git(["--git-dir", str(bare_repo), "rev-parse", "--verify",
                              f"refs/heads/{branch}"])
                if actual != resume_commit:
                    try:
                        git(["--git-dir", str(bare_repo), "merge-base", "--is-ancestor",
                             resume_commit, actual])
                    except WorkspaceError as exc:
                        raise WorkspaceError("续跑分支已变化，拒绝覆盖其他执行结果") from exc
                    # The executor may have committed the worktree immediately
                    # before crashing, before its final checkpoint reached the API.
                    resume_commit = actual
                base_commit = resume_base
                existing_worktree = _registered_worktree(bare_repo, branch, git=git)
                if existing_worktree is not None and existing_worktree.exists():
                    try:
                        checkout = existing_worktree.resolve(strict=True)
                        checkout.relative_to(base)
                    except (OSError, ValueError) as exc:
                        raise WorkspaceError(
                            "续跑分支的工作区不在执行器管理目录中，拒绝继续"
                        ) from exc
                else:
                    if existing_worktree is not None:
                        git(["--git-dir", str(bare_repo), "worktree", "prune"])
                    git(["-c", "core.hooksPath=/dev/null", "--git-dir", str(bare_repo),
                         "worktree", "add", str(checkout), branch])
            else:
                base_commit = git(["--git-dir", str(bare_repo), "rev-parse", "FETCH_HEAD"])
                git(["-c", "core.hooksPath=/dev/null", "--git-dir", str(bare_repo),
                     "worktree", "add", "-b", branch, str(checkout), base_commit])
        except Exception:
            if checkout.is_dir() and not checkout.is_symlink():
                import shutil
                shutil.rmtree(checkout, ignore_errors=True)
            raise
    return register_workspace({"path": str(checkout), "mode": "worktree",
            "branch": branch, "commit": resume_commit or base_commit,
            "base_commit": base_commit,
            "bare_repo": str(bare_repo),
            "resource_id": resource.get("id"), "ref": ref}, base, task_id=task_id)


def prepare_workspaces(resources: list[dict], task: dict, run_id: str, root, *,
                       resolver=socket.getaddrinfo, git=_git, resume=None,
                       on_progress=None):
    """Prepare one checkout or an umbrella containing all project worktrees."""
    if not resources:
        return None
    if len(resources) == 1:
        resource = resources[0]
        return prepare_workspace(resource, task, run_id, root, resolver=resolver, git=git,
                                 resume=resume, on_progress=on_progress)
    if any(not isinstance(resource, dict) or not (
            resource.get("type") == "github_repo"
            or (resource.get("type") == "local_directory"
                and resource.get("execution_mode") == "worktree"))
           for resource in resources):
        raise WorkspaceError("多个项目代码资源必须全部使用 worktree 模式")
    ids = [resource.get("id") for resource in resources]
    if any(type(resource_id) is not int or resource_id <= 0 for resource_id in ids) or len(set(ids)) != len(ids):
        raise WorkspaceError("多个项目代码资源必须具有唯一有效的资源编号")
    base = ensure_workspace_root(root)
    task_id = int(task["id"])
    safe_run = _SAFE_ID.sub("-", str(run_id))[:80].strip(".-") or "run"
    while ".." in safe_run:
        safe_run = safe_run.replace("..", ".-")
    if safe_run.endswith(".lock"):
        safe_run += "-run"
    container = base / f"task-{task_id}-{safe_run}-multi"
    container.mkdir(mode=0o700)
    prepared = []
    resume_map = resume if isinstance(resume, dict) else {}
    try:
        for resource in sorted(resources, key=lambda item: int(item["id"])):
            resource_id = int(resource["id"])
            if resource.get("type") == "local_directory" and resource.get("execution_mode") != "worktree":
                raise WorkspaceError("多个项目代码资源暂不支持原地执行")
            slot = container / f"repo-{resource_id}"
            workspace = prepare_workspace(
                resource, task, run_id, base, resolver=resolver, git=git,
                resume=resume_map.get(str(resource_id), resume_map.get(resource_id)),
                worktree_parent=container, checkout_name=f"repo-{resource_id}",
                branch_suffix=f"-resource-{resource_id}",
                on_progress=on_progress,
            )
            workspace["diff_prefix"] = f"repo-{resource_id}/"
            prepared.append(workspace)
    except Exception:
        for workspace in reversed(prepared):
            try:
                remove_workspace(workspace, git=git)
            except Exception:
                pass
        try:
            container.rmdir()
        except OSError:
            pass
        raise
    return {"path": str(container), "mode": "multi_worktree", "workspaces": prepared}


_MAX_LOCAL_SNAPSHOT_FILES = 2000
_MAX_LOCAL_SNAPSHOT_BYTES = 200 * 1024 * 1024


def _git_snapshot(source: Path, root: Path, *, git=_git) -> str:
    """Capture the checkout's visible (non-ignored) state using a private index.

    Git's real index, branch and working files are never changed. The returned
    commit is an immutable snapshot rooted at the checkout's current HEAD.
    """
    try:
        inside = git(["rev-parse", "--is-inside-work-tree"], cwd=source)
    except WorkspaceError as exc:
        raise WorkspaceError("本地目录必须是至少有一个提交的 Git 工作区") from exc
    if inside != "true":
        raise WorkspaceError("本地目录必须是 Git 工作区")
    try:
        head = git(["rev-parse", "--verify", "HEAD^{commit}"], cwd=source)
    except WorkspaceError as exc:
        raise WorkspaceError("本地 Git 仓库尚无提交，worktree 模式要求至少一个提交") from exc
    if git(["rev-parse", "--show-toplevel"], cwd=source) != str(source):
        raise WorkspaceError("本地目录必须是 Git 仓库根目录")
    if git(["ls-files", "-u", "-z"], cwd=source):
        raise WorkspaceError("本地 Git 仓库存在未解决的合并冲突，请先处理后再运行")

    untracked = [name for name in git(
        ["ls-files", "--others", "--exclude-standard", "-z"], cwd=source
    ).split("\0") if name]
    if len(untracked) > _MAX_LOCAL_SNAPSHOT_FILES:
        raise WorkspaceError(f"未跟踪文件超过 {_MAX_LOCAL_SNAPSHOT_FILES} 个，拒绝创建 worktree")
    total_bytes = 0
    for name in untracked:
        path = source / name
        try:
            total_bytes += path.lstat().st_size
        except OSError as exc:
            raise WorkspaceError("读取本地未跟踪文件状态失败") from exc
        if total_bytes > _MAX_LOCAL_SNAPSHOT_BYTES:
            raise WorkspaceError("未跟踪文件超过 200 MiB，拒绝创建 worktree")

    index_path = root / f".snapshot-index-{uuid.uuid4().hex}"
    env = {"GIT_INDEX_FILE": str(index_path)}
    try:
        git(["read-tree", head], cwd=source, env=env)
        git(["-c", "core.hooksPath=/dev/null", "add", "-A", "--", "."], cwd=source, env=env)
        tree = git(["write-tree"], cwd=source, env=env)
        head_tree = git(["rev-parse", f"{head}^{{tree}}"], cwd=source)
        if tree == head_tree:
            return head
        head_date = git(["show", "-s", "--format=%cI", head], cwd=source)
        env.update({"GIT_AUTHOR_DATE": head_date, "GIT_COMMITTER_DATE": head_date})
        commit = git([
            "-c", "user.name=AgentFlow", "-c", "user.email=agentflow@localhost",
            "-c", "commit.gpgSign=false", "commit-tree", tree, "-p", head,
            "-m", "AgentFlow local checkout snapshot",
        ], cwd=source, env={**env, "GIT_AUTHOR_NAME": "AgentFlow",
                            "GIT_AUTHOR_EMAIL": "agentflow@localhost",
                            "GIT_COMMITTER_NAME": "AgentFlow",
                            "GIT_COMMITTER_EMAIL": "agentflow@localhost"})
        return commit
    finally:
        try:
            index_path.unlink()
        except FileNotFoundError:
            pass


def _registered_worktree(source: Path, branch: str, *, git=_git) -> Path | None:
    rows = git(["worktree", "list", "--porcelain"], cwd=source).split("\n\n")
    for row in rows:
        path = None
        ref = None
        for line in row.splitlines():
            if line.startswith("worktree "):
                path = line[len("worktree "):]
            elif line.startswith("branch "):
                ref = line[len("branch "):]
        if ref == f"refs/heads/{branch}" and path:
            return Path(path)
    return None


def _manifest_path(root, resource_id: int, task_id: int) -> Path:
    key = hashlib.sha256(f"{int(resource_id)}:{int(task_id)}".encode()).hexdigest()
    return ensure_workspace_root(root) / ".workspace-manifests" / f"{key}.json"


def _write_manifest(path: Path, value: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = path.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    os.chmod(temp, 0o600)
    os.replace(temp, path)


def register_workspace(checkout: dict, root, *, task_id: int) -> dict:
    """Persist a private recovery record for a managed worktree."""
    base = ensure_workspace_root(root)
    path = Path(checkout["path"]).resolve(strict=True)
    try:
        path.relative_to(base)
    except ValueError as exc:
        raise WorkspaceError("任务工作区不在执行器管理目录中") from exc
    resource_id = int(checkout["resource_id"])
    task_id = int(task_id)
    branch = validate_ref(checkout["branch"])
    if not branch.startswith(f"agentflow/task-{task_id}-"):
        raise WorkspaceError("任务工作区分支与任务不匹配")
    manifest = _manifest_path(base, resource_id, task_id)
    common_git_dir = Path(checkout["bare_repo"]).resolve(strict=True)
    value = {"resource_id": resource_id, "task_id": task_id, "path": str(path),
             "bare_repo": str(common_git_dir), "branch": branch,
             "base_commit": str(checkout["base_commit"]), "updated_at": time.time()}
    _write_manifest(manifest, value)
    return {**checkout, "manifest_path": str(manifest)}


def touch_workspace_manifest(root, resource_id: int, task_id: int) -> bool:
    path = _manifest_path(root, resource_id, task_id)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if (value.get("resource_id") != int(resource_id)
                or value.get("task_id") != int(task_id)):
            return False
        value["updated_at"] = time.time()
        _write_manifest(path, value)
        return True
    except (OSError, ValueError, TypeError):
        return False


def gc_stale_workspaces(root, *, older_than_seconds=30 * 24 * 3600,
                        now=None, git=_git) -> dict[str, int]:
    """Commit and detach old unlocked worktrees, retaining their task branches."""
    base = ensure_workspace_root(root)
    directory = base / ".workspace-manifests"
    if directory.is_symlink() or not directory.is_dir():
        return {"scanned": 0, "removed": 0, "skipped": 0, "errors": 0}
    now = time.time() if now is None else float(now)
    result = {"scanned": 0, "removed": 0, "skipped": 0, "errors": 0}
    for manifest in directory.glob("*.json"):
        result["scanned"] += 1
        try:
            record = json.loads(manifest.read_text(encoding="utf-8"))
            resource_id, task_id = int(record["resource_id"]), int(record["task_id"])
            if manifest.resolve(strict=True) != _manifest_path(base, resource_id, task_id).resolve(strict=True):
                raise WorkspaceError("工作区登记文件名不匹配")
            if now - float(record["updated_at"]) < older_than_seconds:
                result["skipped"] += 1
                continue
            lock = TaskWorkspaceLock(base, resource_id=resource_id, task_id=task_id)
            if not lock.try_acquire():
                result["skipped"] += 1
                continue
            try:
                # Re-read after locking so a racing heartbeat protects live work.
                record = json.loads(manifest.read_text(encoding="utf-8"))
                if now - float(record["updated_at"]) < older_than_seconds:
                    result["skipped"] += 1
                    continue
                path = Path(record["path"]).resolve(strict=True)
                path.relative_to(base)
                if path.is_symlink() or not path.is_dir() or not (path / ".git").exists():
                    raise WorkspaceError("工作区路径无效")
                branch = validate_ref(record["branch"])
                if not branch.startswith(f"agentflow/task-{task_id}-"):
                    raise WorkspaceError("工作区分支与任务不匹配")
                actual_git_dir = Path(git(["rev-parse", "--git-common-dir"], cwd=path))
                if not actual_git_dir.is_absolute():
                    actual_git_dir = (path / actual_git_dir).resolve(strict=True)
                else:
                    actual_git_dir = actual_git_dir.resolve(strict=True)
                expected_git_dir = Path(record["bare_repo"]).resolve(strict=True)
                if actual_git_dir != expected_git_dir:
                    raise WorkspaceError("工作区 Git 元数据与登记信息不匹配")
                registered = _registered_worktree(actual_git_dir, branch, git=git)
                if registered is None or registered.resolve(strict=True) != path:
                    raise WorkspaceError("Git 未登记此任务工作区")
                collect_changes({"path": str(path), "branch": branch,
                                 "base_commit": record["base_commit"]}, git=git)
                remove_workspace({"path": str(path), "bare_repo": str(actual_git_dir),
                                  "manifest_path": str(manifest)}, git=git)
                result["removed"] += 1
            finally:
                lock.release()
        except Exception:
            result["errors"] += 1
    return result


def prepare_local_worktree(resource: dict, task: dict, run_id: str, root, *,
                           source: Path | None = None, git=_git,
                           resume: dict | None = None,
                           worktree_parent=None, checkout_name=None, branch_suffix="") -> dict:
    """Create an isolated worktree from the user's current local checkout.

    The source index/branch/worktree are read-only. AgentFlow branches and
    worktree registrations live in the repository's shared Git metadata.
    """
    source = source or validate_local_directory(resource.get("url", ""))
    source = Path(source).resolve(strict=True)
    base = ensure_workspace_root(root)
    if base == source or source in base.parents:
        raise WorkspaceError("执行工作区根目录不能放在本地仓库内部")
    task_id = int(task["id"])
    resource_id = int(resource["id"])
    safe_run = _SAFE_ID.sub("-", str(run_id))[:80].strip(".-") or "run"
    while ".." in safe_run:
        safe_run = safe_run.replace("..", ".-")
    if safe_run.endswith(".lock"):
        safe_run += "-run"
    checkout_parent = ensure_workspace_root(worktree_parent) if worktree_parent else base
    checkout = checkout_parent / (checkout_name or f"local-task-{task_id}-{safe_run}{branch_suffix}")
    if checkout.exists() or checkout.is_symlink():
        raise WorkspaceError("该运行的本地 Git 工作区已存在")
    branch = f"agentflow/task-{task_id}-{safe_run}{branch_suffix}"[:240]
    common_git_dir = Path(git(["rev-parse", "--git-common-dir"], cwd=source))
    if not common_git_dir.is_absolute():
        common_git_dir = (source / common_git_dir).resolve(strict=True)
    else:
        common_git_dir = common_git_dir.resolve(strict=True)
    if git(["rev-parse", "--is-inside-work-tree"], cwd=source) != "true":
        raise WorkspaceError("本地目录不是 Git 工作区")

    with _repo_lock(common_git_dir / "agentflow-worktree.lock"):
        snapshot = _git_snapshot(source, base, git=git)
        snapshot_ref = f"refs/agentflow/local-state/{resource_id}/{task_id}"
        source_snapshot = snapshot
        base_commit = snapshot
        if resume:
            branch = validate_ref(resume.get("branch", ""))
            if not branch.startswith(f"agentflow/task-{task_id}-"):
                raise WorkspaceError("续跑分支不属于该任务，拒绝继续")
            resume_commit = str(resume.get("commit") or "")
            base_commit = str(resume.get("base_commit") or "")
            if not re.fullmatch(r"[0-9a-fA-F]{40,64}", resume_commit):
                raise WorkspaceError("续跑提交标识无效")
            if not re.fullmatch(r"[0-9a-fA-F]{40,64}", base_commit):
                raise WorkspaceError("续跑基线提交标识无效")
            actual = git(["rev-parse", "--verify", f"refs/heads/{branch}"], cwd=source)
            if actual != resume_commit:
                try:
                    git(["merge-base", "--is-ancestor", resume_commit, actual], cwd=source)
                except WorkspaceError as exc:
                    raise WorkspaceError("续跑分支已变化，拒绝覆盖其他执行结果") from exc
                resume_commit = actual
            previous_source = str(resume.get("source_commit") or "")
            if not re.fullmatch(r"[0-9a-fA-F]{40,64}", previous_source):
                try:
                    previous_source = git(["rev-parse", "--verify", snapshot_ref], cwd=source)
                except WorkspaceError:
                    previous_source = ""
            sync_commit = snapshot
            if previous_source:
                previous_tree = git(["rev-parse", f"{previous_source}^{{tree}}"], cwd=source)
                current_tree = git(["rev-parse", f"{snapshot}^{{tree}}"], cwd=source)
                if previous_tree == current_tree:
                    sync_commit = previous_source
                else:
                    source_date = git(["show", "-s", "--format=%cI", previous_source], cwd=source)
                    sync_commit = git([
                        "-c", "user.name=AgentFlow", "-c", "user.email=agentflow@localhost",
                        "-c", "commit.gpgSign=false", "commit-tree", current_tree,
                        "-p", previous_source, "-m", "AgentFlow local checkout update",
                    ], cwd=source, env={"GIT_AUTHOR_NAME": "AgentFlow",
                                        "GIT_AUTHOR_EMAIL": "agentflow@localhost",
                                        "GIT_COMMITTER_NAME": "AgentFlow",
                                        "GIT_COMMITTER_EMAIL": "agentflow@localhost",
                                        "GIT_AUTHOR_DATE": source_date,
                                        "GIT_COMMITTER_DATE": source_date})
            existing_worktree = _registered_worktree(source, branch, git=git)
            reused_worktree = existing_worktree is not None
            if existing_worktree is not None:
                try:
                    checkout = existing_worktree.resolve(strict=True)
                    checkout.relative_to(base)
                except (OSError, ValueError) as exc:
                    raise WorkspaceError("续跑分支的工作区不在执行器管理目录中，拒绝继续") from exc
            else:
                git(["-c", "core.hooksPath=/dev/null", "worktree", "add", str(checkout), branch], cwd=source)
            try:
                _reject_worktree_links_into_source(checkout, source)
                try:
                    merge_head = git(["rev-parse", "--verify", "MERGE_HEAD"], cwd=checkout)
                except WorkspaceError:
                    merge_head = ""
                if merge_head:
                    unresolved = git(["diff", "--name-only", "--diff-filter=U"], cwd=checkout)
                    if unresolved:
                        raise WorkspaceError(
                            f"續跑工作區仍有未解決衝突，已保留：{branch}"
                        )
                    git(["add", "--all", "--", "."], cwd=checkout)
                    git(["-c", "user.name=AgentFlow", "-c", "user.email=agentflow@localhost",
                         "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null",
                         "commit", "--no-verify", "-m", "Resolve local checkout update"], cwd=checkout)
                if previous_source and sync_commit != previous_source:
                    # Merge the latest user checkout state on top of the prior
                    # agent turn. A conflict is kept in this worktree for repair.
                    try:
                        git(["-c", "core.hooksPath=/dev/null", "merge", "--no-commit",
                             "--no-ff", "--no-edit", sync_commit], cwd=checkout)
                    except WorkspaceError as exc:
                        unresolved = git(["diff", "--name-only", "--diff-filter=U"], cwd=checkout)
                        if unresolved:
                            raise WorkspaceError(
                                f"用户本地改动与 Agent 分支冲突，工作区已保留：{branch}"
                            ) from exc
                        raise
                    if git(["diff", "--cached", "--name-only"], cwd=checkout):
                        git(["-c", "user.name=AgentFlow", "-c", "user.email=agentflow@localhost",
                             "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null",
                             "commit", "--no-verify", "-m", "Sync user checkout"], cwd=checkout)
                source_snapshot = sync_commit
                git(["update-ref", snapshot_ref, source_snapshot], cwd=source)
            except Exception:
                unresolved = False
                if checkout.exists():
                    try:
                        unresolved = bool(git(["diff", "--name-only", "--diff-filter=U"], cwd=checkout))
                    except Exception:
                        unresolved = True
                if checkout.exists() and not unresolved and not reused_worktree:
                    try:
                        git(["--git-dir", str(common_git_dir), "worktree", "remove", "--force", str(checkout)])
                    except Exception:
                        pass
                raise
        else:
            try:
                git(["rev-parse", "--verify", f"refs/heads/{branch}"], cwd=source)
            except WorkspaceError:
                pass
            else:
                raise WorkspaceError(f"任务分支已存在，拒绝复用或覆盖：{branch}")
        if not resume:
            try:
                git(["-c", "core.hooksPath=/dev/null", "worktree", "add", "-b", branch,
                     str(checkout), snapshot], cwd=source)
                _reject_worktree_links_into_source(checkout, source)
                git(["update-ref", snapshot_ref, snapshot], cwd=source)
            except Exception:
                if checkout.exists():
                    try:
                        git(["--git-dir", str(common_git_dir), "worktree", "remove", "--force", str(checkout)])
                    except Exception:
                        pass
                try:
                    git(["branch", "-D", branch], cwd=source)
                except Exception:
                    pass
                raise

    head = git(["rev-parse", "HEAD"], cwd=checkout)
    return register_workspace({"path": str(checkout), "mode": "worktree", "branch": branch,
            "commit": head,
            "base_commit": base_commit, "bare_repo": str(common_git_dir),
            "resource_id": resource_id, "source_commit": source_snapshot,
            "execution_mode": "worktree"}, base, task_id=task_id)


def _reject_worktree_links_into_source(checkout: Path, source: Path) -> None:
    """Prevent an Agent from reaching the user's source checkout through links."""
    source = source.resolve(strict=True)
    for current, dirs, files in os.walk(checkout, followlinks=False):
        for name in [*dirs, *files]:
            link = Path(current) / name
            if not link.is_symlink():
                continue
            try:
                target = link.resolve(strict=False)
            except (OSError, ValueError):
                continue
            points_into_source = target == source or source in target.parents
            exposes_source_parent = target in source.parents
            if not (points_into_source or exposes_source_parent):
                continue
            raise WorkspaceError(
                f"本地仓库包含可访问源目录的符号链接，隔离工作区已拒绝：{link.relative_to(checkout)}"
            )


def collect_changes(checkout: dict, *, max_diff_bytes=1_000_000, git=_git,
                    diff_prefix: str | None = None) -> dict:
    path = Path(checkout["path"]).resolve(strict=True)
    if path.is_symlink() or not path.is_dir() or not (path / ".git").exists():
        raise WorkspaceError("执行工作区不再是有效的 Git 检出")
    base_commit = checkout["base_commit"]
    git(["add", "-N", "--", "."], cwd=path)
    names = git(["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames",
                 "--name-only", "-z", base_commit, "--", "."], cwd=path)
    files = [name[:512] for name in names.split("\0") if name]
    diff_args = ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames"]
    normalized_diff_prefix = None
    if diff_prefix:
        prefix = re.sub(r"[^A-Za-z0-9_.-]+", "-", diff_prefix.strip("/"))
        if not prefix or prefix in (".", ".."):
            raise WorkspaceError("多仓库 diff 前缀无效")
        normalized_diff_prefix = prefix
        diff_args.extend((f"--src-prefix=a/{prefix}/", f"--dst-prefix=b/{prefix}/"))
    diff = git([*diff_args, base_commit, "--", "."], cwd=path)
    if diff:
        diff += "\n"
    encoded = diff.encode("utf-8", "replace")
    if len(encoded) > max_diff_bytes:
        raise WorkspaceError(f"代码差异超过 {max_diff_bytes} 字节限制")
    if diff:
        git(["add", "--all", "--", "."], cwd=path)
        status = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=path, check=False)
        if status.returncode != 0:
            git(["-c", "user.name=AgentFlow", "-c", "user.email=agentflow@localhost",
                 "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null",
                 "commit", "--no-verify", "-m", "AgentFlow task result"], cwd=path)
    commit = git(["rev-parse", "HEAD"], cwd=path)
    if normalized_diff_prefix:
        files = [f"{normalized_diff_prefix}/{name}" for name in files]
    return {"branch": checkout["branch"], "commit": commit,
            "resource_id": checkout.get("resource_id"),
            "diff_prefix": normalized_diff_prefix,
            "source_commit": checkout.get("source_commit"),
            "base_commit": base_commit, "changed_files": files,
            "diff": diff}


def remove_workspace(checkout: dict, *, git=_git) -> None:
    """Remove only the registered worktree after its result has been persisted."""
    bare_repo = Path(checkout["bare_repo"]).resolve(strict=True)
    path = Path(checkout["path"]).resolve(strict=True)
    if not path.is_dir() or path.is_symlink():
        raise WorkspaceError("任务工作区路径无效，保留现场供恢复")
    git(["--git-dir", str(bare_repo), "worktree", "remove", "--force", str(path)])
    git(["--git-dir", str(bare_repo), "worktree", "prune", "--expire", "now"])
    manifest = checkout.get("manifest_path")
    if manifest:
        try:
            Path(manifest).unlink()
        except FileNotFoundError:
            pass


def remove_workspaces(checkout: dict, *, git=_git) -> None:
    if checkout.get("mode") != "multi_worktree":
        if checkout.get("mode") == "worktree":
            remove_workspace(checkout, git=git)
        return
    for item in reversed(checkout.get("workspaces") or []):
        remove_workspace(item, git=git)
    container = Path(checkout["path"])
    for child in sorted(container.iterdir(), reverse=True):
        if child.is_dir() and not child.is_symlink():
            try:
                child.rmdir()
            except OSError:
                pass
    try:
        container.rmdir()
    except OSError:
        pass
