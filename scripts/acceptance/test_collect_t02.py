"""Unit tests for T02 denominator parsing and persistent batch partitioning."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import collect_t02


class DenominatorParserTests(unittest.TestCase):
    def test_parses_i_b_and_c_rows_without_confusing_references(self) -> None:
        source = """\
| I | I-001 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents` · `routes.agents_api` | 未测，待 T03 |
| B | B-001 | T06 | `scripts/e2e/cases/06-run.mjs` | P-01 · 选择账号 · 前置 I: I-049 | 未测，待 T06 |
| C | C1.1 | T09 | `scripts/e2e/cases/09-run.mjs` | B-008 · 项目 · 完整 I 链: I-107,I-031 | 未测，待 T09 |
"""
        rows = collect_t02.parse_denominator_rows(source)

        self.assertEqual([row["id"] for row in rows], ["I-001", "B-001", "C1.1"])
        self.assertEqual(rows[0]["operation"], "GET /api/agents")
        self.assertEqual(rows[0]["module"], "routes.agents_api")
        self.assertEqual(rows[1]["page_id"], "P-01")
        self.assertEqual(rows[1]["prerequisite_i"], ["I-049"])
        self.assertEqual(rows[2]["prerequisite_i"], ["I-107", "I-031"])

    def test_rejects_duplicate_rows_and_missing_owner(self) -> None:
        row = "| I | I-001 | T03 | `case.py` | `GET /api/agents` · `routes.agents_api` | 未测 |"
        with self.assertRaisesRegex(ValueError, "duplicate denominator id"):
            collect_t02.parse_denominator_rows(f"{row}\n{row}")
        with self.assertRaisesRegex(ValueError, "owner"):
            collect_t02.parse_denominator_rows("| B | B-001 |  | `case.mjs` | P-01 · 登录 | 未测 |")

    def test_batches_are_owner_scoped_and_have_at_most_five_ids(self) -> None:
        rows = [
            {"id": f"I-{index:03d}", "denominator": "I", "owner": "T03", "use_case_file": "case.py"}
            for index in range(1, 8)
        ] + [
            {"id": "B-001", "denominator": "B", "owner": "T06", "use_case_file": "web.mjs"}
        ]

        batches = collect_t02.partition_batches(rows, "T02-test")

        self.assertEqual([len(batch["ids"]) for batch in batches], [5, 2, 1])
        self.assertEqual({batch["owner"] for batch in batches[:2]}, {"T03"})
        self.assertEqual(batches[-1]["owner"], "T06")
        self.assertEqual(len({item for batch in batches for item in batch["ids"]}), len(rows))
        self.assertTrue(all(len(batch["ids"]) <= 5 for batch in batches))

    def test_operation_reconciliation_reports_missing_and_extra(self) -> None:
        expected = {"GET /api/agents", "POST /api/agents"}
        self.assertEqual(collect_t02.operation_differences(expected, expected), (set(), set()))
        missing, extra = collect_t02.operation_differences(
            expected, {"GET /api/agents", "DELETE /api/agents/{agent_id}"}
        )
        self.assertEqual(missing, {"POST /api/agents"})
        self.assertEqual(extra, {"DELETE /api/agents/{agent_id}"})


class FirstBatchVerificationTests(unittest.TestCase):
    def test_missing_checkpoint_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(collect_t02, "RAW", root):
                with patch("builtins.print") as output:
                    self.assertEqual(collect_t02.verify_first_batch(), 1)
            self.assertIn("T02 first-batch checkpoint missing", output.call_args.args[0])

    def test_valid_business_action_requires_i_and_all_raw_layers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evidence").mkdir(mode=0o700)
            root.chmod(0o700)
            artifacts = []
            for kind, filename, content in (
                ("network_har", "network.har", "{}"),
                ("screenshot", "screen.png", "synthetic image fixture"),
                ("response", "response.txt", "HTTP 200"),
                ("request_log", "requests.jsonl", "GET /api/projects 200"),
            ):
                path = root / "evidence" / filename
                path.write_text(content, encoding="utf-8")
                path.chmod(0o600)
                data = path.read_bytes()
                artifacts.append({"kind": kind, "path": f"evidence/{filename}",
                                  "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            sha = "a" * 40
            row = {"id": "B-001", "denominator": "B", "owner": "T06",
                   "identity": "admin", "resource_prefix": "first", "status": "PASS",
                   "action_performed": True, "command": "browser action B-001",
                   "exit_code": 0, "service_sha": sha, "api_sha": sha,
                   "frontend_sha": sha, "schema_sha": sha, "prerequisite_i": ["I-049"],
                   "prerequisite_results": [{"id": "I-049", "status": "PASS", "exit_code": 0,
                                             "command": "curl /api/auth/me", "service_sha": sha,
                                             "completed_before_action": True}],
                   "artifacts": artifacts}
            checkpoint = {"batch_id": "T02-first-001", "execution_sha": sha, "exit_code": 0,
                          "resource_prefix": "first", "items": [row]}
            (root / "originals.manifest.json").write_text(json.dumps({
                "batch_id": checkpoint["batch_id"], "execution_sha": sha,
                "originals": [{key: value for key, value in artifact.items() if key != "kind"}
                              for artifact in artifacts],
            }), encoding="utf-8")
            (root / "originals.manifest.json").chmod(0o600)
            (root / "batches.json").write_text(json.dumps({"first_batch": {
                **checkpoint
            }}), encoding="utf-8")
            (root / "batches.json").chmod(0o600)
            with patch.object(collect_t02, "RAW", root), \
                 patch.object(collect_t02, "DENOMINATOR", root.parent / "denominator.md"), \
                 patch.object(collect_t02, "ROOT", root), \
                 patch.object(collect_t02.subprocess, "check_output", return_value=sha), \
                 patch.object(collect_t02.checker, "scan_text", return_value=True), \
                 patch.object(collect_t02.checker, "scan_har", return_value=True), \
                 patch.object(collect_t02.checker, "scan_image", return_value=True):
                collect_t02.DENOMINATOR.write_text(
                    "| I | I-049 | T03 | `test_api.py` | GET /api/auth/me · routes.auth_api | 未测 |\n"
                    "| B | B-001 | T06 | `case.mjs` | P-01 · sample · 前置 I: I-049 | 未测 |\n", encoding="utf-8")
                self.assertEqual(collect_t02.verify_first_batch(), 0)
                (root / "evidence").chmod(0o755)
                self.assertEqual(collect_t02.verify_first_batch(), 1)
                (root / "evidence").chmod(0o700)
                row["status"] = "BLOCKED"
                row["action_performed"] = False
                row["exit_code"] = 403
                (root / "batches.json").write_text(
                    json.dumps({"first_batch": {**checkpoint, "items": [row]}}), encoding="utf-8")
                self.assertEqual(collect_t02.verify_first_batch(), 1)
                (root / "originals.manifest.json").unlink()
                self.assertEqual(collect_t02.verify_first_batch(), 1)

    def test_blocked_and_not_run_do_not_count_as_success(self) -> None:
        # A real checkpoint is mandatory; absence can never be interpreted as a pass.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "batches.json").write_text(json.dumps({"first_batch": {
                "execution_sha": "a" * 40, "exit_code": 0,
                "resource_prefix": "first", "items": []
            }}), encoding="utf-8")
            with patch.object(collect_t02, "RAW", root):
                self.assertEqual(collect_t02.verify_first_batch(), 1)


if __name__ == "__main__":
    unittest.main()
