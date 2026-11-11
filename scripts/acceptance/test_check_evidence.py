"""Fail-closed regression cases for the T02 local evidence closure."""

from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
import hashlib
from pathlib import Path
from unittest.mock import patch

import check_evidence as checker

T01_BINDING = {
    "batch_id": "T01-w0-9a2cfa525560-20261108-01",
    "schema": "wda_t01_test_fixture",
    "port": 3307,
    "sha": "d405f818812dfc6f2581ce8106a6a1e61bb92774",
    "code_tree_sha256": "9a2cfa5255601cb18c5fe7df809e0fdd7b678686ab72b3daaef367b4d282f3a8",
}


def fixture() -> tuple[dict, str, dict[str, str]]:
    expected = checker.t02_expected_ids()
    runtime_routes = checker.t02_runtime_route_modules()
    operation_by_id = checker.t02_expected_operation_by_id()
    requirements = (checker.CHANGE_ROOT / "REQUIREMENT.md").read_text(encoding="utf-8")
    b_section = requirements.split("### 附录 B", 1)[1].split("### 附录 C", 1)[0]
    page_by_id = {}
    for line in b_section.splitlines():
        match = re.match(r"\| (B-\d+) / (P-\d+) \|", line)
        if match:
            page_by_id[match.group(1)] = match.group(2)

    umbrella = "T02-test-local-batch"
    batches = []
    assignments = []
    outputs: dict[str, str] = {}
    for kind in ("I", "B", "C"):
        groups = [sorted(expected[kind])]
        if kind == "B":
            owner_groups: dict[str, list[str]] = {"T06": [], "T07": [], "T08": []}
            for item_id in sorted(expected[kind]):
                page_number = int(page_by_id[item_id][2:])
                owner_groups["T06" if page_number <= 13 else "T07" if page_number <= 27 else "T08"].append(item_id)
            groups = list(owner_groups.values())
        elif kind == "I":
            owner_groups = {"T03": [], "T04": [], "T05": []}
            for item_id in sorted(expected[kind]):
                modules = runtime_routes.get(operation_by_id[item_id], set())
                module = next(iter(modules)) if len(modules) == 1 else "missing.handler"
                owner = ("T03" if module in checker.T02_I_T03_MODULES
                         else "T04" if module in checker.T02_I_T04_MODULES else "T05")
                owner_groups[owner].append(item_id)
            groups = list(owner_groups.values())
        batch_number = 0
        for ids in groups:
          for offset in range(0, len(ids), 5):
            chunk = ids[offset:offset + 5]
            batch_id = f"T02-test-{kind}-{batch_number:03d}"
            batch_number += 1
            output = f"probes/{batch_id}.txt"
            outputs[output] = f"batch_id={batch_id}\nids={','.join(chunk)}\n"
            owner = ("T03" if kind == "I" else "T09" if kind == "C" else
                     "T06" if int(page_by_id[chunk[0]][2:]) <= 13 else
                     "T07" if int(page_by_id[chunk[0]][2:]) <= 27 else "T08")
            if kind == "I":
                owner = next(name for name, ids in zip(("T03", "T04", "T05"), groups) if chunk[0] in ids)
            use_case = {
                "T03": "backend/tests/test_acceptance_03.py",
                "T04": "backend/tests/test_acceptance_04.py",
                "T05": "backend/tests/test_acceptance_05.py",
                "T06": "scripts/e2e/cases/06-run.mjs",
                "T07": "scripts/e2e/cases/07-run.mjs",
                "T08": "scripts/e2e/cases/08-run.mjs",
                "T09": "scripts/e2e/cases/09-run.mjs",
            }[owner]
            for item_id in chunk:
                assignment = {
                    "id": item_id, "denominator": kind,
                    "owner": owner, "use_case_file": use_case,
                    "batch_id": batch_id,
                }
                if kind == "I":
                    operation = operation_by_id[item_id]
                    modules = runtime_routes.get(operation, set())
                    assignment["module"] = next(iter(modules)) if len(modules) == 1 else "missing.handler"
                    assignment["owner"] = (
                        "T03" if assignment["module"] in checker.T02_I_T03_MODULES
                        else "T04" if assignment["module"] in checker.T02_I_T04_MODULES else "T05"
                    )
                    assignment["use_case_file"] = {
                        "T03": "backend/tests/test_acceptance_03.py",
                        "T04": "backend/tests/test_acceptance_04.py",
                        "T05": "backend/tests/test_acceptance_05.py",
                    }[assignment["owner"]]
                elif kind == "B":
                    assignment["page_id"] = page_by_id[item_id]
                assignments.append(assignment)
            batches.append({
                "batch_id": batch_id, "denominator": kind, "owner": owner,
                "use_case_file": use_case,
                "ids": chunk, "identity": "synthetic", "resource_prefix": batch_id,
                "browser_profile": batch_id, "prerequisite_i": [],
                "command": "isolated T02 checker fixture", "exit_code": 0,
                "status": "PASS", "output_index": [output],
            })

    operations = sorted(checker.t02_expected_operations())
    flow_ids = checker.t02_expected_flow_ids()
    # T02 batch validation receives a preverified W0 binding; live W0 validation
    # is covered separately so these tests do not depend on ignored local files.
    t01_binding = T01_BINDING
    manifest = {
        "batch_id": umbrella, "environment": "local substitute",
        "database": t01_binding["schema"], "database_port": t01_binding["port"],
        "t01_batch_id": t01_binding["batch_id"], "service_sha": t01_binding["sha"],
        "remote_environment": "NOT_VERIFIED",
        "counts": {"I": len(expected["I"]), "I_flow": len(flow_ids),
                   "I_standalone": len(expected["I"] - flow_ids),
                   "B": len(expected["B"]), "C": len(expected["C"]),
                   "C_unique_flow_I_refs": len(flow_ids)},
        "denominator_ids": {key: sorted(value) for key, value in expected.items()},
        "live_api_operations": operations, "assignments": assignments,
        "probes": {
            name: {"batch_id": umbrella, "status": "PASS", "exit_code": 0,
                   "output_index": [f"probes/{name}-summary.txt"]}
            for name in ("mysql", "api", "browser")
        },
        "batches": batches,
    }
    for name in ("mysql", "api", "browser"):
        outputs[f"probes/{name}-summary.txt"] = f"batch_id={umbrella}\n{name}\n"
    return manifest, "remote_environment=NOT_VERIFIED\nraw/batches.json\n", outputs


