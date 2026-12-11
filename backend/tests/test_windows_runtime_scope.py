"""Real Windows process-tree containment regression; no database or paid model."""
import ctypes
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest

spec = importlib.util.spec_from_file_location(
    'windows_scope_executor', Path(__file__).resolve().parents[2] / 'scripts' / 'runtime_executor.py')
executor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(executor)
_spawn_runtime_process = executor._spawn_runtime_process


@unittest.skipUnless(os.name == 'nt', 'Windows Job Object regression')
class WindowsRuntimeScopeTests(unittest.TestCase):
    def spawn(self, code):
        return _spawn_runtime_process([sys.executable, '-u', '-c', code], {
            'stdout': subprocess.PIPE, 'stderr': subprocess.PIPE,
            'text': True, 'env': dict(os.environ)})

    def test_normal_completion_preserves_output_and_exit_code(self):
        process = self.spawn('print("completed")')
        output, error = process.communicate(timeout=10)
        self.assertEqual(process.returncode, 0, error)
        self.assertEqual(output.strip(), 'completed')

    def test_cancellation_terminates_descendants(self):
        process = self.spawn(
            'import subprocess,sys,time; '
            'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"]); '
            'print(child.pid,flush=True);time.sleep(60)')
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        child = None
        try:
            child_pid = int(process.stdout.readline().strip())
            child = kernel.OpenProcess(0x100000, False, child_pid)
            self.assertTrue(child)
            process.kill()
            process.wait(timeout=5)
            self.assertEqual(kernel.WaitForSingleObject(child, 5000), 0)
        finally:
            process.stop_scope()
            process.stdout.close()
            process.stderr.close()
            if child:
                kernel.CloseHandle(child)
