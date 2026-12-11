"""Propagate an owned workspace's EXISTING ACL, never invent access grants.

SetNamedSecurityInfo propagates inherited ACEs; older sandbox ACL writers can
leave existing descendants with an earlier run's restricted SID only. Explicit
child ACL entries and protected DACLs remain under Windows inheritance rules.
"""
import ctypes
import hashlib
from pathlib import Path
import threading
import os
import shutil
from uuid import uuid4

_seen = {}
_lock = threading.RLock()


def _copy_root_acl(source, target):
    _, dacl, descriptor = _read_acl(str(source))
    try:
        _apply_acl(str(target), dacl)
    finally:
        _free_acl(descriptor)


def rehome_workspace(directory: Path, allowed_root: Path):
    """Recover sandbox-owned files without authoring/changing one source byte.

    Copy into platform-owned entries inheriting the SAME root DACL. Verify all
    bytes and retain originals; never take ownership, reset ACLs or add grants.
    The caller must first stop hosted services and serialize project operations.
    """
    directory, allowed_root = directory.resolve(), allowed_root.resolve()
    if directory == allowed_root or not directory.is_relative_to(allowed_root):
        raise ValueError('Workspace repair outside configured project root')
    entries = list(directory.iterdir())
    for parent, dirs, files in os.walk(directory, followlinks=False):
        for name in (*dirs, *files):
            path = Path(parent) / name
            if path.is_symlink() or path.is_junction():
                raise ValueError('Workspace links are not copied or traversed')
    staging = directory.parent / ('.acl-stage-' + uuid4().hex)
    backup = directory.parent / ('.acl-backup-' + uuid4().hex)
    staging.mkdir(); backup.mkdir()
    _copy_root_acl(directory, staging)
    verified = []
    def digest(path):
        with path.open('rb') as stream:
            return hashlib.file_digest(stream, 'sha256').digest()
    def copy_file(source, destination):
        before = digest(Path(source))
        shutil.copy2(source, destination)
        if digest(Path(destination)) != before or digest(Path(source)) != before:
            raise ValueError('Workspace changed during repair; original files retained')
        verified.append((Path(source), before))
        return destination
    for entry in entries:
        if entry.is_dir():
            shutil.copytree(entry, staging / entry.name, copy_function=copy_file)
        else:
            copy_file(entry, staging / entry.name)
    # Catch concurrent edits during the copy before switching any entry.
    if any(digest(path) != expected for path, expected in verified):
        raise ValueError('Workspace changed during repair; original files retained')
    moved, installed = [], []
    try:
        for entry in entries:
            os.replace(entry, backup / entry.name)
            moved.append(entry.name)
            os.replace(staging / entry.name, entry)
            installed.append(entry.name)
    except Exception:
        for name in reversed(moved):
            if name in installed:
                os.replace(directory / name, staging / name)
            os.replace(backup / name, directory / name)
        raise
    _seen.pop(str(directory), None)
    return {'files_verified': len(verified), 'backup': str(backup), 'content_changed': False}


def _read_acl(path):
    api = ctypes.WinDLL('advapi32', use_last_error=True)
    pointer = ctypes.c_void_p
    api.GetNamedSecurityInfoW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_uint,
        pointer, pointer, ctypes.POINTER(pointer), pointer, ctypes.POINTER(pointer)]
    api.GetNamedSecurityInfoW.restype = ctypes.c_uint
    dacl, descriptor = pointer(), pointer()
    code = api.GetNamedSecurityInfoW(path, 1, 4, None, None, ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if code:
        raise ctypes.WinError(code)
    control, revision = ctypes.c_ushort(), ctypes.c_uint()
    api.GetSecurityDescriptorControl.argtypes = [pointer, ctypes.POINTER(ctypes.c_ushort), ctypes.POINTER(ctypes.c_uint)]
    api.GetSecurityDescriptorControl.restype = ctypes.c_int
    if not api.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
        _free_acl(descriptor)
        raise ctypes.WinError(ctypes.get_last_error())
    if control.value & 0x1000:
        _free_acl(descriptor)
        raise ValueError('Protected workspace DACL is not changed automatically')
    if not dacl.value:
        _free_acl(descriptor)
        raise ValueError('Refusing to propagate a null workspace DACL')
    size = ctypes.c_ushort.from_address(dacl.value + 2).value
    if size < 8:
        _free_acl(descriptor)
        raise ValueError('Invalid workspace DACL')
    return ctypes.string_at(dacl, size), dacl, descriptor


def _apply_acl(path, dacl):
    api = ctypes.WinDLL('advapi32', use_last_error=True)
    api.SetNamedSecurityInfoW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_uint,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    api.SetNamedSecurityInfoW.restype = ctypes.c_uint
    # Root was verified unprotected. Explicitly request auto-inheritance while
    # retaining exactly its existing DACL; protected child ACLs stay protected.
    code = api.SetNamedSecurityInfoW(path, 1, 4 | 0x20000000, None, None, dacl, None)
    if code:
        raise ctypes.WinError(code)


def _free_acl(descriptor):
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.LocalFree.argtypes = [ctypes.c_void_p]
    api.LocalFree.restype = ctypes.c_void_p
    api.LocalFree(descriptor)


def refresh_inheritance(directory: Path, allowed_root: Path):
    directory, allowed_root = directory.resolve(), allowed_root.resolve()
    if directory == allowed_root or not directory.is_relative_to(allowed_root):
        raise ValueError('Workspace inheritance target is outside configured project root')
    with _lock:
        raw, dacl, descriptor = _read_acl(str(directory))
        try:
            signature = hashlib.sha256(raw).hexdigest()
            if _seen.get(str(directory)) != signature:
                # Do not propagate through directory junctions into other workspaces.
                import os
                for parent, dirs, files in os.walk(directory, followlinks=False):
                    for name in (*dirs, *files):
                        path = Path(parent) / name
                        if path.is_symlink() or path.is_junction():
                            raise ValueError('Workspace contains links; ACL propagation refused')
                _apply_acl(str(directory), dacl)
                _seen[str(directory)] = signature
        finally:
            _free_acl(descriptor)
