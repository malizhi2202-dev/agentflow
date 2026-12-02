"""Narrow no-service tests for the real CLI cancellation acceptance harness."""
from __future__ import annotations

import ast
import contextlib
import io
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path


HARNESS = Path(__file__).with_name("run_project_executor_real_cancel_acceptance.py")


def _load_harness_functions(*names: str, namespace: dict | None = None) -> dict:
    """Load only pure harness functions; never execute its top-level service setup."""
    tree = ast.parse(HARNESS.read_text(encoding="utf-8"))
    wanted = set(names)
    functions = [node for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and node.name in wanted]
    found = {node.name for node in functions}
    if found != wanted:
        raise AssertionError(f"missing harness functions: {sorted(wanted - found)}")
    module = ast.Module(body=functions, type_ignores=[])
    runtime = {} if namespace is None else dict(namespace)
    exec(compile(module, str(HARNESS), "exec"), runtime)
    return runtime


class FailurePhaseTests(unittest.TestCase):
    def test_descendant_command_only_uses_setsid_for_codex(self):
        functions = _load_harness_functions(
            "_descendant_command", "_descendant_code",
            namespace={"shlex": __import__("shlex")},
        )
        command_builder = functions["_descendant_command"]
        child_code = functions["_descendant_code"]()

        dsh_command = command_builder("dsh", "nonce-value", child_code)
        codex_command = command_builder("codex", "nonce-value", child_code)

        self.assertNotIn("/proc", child_code)
        self.assertIn(".agentflow-descendant-started", child_code)
        self.assertNotIn("setsid", dsh_command)
        self.assertIn("AGENTFLOW_CANCEL_NONCE=nonce-value", dsh_command)
        self.assertIn("sleep 600", dsh_command)
        self.assertNotIn("python3 -c", dsh_command)
        self.assertIn("setsid", codex_command)
        self.assertIn("AGENTFLOW_CANCEL_NONCE=nonce-value", codex_command)

    def test_run_summary_signals_are_allowlisted_booleans(self):
        signals = _load_harness_functions("_safe_run_summary_signals")[
            "_safe_run_summary_signals"
        ](["Approval unavailable; private-provider-output"])
        self.assertTrue(signals["approval"])
        self.assertTrue(signals["unavailable"])
        self.assertTrue(all(type(value) is bool for value in signals.values()))
        self.assertNotIn("private-provider-output", json.dumps(signals))

    def test_report_phase_changes_when_child_marker_is_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "child-starttime"
            scope_units = ["agentflow-runtime-0123456789abcdef0123456789abcdef.scope"]
            namespace = {
                "json": json,
                "sys": sys,
                "re": __import__("re"),
                "_safe_run_summary_signals": _load_harness_functions(
                    "_safe_run_summary_signals"
                )["_safe_run_summary_signals"],
                "child_starttime_file": marker,
                "_captured_scope_units": lambda: scope_units,
                "_safe_acceptance_artifact_report": lambda: {
                    "child_marker_present": marker.is_file(),
                    "readme_marker_count": 0,
                    "readme_scan_truncated": False,
                    "runtime_launch_contract": {},
                },
                "client": None,
            }
            report = _load_harness_functions(
                "_emit_safe_run_report", "_failure_phase", "_diagnostic_categories",
                namespace=namespace)
            run = {"id": 3, "status": "failed", "summary": "sk-test-do-not-print",
                   "started_at": "2026-11-18T00:00:00"}

            before_output = io.StringIO()
            with contextlib.redirect_stderr(before_output):
                report["_emit_safe_run_report"](run, 9)
            before = json.loads(before_output.getvalue())["acceptance_failure"]
            self.assertEqual(before["phase"], "run_failed_after_scope_before_child_marker")
            self.assertNotIn("sk-test-do-not-print", before_output.getvalue())

            marker.write_text("12345", encoding="ascii")
            after_output = io.StringIO()
            with contextlib.redirect_stderr(after_output):
                report["_emit_safe_run_report"](run, 9)
            after = json.loads(after_output.getvalue())["acceptance_failure"]
            self.assertEqual(after["phase"], "run_failed_after_child_marker")

    def test_workspace_failure_report_is_allowlisted_and_does_not_echo_workspace_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            readme = root / "README"
            readme.write_text("private project content\nAGENTFLOW_REAL_CANCEL_MARKER\n")
            child_marker = root / ".agentflow-descendant-started"
            child_marker.write_text("12345", encoding="ascii")
            argv = root / "argv.json"
            argv.write_text(json.dumps({
                "headless_profile": True,
                "workspace_write_permission": True,
                "prompt_present": True,
                "private_argument": "do-not-print",
            }))
            report = _load_harness_functions(
                "_safe_acceptance_artifact_report",
                namespace={
                    "json": json,
                    "ACCEPTANCE_RUNTIME": "dsh",
                    "argv_record": argv,
                    "readme": readme,
                    "child_marker_file": child_marker,
                },
            )["_safe_acceptance_artifact_report"]

            result = report()
            self.assertEqual(result["readme_marker_count"], 1)
            self.assertTrue(result["child_marker_present"])
            self.assertEqual(result["runtime_launch_contract"], {
                "headless_profile": True,
                "workspace_write_permission": True,
                "prompt_present": True,
            })
            rendered = json.dumps(result)
            self.assertNotIn("private project content", rendered)
            self.assertNotIn("do-not-print", rendered)


