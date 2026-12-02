import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from time_utils import utcnow


class UtcNowTests(unittest.TestCase):
    def test_returns_naive_datetime_representing_utc(self):
        value = utcnow()
        self.assertIsInstance(value, datetime)
        self.assertIsNone(value.tzinfo)
        self.assertLess(abs((datetime.now(timezone.utc).replace(tzinfo=None) - value).total_seconds()), 2)
