"""Fail-closed regression cases for the T02 local evidence closure."""

from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_evidence as checker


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
    t01_binding = {"batch_id": "T01-test", "schema": "wda_t01_test", "port": 13317, "sha": "a" * 40}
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
                with patch.object(checker, "current_t01_local_binding", return_value={
                    "batch_id": "T01-test", "schema": "wda_t01_test", "port": 13317, "sha": "a" * 40,
                }):
                    return checker.validate_t02_batches(raw, index)

    def test_complete_local_closure_passes(self) -> None:
        manifest, index, outputs = fixture()
        self.assertEqual(self.validate(manifest, index, outputs), 0)

    def test_probe_fail_is_nonzero(self) -> None:
        manifest, index, outputs = fixture()
        manifest["probes"]["mysql"].update(status="FAIL", exit_code=1)
        self.assertGreater(self.validate(manifest, index, outputs), 0)

    def test_current_t01_schema_binding_passes(self) -> None:
        sample = T01DynamicMySQLBindingTests().binding()
        binding = checker.validate_t01_binding(sample["index"], sample["manifest"],
                                               sample["current_sha"], sample["current_code_id"])
        self.assertEqual(binding["schema"], "wda_t01_run1")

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
            "authorization_source_id": checker.LOCAL_T01_AUTHORIZATION_SOURCE_ID,
            "authorization_source_sha256": source_hash,
            "authorization_basis": "Approved for isolated MySQL at actual loopback port",
        }

    def test_bound_provenance_is_scanned_without_misclassifying_its_field_name(self) -> None:
        source = checker.LOCAL_T01_AUTHORIZATION_SOURCE
        document = self.document(source)
        with patch.object(checker, "LOCAL_T01_AUTHORIZATION_SOURCE_SHA256", document["authorization_source_sha256"]):
            self.assertTrue(self.scan(document))

    def test_unbound_provenance_is_not_exempted_from_sensitive_scan(self) -> None:
        document = self.document("unapproved text")
        with patch.object(checker, "LOCAL_T01_AUTHORIZATION_SOURCE_SHA256", "0" * 64):
            self.assertFalse(self.scan(document))

    def test_other_sensitive_fields_remain_blocked(self) -> None:
        source = checker.LOCAL_T01_AUTHORIZATION_SOURCE
        document = self.document(source)
        document["api_key"] = "synthetic-value"
        with patch.object(checker, "LOCAL_T01_AUTHORIZATION_SOURCE_SHA256", document["authorization_source_sha256"]):
            self.assertFalse(self.scan(document))


class T01DynamicMySQLBindingTests(unittest.TestCase):
    def binding(self, *, port: int = 13317, host: str = "127.0.0.1",
                datasource: str = "mysql+pymysql://127.0.0.1:13317/wda_t01_run1",
                service_sha: str = "a" * 40, manifest_port: int = 13317,
                manifest_host: str = "127.0.0.1", manifest_schema: str = "wda_t01_run1",
                manifest_sha: str = "a" * 40) -> dict:
        code_id = "c" * 64
        index = (
            "W0 overall: PENDING\n"
            "受限 handoff: .specs/web-delivery-acceptance/evidence/T01/handoff/\n"
            f"代码内容标识：`{code_id}`\n"
        )
        manifest = {
            "batch_id": "T01-w0-a1-20261109-01", "host": manifest_host,
            "port": manifest_port, "schema": manifest_schema, "sha": manifest_sha,
            "service_sha": service_sha, "datasource": datasource,
            "code_content_sha256": code_id, "w0_status": "PASS",
        }
        return {"index": index, "manifest": manifest, "current_sha": "a" * 40,
                "current_code_id": code_id}

    def test_accepts_actual_isolated_port_and_matching_mysql_datasource(self) -> None:
        values = self.binding()
        result = checker.validate_t01_binding(values["index"], values["manifest"],
                                              values["current_sha"], values["current_code_id"])
        self.assertEqual(result, {"batch_id": "T01-w0-a1-20261109-01", "host": "127.0.0.1",
                                  "port": 13317, "schema": "wda_t01_run1",
                                  "datasource": "mysql+pymysql://127.0.0.1:13317/wda_t01_run1",
                                  "sha": "a" * 40, "code_content_sha256": "c" * 64})

    def test_rejects_3307_when_index_manifest_otherwise_match(self) -> None:
        values = self.binding(port=3307, manifest_port=3307,
                              datasource="mysql+pymysql://127.0.0.1:3307/wda_t01_run1")
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"], values["current_sha"], values["current_code_id"]))

    def test_rejects_postgresql_datasource(self) -> None:
        values = self.binding(datasource="postgresql://127.0.0.1:13317/wda_t01_run1")
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"], values["current_sha"], values["current_code_id"]))

    def test_rejects_manifest_port_or_instance_mismatch(self) -> None:
        values = self.binding(manifest_port=13318)
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"], values["current_sha"], values["current_code_id"]))
        values = self.binding(manifest_host="localhost")
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"], values["current_sha"], values["current_code_id"]))

    def test_rejects_cross_sha_binding(self) -> None:
        values = self.binding(manifest_sha="b" * 40)
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"], values["current_sha"], values["current_code_id"]))
        values = self.binding(service_sha="b" * 40, manifest_sha="b" * 40)
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"], values["current_sha"], values["current_code_id"]))

    def test_rejects_stale_public_code_identifier(self) -> None:
        values = self.binding()
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"],
                                                      values["current_sha"], "d" * 64))

    def test_rejects_missing_private_pass_receipt(self) -> None:
        values = self.binding()
        values["manifest"]["w0_status"] = "PENDING"
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"],
                                                      values["current_sha"], values["current_code_id"]))

    def test_rejects_public_index_that_exposes_runtime_binding(self) -> None:
        values = self.binding()
        values["index"] += "datasource：`mysql://127.0.0.1:13317/wda_t01_run1`\n"
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"],
                                                      values["current_sha"], values["current_code_id"]))

    def test_rejects_public_pass_claim_instead_of_pending_locator(self) -> None:
        values = self.binding()
        values["index"] = values["index"].replace("W0 overall: PENDING", "W0 overall: PASS")
        self.assertIsNone(checker.validate_t01_binding(values["index"], values["manifest"],
                                                      values["current_sha"], values["current_code_id"]))


if __name__ == "__main__":
    unittest.main()