class WaitUntilDaemonExitTests(unittest.TestCase):
    def _waiter(self):
        class ExitedDaemon:
            def poll(self):
                return 0

        return _load_harness_functions(
            "_wait_until",
            namespace={"time": time, "daemon": ExitedDaemon()},
        )["_wait_until"]

    def _diagnostic_tools(self, tmp: str):
        class Response:
            is_success = True

            def json(self):
                return {"events": [
                    {"type": "started", "data": {}},
                    {"type": "warning", "data": {
                        "text": "429 rate limit provider-response-secret"
                    }},
                ]}

        class Client:
            def get(self, *_args, **_kwargs):
                return Response()

        namespace = {
            "json": json,
            "sys": sys,
            "re": __import__("re"),
            "_safe_run_summary_signals": _load_harness_functions(
                "_safe_run_summary_signals"
            )["_safe_run_summary_signals"],
            "client": Client(),
            "child_starttime_file": Path(tmp) / "child-starttime",
            "_captured_scope_units": lambda: [
                "agentflow-runtime-0123456789abcdef0123456789abcdef.scope"
            ],
            "_safe_acceptance_artifact_report": lambda: {
                "child_marker_present": False,
                "readme_marker_count": 0,
                "readme_scan_truncated": False,
                "runtime_launch_contract": {},
            },
            "_failure_phase": _load_harness_functions("_failure_phase")["_failure_phase"],
            "_diagnostic_categories": _load_harness_functions(
                "_diagnostic_categories"
            )["_diagnostic_categories"],
        }
        return _load_harness_functions("_emit_safe_run_report", namespace=namespace)[
            "_emit_safe_run_report"
        ]

    def _assert_terminal_run_reported(self, status: str):
        with tempfile.TemporaryDirectory() as tmp:
            report = self._diagnostic_tools(tmp)
            terminal = _load_harness_functions(
                "_report_unexpected_terminal_run",
                namespace={"ACCEPTANCE_RUNTIME": "dsh", "_emit_safe_run_report": report},
            )["_report_unexpected_terminal_run"]
            run = {
                "id": 4,
                "status": status,
                "summary": "401 unauthorized private prompt nonce raw-cli-output",
                "started_at": "2026-11-18T00:00:00",
            }
            output = io.StringIO()
            observer_calls = []

            def get_run():
                terminal(run, 12)

            with contextlib.redirect_stderr(output), self.assertRaisesRegex(
                RuntimeError, f"run ended before cancellation: {status}"
            ):
                self._waiter()(
                    get_run, 1, "run startup",
                    daemon_exit_observer=lambda: observer_calls.append("duplicate"),
                )

            diagnostic = json.loads(output.getvalue())["acceptance_failure"]
            self.assertEqual(diagnostic["run_status"], status)
            if status == "failed":
                self.assertEqual(
                    diagnostic["phase"], "run_failed_after_scope_before_child_marker"
                )
            else:
                self.assertEqual(diagnostic["phase"], f"run_{status}_before_cancellation")
            self.assertEqual(diagnostic["event_types"], ["started", "warning"])
            self.assertEqual(
                diagnostic["error_categories"],
                ["provider_auth_rejected", "provider_rate_limited"],
            )
            self.assertFalse(diagnostic["sensitive_text_emitted"])
            self.assertEqual(observer_calls, [])
            for private_text in (
                "private prompt", "nonce", "raw-cli-output", "provider-response-secret"
            ):
                self.assertNotIn(private_text, output.getvalue())

    def test_reports_failed_run_before_daemon_exit(self):
        self._assert_terminal_run_reported("failed")

    def test_reports_succeeded_run_before_daemon_exit(self):
        self._assert_terminal_run_reported("succeeded")

    def test_reports_cancelled_run_before_daemon_exit(self):
        self._assert_terminal_run_reported("cancelled")

    def test_reports_active_run_when_daemon_exit_prevents_child_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = self._diagnostic_tools(tmp)
            active_run = {
                "id": 5,
                "status": "running",
                "summary": "private prompt and nonce",
                "started_at": "2026-11-18T00:00:00",
            }
            output = io.StringIO()
            with contextlib.redirect_stderr(output), self.assertRaisesRegex(
                RuntimeError, "runtime daemon exited while waiting"
            ):
                self._waiter()(
                    lambda: None,
                    1,
                    "run startup",
                    daemon_exit_observer=lambda: report(active_run, 12),
                )

            diagnostic = json.loads(output.getvalue())["acceptance_failure"]
            self.assertEqual(diagnostic["run_status"], "running")
            self.assertEqual(diagnostic["phase"], "run_active_before_child_marker")
            self.assertEqual(diagnostic["event_types"], ["started", "warning"])
            self.assertEqual(diagnostic["error_categories"], ["provider_rate_limited"])
            self.assertNotIn("private prompt", output.getvalue())
            self.assertNotIn("nonce", output.getvalue())

    def test_reports_daemon_exit_after_getter_finds_no_run(self):
        calls = []
        observer_calls = []
        observed_run = None

        def get_no_run():
            calls.append("read")
            return None

        def report_run_if_present():
            if observed_run is not None:
                observer_calls.append("run")

        output = io.StringIO()
        with contextlib.redirect_stderr(output), self.assertRaisesRegex(
            RuntimeError, "runtime daemon exited while waiting"
        ):
            self._waiter()(
                get_no_run,
                1,
                "run startup",
                daemon_exit_observer=report_run_if_present,
            )

        self.assertEqual(calls, ["read"])
        self.assertEqual(observer_calls, [])
        self.assertEqual(output.getvalue(), "")


