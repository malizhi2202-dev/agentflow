"""Unit tests for T02 denominator parsing and persistent batch partitioning."""

from __future__ import annotations

import unittest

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

    def test_live_i_batches_derive_owner_from_handler_and_cap_at_five(self) -> None:
        rows = [
            {"id": f"I-{index:03d}", "denominator": "I", "operation": f"GET /api/test/{index}",
             "owner": "stale", "use_case_file": "stale.py"}
            for index in range(1, 8)
        ]
        runtime_routes = {row["operation"]: {"routes.agents_api"} for row in rows}
        batches = collect_t02.build_live_i_batches(
            rows, {row["operation"] for row in rows}, runtime_routes, "T02-live-test"
        )
        self.assertEqual([len(batch["ids"]) for batch in batches], [5, 2])
        self.assertEqual(batches[0]["owner"], "T03")
        self.assertEqual(batches[0]["use_case_file"], "backend/tests/test_acceptance_03.py")
        self.assertEqual(batches[0]["ids"], [f"I-{index:03d}" for index in range(1, 6)])


if __name__ == "__main__":
    unittest.main()
