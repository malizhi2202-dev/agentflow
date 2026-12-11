import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class LegacyAuditEncodingTests(unittest.TestCase):
    def test_mixed_windows_and_utf8_audit_lines_remain_readable(self):
        import auth
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'audit.jsonl'
            rows = [{'action': 'reconcile', 'detail': '历史管理记录'},
                    {'action': 'reconcile', 'detail': '新建测试记录'}]
            file.write_bytes(json.dumps(rows[0], ensure_ascii=False).encode('gb18030') + b'\n' +
                             json.dumps(rows[1], ensure_ascii=False).encode('utf-8') + b'\n')
            with patch.object(auth, '_audit_file', return_value=str(file)):
                self.assertEqual(auth._read_file_audit(20, None, 'reconcile', None), list(reversed(rows)))