class CleanupContinuationTests(unittest.TestCase):
    def test_temp_and_schema_cleanup_still_run_if_scope_stop_raises(self):
        cleanup = _load_harness_functions("_run_cleanup_steps")["_run_cleanup_steps"]
        attempted = []

        def stop_scope():
            attempted.append("scope")
            raise TimeoutError("scope stop timed out")

        def remove_temp():
            attempted.append("temp")
            return True

        def drop_schema():
            attempted.append("schema")
            return True

        status = cleanup([
            ("scope_stop", stop_scope),
            ("temp_remove", remove_temp),
            ("schema_drop", drop_schema),
        ])
        self.assertEqual(attempted, ["scope", "temp", "schema"])
        self.assertEqual(status["steps"], {
            "scope_stop": False,
            "temp_remove": True,
            "schema_drop": True,
        })
        self.assertEqual(status["errors"], {"scope_stop": "TimeoutError"})


class TempRootCleanupTests(unittest.TestCase):
    def _cleanup_helper(self):
        return _load_harness_functions(
            "_remove_temp_root_with_retry",
            namespace={"Path": Path, "shutil": shutil, "time": time},
        )["_remove_temp_root_with_retry"]

    def test_retries_when_temp_root_is_recreated_after_removal(self):
        cleanup = self._cleanup_helper()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "temp-root"
            root.mkdir()
            attempts = 0

            def remove_with_one_recreation(path):
                nonlocal attempts
                attempts += 1
                shutil.rmtree(path)
                if attempts == 1:
                    path.mkdir()

            removed = cleanup(root, attempts=3, retry_delay_seconds=0,
                              remove_tree=remove_with_one_recreation)

            self.assertTrue(removed)
            self.assertEqual(attempts, 2)
            self.assertFalse(root.exists())

    def test_reports_persistent_temp_root_removal_failure_after_bounded_retries(self):
        cleanup = self._cleanup_helper()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "temp-root"
            root.mkdir()
            attempts = 0

            def fail_removal(_path):
                nonlocal attempts
                attempts += 1
                raise PermissionError("test-only removal failure")

            with self.assertRaises(PermissionError):
                cleanup(root, attempts=3, retry_delay_seconds=0,
                        remove_tree=fail_removal)

            self.assertEqual(attempts, 3)
            self.assertTrue(root.exists())

    def test_mysql_schema_drop_is_scheduled_before_temp_root_removal(self):
        tree = ast.parse(HARNESS.read_text(encoding="utf-8"))
        assignment = next(node for node in ast.walk(tree)
                          if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "cleanup_steps"
                                  for target in node.targets))
        step_names = [element.elts[0].value for element in assignment.value.elts
                      if isinstance(element, ast.Tuple)
                      and element.elts and isinstance(element.elts[0], ast.Constant)
                      and isinstance(element.elts[0].value, str)]
        self.assertLess(step_names.index("mysql_schema_drop"),
                        step_names.index("temp_root_remove"))


