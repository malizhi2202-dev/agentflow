import threading
import unittest

from services.dispatch_wakeup import DispatchSignal


class DispatchSignalTests(unittest.TestCase):
    def test_notification_before_wait_is_not_lost(self):
        signal = DispatchSignal()
        version = signal.version()
        signal.notify()
        self.assertNotEqual(signal.wait(version, .1), version)

    def test_waiters_wake_together(self):
        signal = DispatchSignal()
        version = signal.version()
        output = []
        threads = [threading.Thread(target=lambda: output.append(signal.wait(version, 1))) for _ in range(2)]
        for thread in threads:
            thread.start()
        signal.notify()
        for thread in threads:
            thread.join(1)
        self.assertEqual(len(output), 2)
        self.assertTrue(all(value != version for value in output))
