"""Windows per-run Job Object; children cannot outlive their runtime scope."""
import ctypes
from ctypes import wintypes as w
import subprocess


class JobProcessBase:
    def __getattr__(self, name):
        return getattr(self._process, name)

    def communicate(self, *args, **kwargs):
        result = self._process.communicate(*args, **kwargs)
        self.stop_scope()
        return result

    def poll(self):
        return self._process.poll()

    def terminate(self):
        self.stop_scope()

    def kill(self):
        self.stop_scope()


def spawn(argv, options, wrapper=JobProcessBase, popen=subprocess.Popen):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
    kernel.CloseHandle.argtypes = [w.HANDLE]

    class Basic(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
            ('flags', w.DWORD), ('minimum', ctypes.c_size_t), ('maximum', ctypes.c_size_t),
            ('active_limit', w.DWORD), ('affinity', ctypes.c_size_t),
            ('priority', w.DWORD), ('scheduling', w.DWORD)]

    class Limits(ctypes.Structure):
        _fields_ = [('basic', Basic), ('io', ctypes.c_uint64 * 6),
            ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
            ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t)]

    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    process = None
    try:
        limits = Limits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; no breakaway
        if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        settings = dict(options)
        settings.pop('start_new_session', None)
        settings.pop('pass_fds', None)
        # Assign before any child code executes, avoiding the descendant escape race.
        settings['creationflags'] = settings.get('creationflags', 0) | 0x4 | 0x08000000
        process = popen(argv, **settings)
        if not kernel.AssignProcessToJobObject(job, w.HANDLE(int(process._handle))):
            raise ctypes.WinError(ctypes.get_last_error())
        resume = ctypes.WinDLL('ntdll').NtResumeProcess
        resume.argtypes = [w.HANDLE]
        resume.restype = ctypes.c_long
        if resume(w.HANDLE(int(process._handle))) != 0:
            raise RuntimeError('Windows runtime resume failed')

        class WindowsScopedProcess(wrapper):
            def __init__(self):
                self._process = process
                self._scope_stopped = False

            def stop_scope(self):
                if self._scope_stopped:
                    return
                if not kernel.TerminateJobObject(job, 1):
                    raise ctypes.WinError(ctypes.get_last_error())
                kernel.CloseHandle(job)
                self._scope_stopped = True

        return WindowsScopedProcess()
    except BaseException:
        if process is not None:
            process.kill()
            process.wait(timeout=5)
        kernel.CloseHandle(job)
        raise
