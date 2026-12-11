"""Bounded independent execution slots; no shared per-task CLI state."""
import threading
import time


class ExecutionWorkers:
    def __init__(self, execute, stop, *, capacity=2, idle_seconds=.25, on_error=None):
        if type(capacity) is not int or not 1 <= capacity <= 8:
            raise ValueError('execution capacity must be between 1 and 8')
        self.execute, self.stop = execute, stop
        self.idle_seconds, self.on_error = idle_seconds, on_error
        self.threads = [threading.Thread(target=self._run, name=f'af-execution-{i}', daemon=True)
                        for i in range(capacity)]

    def _run(self):
        while not self.stop.is_set():
            try:
                claimed = self.execute()
            except Exception as exc:
                if self.on_error:
                    self.on_error(type(exc).__name__)
                claimed = False
            if not claimed:
                self.stop.wait(self.idle_seconds)

    def start(self):
        for thread in self.threads:
            thread.start()

    def join(self, timeout=15):
        deadline = time.monotonic() + timeout
        for thread in self.threads:
            thread.join(max(0, deadline - time.monotonic()))
        return not any(thread.is_alive() for thread in self.threads)