class T02LocalClosureTests(unittest.TestCase):
    def validate(self, manifest: dict, index_text: str, outputs: dict[str, str]) -> int:
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory) / "raw"
            raw.mkdir()
            for relative, content in outputs.items():
                path = raw / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            (raw / "batches.json").write_text(json.dumps(manifest), encoding="utf-8")
            index = Path(directory) / "02-denominator.md"
            index.write_text(index_text, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                with patch.object(checker, "current_t01_local_binding", return_value=T01_BINDING):
                    return checker.validate_t02_batches(raw, index)

    def test_complete_local_closure_passes(self) -> None:
        manifest, index, outputs = fixture()
        self.assertEqual(self.validate(manifest, index, outputs), 0)

    def test_probe_fail_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        manifest["probes"]["mysql"].update(status="FAIL", exit_code=1)
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_current_t01_schema_binding_passes(self) -> None:
        manifest, index, outputs = fixture()
        self.assertEqual(manifest["database"], T01_BINDING["schema"])
        self.assertEqual(self.validate(manifest, index, outputs), 0)

    def test_old_schema_or_batch_binding_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        manifest["database"] = "agentflow_t01_local"
        manifest["t01_batch_id"] = "T01-old-batch"
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_missing_probe_output_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        outputs.pop(manifest["probes"]["api"]["output_index"][0])
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_not_run_batch_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        manifest["batches"][0].update(status="NOT_RUN", exit_code=None, reason="not executed")
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_wrong_batch_association_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        manifest["assignments"][0]["batch_id"] = "T02-wrong-batch"
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_remote_not_verified_cannot_be_marked_pass(self) -> None:
        manifest, index, outputs = fixture()
        manifest["remote_environment"] = "PASS"
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_flow_and_standalone_counts_must_reconcile(self) -> None:
        manifest, index, outputs = fixture()
        manifest["counts"]["I_standalone"] -= 1
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_wrong_manifest_module_is_rejected_against_runtime_route(self) -> None:
        manifest, index, outputs = fixture()
        assignment = next(row for row in manifest["assignments"] if row["denominator"] == "I")
        original = assignment["module"]
        assignment["module"] = "routes.definitely_wrong"
        self.assertGreater(self.validate(manifest, index, outputs), 0)
        assignment["module"] = original

    def test_same_owner_wrong_manifest_module_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        assignment = next(row for row in manifest["assignments"] if row["id"] == "I-001")
        # Both modules belong to T03, so checking only the owner would miss this.
        self.assertEqual(assignment["module"], "routes.agent_knowledge_api")
        assignment["module"] = "routes.agents_api"
        self.assertEqual(assignment["owner"], "T03")
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_cross_owner_wrong_manifest_module_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        assignment = next(row for row in manifest["assignments"] if row["id"] == "I-001")
        assignment["module"] = "routes.projects_api"
        assignment["owner"] = "T04"
        assignment["use_case_file"] = "backend/tests/test_acceptance_04.py"
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_runtime_route_owner_is_derived_from_handler_module(self) -> None:
        operation_by_id = checker.t02_expected_operation_by_id()
        assignment = {"id": "I-001", "denominator": "I", "module": "routes.agents_api", "owner": "T03"}
        self.assertEqual(
            checker.t02_route_module_issues([assignment], {operation_by_id["I-001"]: {"routes.projects_api"}}),
            ["t02_runtime_route_module_mismatch", "t02_runtime_route_owner_mismatch"],
        )


class T01ManifestScanTests(unittest.TestCase):
    def scan(self, document: dict) -> bool:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "originals.manifest.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                return checker.scan_t01_manifest(path)

    def document(self, source: str) -> dict:
        import hashlib

        source_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()
        return {
            "source": source,
            "authorization_source_id": "01a1b6d4-af3f-7162-af89-de9077307076",
            "authorization_source_sha256": source_hash,
            "authorization_basis": "Approved for isolated MySQL at 127.0.0.1:3307",
        }

    def test_bound_provenance_is_scanned_without_misclassifying_its_field_name(self) -> None:
        source = "我明确告诉你使用 mysql -h 127.0.0.1 -P 3307 -u root"
        document = self.document(source)
        self.assertTrue(self.scan(document))

    def test_unbound_provenance_is_not_exempted_from_sensitive_scan(self) -> None:
        document = self.document("unapproved text")
        with patch.object(checker, "LOCAL_T01_AUTHORIZATION_SOURCE_SHA256", "0" * 64):
            self.assertFalse(self.scan(document))

    def test_other_sensitive_fields_remain_blocked(self) -> None:
        source = "我明确告诉你使用 mysql -h 127.0.0.1 -P 3307 -u root"
        document = self.document(source)
        document["api_key"] = "synthetic-value"
        self.assertFalse(self.scan(document))

    def test_wrong_approval_comment_id_is_not_accepted(self) -> None:
        document = self.document("我明确告诉你使用 mysql -h 127.0.0.1 -P 3307 -u root")
        document["authorization_source_id"] = "01a1b6be-099c-7354-8836-4bc57d2fb157"
        self.assertFalse(self.scan(document))


class T01BindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.evidence = Path(self.temporary.name) / "evidence"
        (self.evidence / "T01/local-runtime").mkdir(parents=True)
        self.index = self.evidence / "01-env.md"
        self.manifest_path = self.evidence / "T01/local-runtime/originals.manifest.json"
        self.head = "d405f818812dfc6f2581ce8106a6a1e61bb92774"
        self.tree = "9a2cfa5255601cb18c5fe7df809e0fdd7b678686ab72b3daaef367b4d282f3a8"
        self.batch = f"T01-w0-{self.tree[:12]}-20261108-01"
        self.schema = "wda_t01_test_fixture"
        self.source = "我明确告诉你使用 mysql -h 127.0.0.1 -P 3307 -u root"
        self.write_evidence()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def write_evidence(self, *, manifest_sha: str | None = None, tree: str | None = None,
                       source_id: str = "01a1b6d4-af3f-7162-af89-de9077307076") -> None:
        self.index.write_text(
            f"- 批次：`{self.batch}`；代码内容标识：`sha256:{self.tree}`。\n"
            f"- 本机 `127.0.0.1:3307` 隔离 schema `{self.schema}`；W0 evidence checks: PASS。\n"
            f"- 授权来源：评论 `{source_id}`；原文 SHA-256：`07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40`。\n",
            encoding="utf-8",
        )
        self.manifest_path.write_text(json.dumps({
            "batch_id": self.batch, "schema": self.schema, "port": 3307,
            "sha": manifest_sha or self.head, "code_tree_sha256": tree or self.tree,
            "source": self.source, "authorization_source_id": source_id,
            "authorization_basis": "Approved isolated MySQL at 127.0.0.1:3307",
            "authorization_source_sha256": "07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40",
        }), encoding="utf-8")

    def resolve(self) -> dict[str, object]:
        with patch.object(checker, "EVIDENCE_ROOT", self.evidence), \
                patch.object(checker.subprocess, "check_output", return_value=self.head), \
                patch.object(checker, "code_tree_sha256", return_value=self.tree):
            return checker.current_t01_local_binding()

    def test_public_content_marker_and_private_final_head_bind_separately(self) -> None:
        self.assertEqual(self.resolve()["sha"], self.head)

    def test_private_manifest_must_bind_current_final_head(self) -> None:
        self.write_evidence(manifest_sha="0" * 40)
        with self.assertRaisesRegex(ValueError, "does not bind"):
            self.resolve()

    def test_public_code_content_marker_must_match_checkout(self) -> None:
        self.write_evidence(tree="0" * 64)
        with self.assertRaisesRegex(ValueError, "does not bind"):
            self.resolve()

    def test_wrong_authorization_id_is_rejected(self) -> None:
        self.write_evidence(source_id="01a1b6be-099c-7354-8836-4bc57d2fb157")
        with self.assertRaisesRegex(ValueError, "does not bind"):
            self.resolve()


if __name__ == "__main__":
    unittest.main()