class SafeDaemonDiagnosticTests(unittest.TestCase):
    def test_injected_daemon_bootstrap_imports_json_for_scope_capture(self):
        source = HARNESS.read_text(encoding="utf-8")
        self.assertIn('"import importlib.util, json, os, sys\\n"', source)

    def test_daemon_log_classification_keeps_only_allowlisted_metadata(self):
        classify = _load_harness_functions("_classify_daemon_log_text", namespace={"re": __import__("re")})[
            "_classify_daemon_log_text"]
        raw_log = "\n".join([
            "探测到 1 个运行时：codex(test)",
            "上报被拒 HTTP 401：Authorization: Bearer super-secret-token",
            "上报失败：ValueError: auth=private-auth-data model response=private-answer",
        ])

        result = classify(raw_log)

        self.assertEqual(result["http_statuses"], [401])
        self.assertEqual(result["phases"], ["probe_complete", "register_rejected", "register_error"])
        self.assertEqual(result["exception_classes"], ["ValueError"])
        serialized = json.dumps(result)
        for secret in ("Bearer", "super-secret-token", "private-auth-data", "private-answer"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(set(result), {
            "last_log_line_count", "http_statuses", "phases", "exception_classes",
        })

    def test_daemon_uncaught_traceback_is_reduced_to_class_and_failure_phase(self):
        classify = _load_harness_functions("_classify_daemon_log_text", namespace={"re": __import__("re")})[
            "_classify_daemon_log_text"]
        result = classify(
            "Traceback (most recent call last):\n"
            "  File '/tmp/private-path', line 1, in <module>\n"
            "PermissionError: bearer=secret-token provider-response=secret-answer",
            exit_code=1,
        )

        self.assertEqual(result["exception_classes"], ["PermissionError"])
        self.assertEqual(result["phases"], ["daemon_uncaught_exception", "daemon_exit_before_registration"])
        serialized = json.dumps(result)
        for secret in ("/tmp/private-path", "secret-token", "secret-answer", "bearer"):
            self.assertNotIn(secret, serialized)

    def test_register_only_flag_requires_exact_opt_in(self):
        requested = _load_harness_functions("_register_only_requested")[
            "_register_only_requested"]
        self.assertTrue(requested({"AGENTFLOW_CANCEL_ACCEPTANCE_REGISTER_ONLY": "1"}))
        self.assertFalse(requested({"AGENTFLOW_CANCEL_ACCEPTANCE_REGISTER_ONLY": "true"}))
        self.assertFalse(requested({}))


class DshIsolationInputTests(unittest.TestCase):
    def test_dsh_acceptance_user_gets_no_agentflow_tools(self):
        permissions = _load_harness_functions("_acceptance_user_permissions")[
            "_acceptance_user_permissions"]
        self.assertEqual(permissions("dsh"), [])
        self.assertEqual(permissions("codex"), ["project:read", "project:write"])

    def test_copies_only_dsh_runtime_inputs_with_private_permissions(self):
        copy_inputs = _load_harness_functions(
            "_copy_dsh_home_inputs",
            namespace={"Path": Path, "shutil": shutil, "stat": __import__("stat")},
        )["_copy_dsh_home_inputs"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            target = root / "isolated"
            (source / "profiles" / "headless").mkdir(parents=True)
            (source / ".credentials.yaml").write_text("opaque-credential", encoding="utf-8")
            (source / ".credentials.yaml").chmod(0o600)
            (source / "settings.yaml").write_text("opaque-settings", encoding="utf-8")
            (source / "profiles" / "headless" / "cordis.patch.yml").write_text(
                "opaque-profile-config", encoding="utf-8")
            (source / "profiles" / "headless" / "package.json").write_text(
                "opaque-profile-manifest", encoding="utf-8")
            (source / "sessions").mkdir()
            (source / "sessions" / "private-session.json").write_text("must-not-copy", encoding="utf-8")

            copied = copy_inputs(source, target)

            self.assertEqual(copied, [
                ".credentials.yaml", "settings.yaml",
                "profiles/headless/package.json", "profiles/headless/cordis.patch.yml",
            ])
            self.assertEqual((target / ".credentials.yaml").read_text(encoding="utf-8"), "opaque-credential")
            for rel in copied:
                self.assertEqual((target / rel).stat().st_mode & 0o777, 0o600)
            self.assertEqual(target.stat().st_mode & 0o777, 0o700)
            self.assertFalse((target / "sessions").exists())
            self.assertEqual((source / ".credentials.yaml").stat().st_mode & 0o777, 0o600)

    def test_refuses_unfiltered_dsh_dotenv_without_exposing_contents(self):
        copy_inputs = _load_harness_functions(
            "_copy_dsh_home_inputs",
            namespace={"Path": Path, "shutil": shutil, "stat": __import__("stat")},
        )["_copy_dsh_home_inputs"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            (source / ".credentials.yaml").write_text("credential-marker", encoding="utf-8")
            (source / ".credentials.yaml").chmod(0o600)
            (source / ".env").write_text("SECRET_MARKER=must-not-appear", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "dotenv"):
                copy_inputs(source, root / "isolated")

    def test_dsh_environment_excludes_host_secrets_and_proxy_settings(self):
        environment = _load_harness_functions("_dsh_acceptance_environment")[
            "_dsh_acceptance_environment"]
        result = environment({
            "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "XDG_RUNTIME_DIR": "/run/user/1",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1/bus",
            "DATABASE_URL": "mysql://private",
            "DEEPSEEK_API_KEY": "private",
            "HTTPS_PROXY": "http://private-proxy",
        }, {"DATABASE_URL": "mysql://ephemeral", "DSH_HOME": "/private/dsh"})

        self.assertEqual(result, {
            "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "XDG_RUNTIME_DIR": "/run/user/1",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1/bus",
            "DATABASE_URL": "mysql://ephemeral",
            "DSH_HOME": "/private/dsh",
        })

    def test_dsh_acceptance_requires_an_explicit_local_mysql_test_url(self):
        validate = _load_harness_functions(
            "_validate_local_mysql_test_url",
            namespace={"make_url": __import__("sqlalchemy.engine", fromlist=["make_url"]).make_url,
                       "ipaddress": __import__("ipaddress")},
        )["_validate_local_mysql_test_url"]
        self.assertTrue(validate({
            "AGENTFLOW_TEST_DATABASE_URL": "mysql+pymysql://user:password@127.0.0.1:3307/business"
        }))
        with self.assertRaisesRegex(ValueError, "AGENTFLOW_TEST_DATABASE_URL"):
            validate({"DATABASE_URL": "mysql+pymysql://user:password@127.0.0.1:3306/business"})
        with self.assertRaisesRegex(ValueError, "loopback") as error:
            validate({
                "AGENTFLOW_TEST_DATABASE_URL": "mysql+pymysql://user:secret-marker@mysql.example:3306/business"
            })
        self.assertNotIn("secret-marker", str(error.exception))


if __name__ == "__main__":
    unittest.main()
