import threading
import time
import unittest
import os
import sys
from unittest.mock import patch

from runtime_dispatch import ExecutionWorkers


class ExecutionWorkersTests(unittest.TestCase):
    def test_independent_claims_overlap_and_stop_releases_workers(self):
        stop = threading.Event()
        both = threading.Event()
        lock = threading.Lock()
        active = 0
        peak = 0

        def execute():
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                if active == 2:
                    both.set()
            stop.wait(2)
            with lock:
                active -= 1
            return True

        workers = ExecutionWorkers(execute, stop, capacity=2)
        workers.start()
        try:
            self.assertTrue(both.wait(1), 'second task waited for first task to finish')
            self.assertEqual(peak, 2)
        finally:
            stop.set()
            self.assertTrue(workers.join(2))

    def test_idle_workers_back_off_and_errors_do_not_kill_slots(self):
        stop = threading.Event()
        calls = []

        def execute():
            calls.append(time.monotonic())
            if len(calls) == 1:
                raise RuntimeError('no credentials in error report')
            return False

        workers = ExecutionWorkers(execute, stop, capacity=1, idle_seconds=.03)
        workers.start()
        stop.wait(.12)
        stop.set()
        self.assertTrue(workers.join(1))
        self.assertGreaterEqual(len(calls), 2)
        self.assertLess(len(calls), 8)

    def test_capacity_is_bounded(self):
        for value in (0, 9, True):
            with self.assertRaises(ValueError):
                ExecutionWorkers(lambda: False, threading.Event(), capacity=value)

    @unittest.skipUnless(os.name == 'nt', 'real Windows Job cancellation')
    def test_two_real_scoped_processes_stop_before_workers_exit(self):
        import runtime_executor as executor
        stop, both = threading.Event(), threading.Event()
        lock, completed, claims = threading.Lock(), [], []
        processes = []
        original = executor._spawn_runtime_process

        def spawn(*args, **kwargs):
            process = original(*args, **kwargs)
            with lock:
                processes.append(process)
                if len(processes) == 2:
                    both.set()
            return process

        def protocol(api, path, payload, headers):
            if path.endswith('/claim'):
                with lock:
                    if len(claims) >= 2:
                        return {'claim':None}
                    number = len(claims)
                    claims.append(number)
                return {'claim':{'run_id':f'stop-{number}','run_token':'fixture',
                    'fencing_token':number+1,'agent':{'runtime':'codex'},'prompt':'test', 'task':{'id':number+1}}}
            if path.endswith('/cancel-ack'):
                completed.append(path)
                return {'ok':True,'status':'cancelled'}
            if path.endswith('/complete'):
                completed.append(payload)
                return {'ok':True,'status':payload['status']}
            return {'ok':True}

        def execute():
            return executor.execute_one_claim('http://fixture', 'fixture', 'fixture', protocol=protocol,
                environ={'AF_RUNTIME_CODEX_EXECUTION_MODE':'exec'}, shutdown_requested=stop.is_set)

        with patch.object(executor, 'build_cli_argv', return_value=[sys.executable,'-c','import time; time.sleep(60)']), \
             patch.object(executor, '_spawn_runtime_process', side_effect=spawn):
            workers = ExecutionWorkers(execute, stop, capacity=2)
            workers.start()
            try:
                self.assertTrue(both.wait(10), 'both CLI processes must actually start')
            finally:
                stop.set()
                joined = workers.join(15)
            self.assertTrue(joined)
        self.assertEqual(len(completed), 2)
        self.assertTrue(all(result['status'] == 'failed' and executor.SHUTDOWN_STOP_REASON in result['summary'] for result in completed))
        self.assertTrue(all(process.poll() is not None for process in processes))


if __name__ == '__main__':
    unittest.main()
