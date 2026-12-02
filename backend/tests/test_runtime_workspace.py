"""Local project checkout and per-run workspace boundaries for remote CLI execution."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("af_runtime_workspace", ROOT / "scripts" / "runtime_workspace.py")
workspace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(workspace)


def resolver_for(address: str):
    return lambda _host, _port: [(None, None, None, None, (address, 443))]


class RuntimeWorkspaceTests(unittest.TestCase):
    def test_create_file_is_confined_to_local_directory_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            (root / "docs").mkdir()
            result = workspace.create_file_in_local_directory(str(root), "docs/说明.md", "# 标题\n")
            self.assertEqual(result["path"], "docs/说明.md")
            self.assertEqual((root / "docs/说明.md").read_text(encoding="utf-8"), "# 标题\n")
            self.assertTrue(workspace.create_file_in_local_directory(
                str(root), "docs/说明.md", "# 标题\n")["already_exists"])
            with self.assertRaises(workspace.WorkspaceError):
                workspace.create_file_in_local_directory(str(root), "docs/说明.md", "overwrite")
            self.assertEqual((root / "docs/说明.md").read_text(encoding="utf-8"), "# 标题\n")

    def test_create_file_rejects_traversal_absolute_and_symlink_parent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            outside = Path(temp) / "outside"
            root.mkdir()
            outside.mkdir()
            (root / "escape").symlink_to(outside, target_is_directory=True)
            for path in ("../outside/x.txt", str(outside / "x.txt"), "escape/x.txt", "x\\\\y.txt"):
                with self.subTest(path=path), self.assertRaises(workspace.WorkspaceError):
                    workspace.create_file_in_local_directory(str(root), path, "content")
            self.assertEqual(list(outside.iterdir()), [])

    def test_create_file_rejects_nul_and_invalid_utf8_content(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            for content in ("bad\x00text", "bad\ud800"):
                with self.subTest(content=repr(content)), self.assertRaises(workspace.WorkspaceError):
                    workspace.create_file_in_local_directory(str(root), "bad.txt", content)

    def test_git_clone_progress_callback_can_cancel_and_reap_the_git_process(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fake_git = root / "git"
            fake_git.write_text(
                "#!/bin/sh\n"
                "if [ \"$1\" = config ]; then exit 1; fi\n"
                "sleep 30\n",
                encoding="utf-8",
            )
            fake_git.chmod(0o700)
            progress_calls = []
            started = workspace.time.monotonic()

            def cancel_progress():
                progress_calls.append(True)
                return False

            with self.assertRaises(workspace.WorkspaceCancelled):
                workspace._git(
                    ["fetch", "origin", "main"],
                    env={"PATH": f"{root}:{os.environ.get('PATH', '')}"},
                    timeout=5, on_progress=cancel_progress, progress_interval=0.02,
                )

            self.assertEqual(len(progress_calls), 1)
            self.assertLess(workspace.time.monotonic() - started, 2)

    def test_multi_repository_preparation_passes_lease_progress_to_each_checkout(self):
        resources = [
            {"id": 61, "type": "github_repo", "url": "https://github.com/example/one.git"},
            {"id": 62, "type": "github_repo", "url": "https://github.com/example/two.git"},
        ]
        progress = lambda: True
        received = []

        def prepare(resource, task, run_id, root, *, resolver, git, resume=None,
                    worktree_parent=None, checkout_name=None, branch_suffix="", on_progress=None):
            received.append((resource["id"], on_progress))
            return {"path": str(root / f"repo-{resource['id']}"), "mode": "worktree",
                    "resource_id": resource["id"], "branch": f"branch-{resource['id']}",
                    "base_commit": "a" * 40, "commit": "a" * 40}

        with tempfile.TemporaryDirectory() as temp, patch.object(workspace, "prepare_workspace", side_effect=prepare):
            result = workspace.prepare_workspaces(resources, {"id": 63}, "run-63", Path(temp) / "workspaces",
                                                   resolver=resolver_for("140.82.112.4"),
                                                   on_progress=progress)

        self.assertEqual([resource_id for resource_id, _callback in received], [61, 62])
        self.assertTrue(all(callback is progress for _resource_id, callback in received))
        self.assertEqual(result["mode"], "multi_worktree")

    def test_multiple_project_repositories_get_separate_worktrees_and_apply_ready_patches(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            sources = [root / "source-one", root / "source-two"]
            resources = []
            for resource_id, source in zip((51, 52), sources):
                source.mkdir()
                subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
                subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
                (source / "README.md").write_text(f"base-{resource_id}\n", encoding="utf-8")
                subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
                subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
                resources.append({"id": resource_id, "type": "local_directory", "url": str(source),
                                  "executor_id": "exec-1", "execution_mode": "worktree"})

            workspace_root = root / "workspaces"
            checkout = workspace.prepare_workspaces(resources, {"id": 53}, "multi-run", workspace_root)

            self.assertEqual(checkout["mode"], "multi_worktree")
            self.assertEqual(len(checkout["workspaces"]), 2)
            for item in checkout["workspaces"]:
                path = Path(item["path"])
                (path / "README.md").write_text(f"changed-{item['resource_id']}\n", encoding="utf-8")
            changes = [workspace.collect_changes(item, diff_prefix=item["diff_prefix"])
                       for item in checkout["workspaces"]]

            self.assertNotEqual(changes[0]["branch"], changes[1]["branch"])
            self.assertIn("a/repo-51/README.md", changes[0]["diff"])
            self.assertIn("a/repo-52/README.md", changes[1]["diff"])
            self.assertEqual(changes[0]["changed_files"], ["repo-51/README.md"])
            self.assertEqual(changes[1]["changed_files"], ["repo-52/README.md"])
            self.assertNotEqual(Path(checkout["workspaces"][0]["path"]),
                                Path(checkout["workspaces"][1]["path"]))
            self.assertEqual([(source / "README.md").read_text(encoding="utf-8") for source in sources],
                             ["base-51\n", "base-52\n"])
            apply_root = root / "apply-root"
            apply_root.mkdir()
            subprocess.run(["git", "init", str(apply_root)], check=True, capture_output=True)
            for resource_id in (51, 52):
                repo_path = apply_root / f"repo-{resource_id}"
                repo_path.mkdir()
                (repo_path / "README.md").write_text(f"base-{resource_id}\n", encoding="utf-8")
            applied = subprocess.run(["git", "apply"], cwd=apply_root,
                                     input="".join(change["diff"] for change in changes),
                                     text=True, check=False, capture_output=True)
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertEqual([(apply_root / f"repo-{resource_id}" / "README.md").read_text(encoding="utf-8")
                              for resource_id in (51, 52)], ["changed-51\n", "changed-52\n"])
            workspace.remove_workspaces(checkout)

    def test_git_uses_executor_credential_helper_without_loading_other_global_config(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            helper = root / "credential-helper"
            helper.write_text(
                "#!/bin/sh\ncat >/dev/null\nprintf 'username=agentflow-test\\npassword=credential-helper-secret\\n'\n",
                encoding="utf-8",
            )
            helper.chmod(0o700)
            global_config = root / "gitconfig"
            global_config.write_text(
                f'[credential "https://github.com"]\n\thelper = !{helper}\n'
                '[alias]\n\tunsafe = !touch /tmp/agentflow-global-config-was-loaded\n',
                encoding="utf-8",
            )
            env = {"PATH": os.environ.get("PATH", ""), "HOME": str(root),
                   "GIT_CONFIG_GLOBAL": str(global_config), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory",
                   "GIT_CONFIG_VALUE_0": "*"}
            with patch.dict(os.environ, env, clear=True):
                git_env = workspace.git_environment()
                completed = subprocess.run(
                    ["git", "credential", "fill"], env=git_env, input="protocol=https\nhost=github.com\n",
                    capture_output=True, text=True, check=True,
                )
                unsafe_config = subprocess.run(
                    ["git", "config", "--get", "alias.unsafe"], env=git_env,
                    capture_output=True, text=True, check=False,
                )

            self.assertIn("username=agentflow-test", completed.stdout)
            self.assertIn("password=credential-helper-secret", completed.stdout)
            self.assertEqual(git_env["GIT_CONFIG_GLOBAL"], os.devnull)
            self.assertEqual(git_env["GIT_CONFIG_COUNT"], "2")
            self.assertEqual(git_env["GIT_CONFIG_KEY_0"], "safe.directory")
            self.assertEqual(git_env["GIT_CONFIG_KEY_1"], "credential.https://github.com.helper")
            self.assertEqual(unsafe_config.returncode, 1)

    def test_stale_workspace_gc_preserves_dirty_changes_on_branch_before_removing_worktree(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            workspace_root = root / "workspaces"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            resource = {"id": 31, "type": "local_directory", "url": str(source),
                        "executor_id": "exec-1", "execution_mode": "worktree"}
            checkout = workspace.prepare_workspace(resource, {"id": 32}, "run-32", workspace_root)
            worktree = Path(checkout["path"])
            (worktree / "partial.txt").write_text("preserve me\n", encoding="utf-8")
            manifests = list((workspace_root / ".workspace-manifests").glob("*.json"))
            self.assertEqual(len(manifests), 1, "precondition: preparing a worktree records it for crash recovery")
            manifest = manifests[0]
            payload = json.loads(manifest.read_text(encoding="utf-8"))
            payload["updated_at"] = 1
            manifest.write_text(json.dumps(payload), encoding="utf-8")

            result = workspace.gc_stale_workspaces(workspace_root, older_than_seconds=10,
                                                     now=100, git=workspace._git)

            self.assertEqual(result["removed"], 1)
            self.assertFalse(worktree.exists())
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(source), "show", "agentflow/task-32-run-32:partial.txt"], text=True
            ), "preserve me\n")

    def test_stale_workspace_gc_skips_worktree_while_task_lock_is_held(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            workspace_root = root / "workspaces"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            checkout = workspace.prepare_workspace(
                {"id": 41, "type": "local_directory", "url": str(source),
                 "executor_id": "exec-1", "execution_mode": "worktree"},
                {"id": 42}, "run-42", workspace_root)
            manifest = Path(checkout["manifest_path"])
            payload = json.loads(manifest.read_text(encoding="utf-8"))
            payload["updated_at"] = 1
            manifest.write_text(json.dumps(payload), encoding="utf-8")
            lock = workspace.TaskWorkspaceLock(workspace_root, resource_id=41, task_id=42)
            self.assertTrue(lock.try_acquire())
            try:
                result = workspace.gc_stale_workspaces(workspace_root, older_than_seconds=10,
                                                         now=100, git=workspace._git)
            finally:
                lock.release()

            self.assertEqual(result["removed"], 0)
            self.assertEqual(result["skipped"], 1)
            self.assertTrue(Path(checkout["path"]).is_dir())

    def test_local_directory_validation_resolves_safe_path_and_rejects_unsafe_targets(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            source = Path(temp) / "source"
            source.mkdir()
            alias = Path(temp) / "alias"
            alias.symlink_to(source, target_is_directory=True)
            self.assertEqual(workspace.validate_local_directory(str(alias)), source.resolve())
            for unsafe in ("relative/path", "/", "/tmp", str(Path(temp) / "missing"), str(source / "file.txt")):
                if unsafe.endswith("file.txt"):
                    (source / "file.txt").write_text("not a directory", encoding="utf-8")
                with self.subTest(path=unsafe), self.assertRaises(ValueError):
                    workspace.validate_local_directory(unsafe)

    def test_local_directory_rejects_symlink_to_protected_root(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            alias = Path(temp) / "system-root"
            alias.symlink_to("/tmp", target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "受保护"):
                workspace.validate_local_directory(str(alias))

    def test_local_directory_locks_serialize_realpath_aliases(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            source = Path(temp) / "source"
            source.mkdir()
            alias = Path(temp) / "alias"
            alias.symlink_to(source, target_is_directory=True)
            first = workspace.LocalDirectoryLock(workspace.validate_local_directory(str(source)),
                                                 Path(temp) / "locks")
            second = workspace.LocalDirectoryLock(workspace.validate_local_directory(str(alias)),
                                                  Path(temp) / "locks")
            self.assertTrue(first.try_acquire())
            self.assertFalse(second.try_acquire())
            first.release()
            self.assertTrue(second.try_acquire())
            second.release()

    def test_task_workspace_lock_serializes_retry_runs_for_same_resource_and_task(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp) / "workspaces"
            first = workspace.TaskWorkspaceLock(root, resource_id=17, task_id=23)
            retry = workspace.TaskWorkspaceLock(root, resource_id=17, task_id=23)
            other_task = workspace.TaskWorkspaceLock(root, resource_id=17, task_id=24)
            self.assertTrue(first.try_acquire())
            self.assertFalse(retry.try_acquire())
            self.assertTrue(other_task.try_acquire())
            first.release()
            self.assertTrue(retry.try_acquire())
            retry.release()
            other_task.release()

    @unittest.skipIf(os.name == "nt", "POSIX file descriptor inheritance test")
    def test_task_workspace_lock_remains_held_by_executor_child_after_parent_crash(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            first = workspace.TaskWorkspaceLock(Path(temp) / "workspaces",
                                                 resource_id=17, task_id=23)
            second = workspace.TaskWorkspaceLock(Path(temp) / "workspaces",
                                                  resource_id=17, task_id=23)
            self.assertTrue(first.try_acquire())
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                pass_fds=first.inherited_fds(), start_new_session=True,
            )
            parent_handle = first._handle
            first._handle = None
            parent_handle.close()  # simulate abrupt daemon death without flock(UN)
            try:
                self.assertFalse(second.try_acquire())
            finally:
                child.terminate()
                child.wait(timeout=5)
            self.assertTrue(second.try_acquire())
            second.release()

    def test_task_workspace_lock_group_releases_partial_acquisition_without_deadlock(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp) / "workspaces"
            blocker = workspace.TaskWorkspaceLock(root, resource_id=62, task_id=63)
            self.assertTrue(blocker.try_acquire())
            group = workspace.TaskWorkspaceLockGroup(
                root, resource_ids=[61, 62], task_id=63)
            self.assertFalse(group.try_acquire())
            first = workspace.TaskWorkspaceLock(root, resource_id=61, task_id=63)
            self.assertTrue(first.try_acquire(), "failed group acquisition must release earlier locks")
            first.release()
            blocker.release()

    def test_local_directory_in_place_uses_real_path_and_worktree_rejects_non_git(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            source = Path(temp) / "source"
            source.mkdir()
            alias = Path(temp) / "alias"
            alias.symlink_to(source, target_is_directory=True)
            checkout = workspace.prepare_workspace({
                "id": 7, "type": "local_directory", "url": str(alias),
                "executor_id": "exec-1", "execution_mode": "in_place",
            }, {"id": 1}, "run-1", Path(temp) / "workspaces")
            self.assertEqual(checkout["path"], str(source.resolve()))
            self.assertEqual(checkout["mode"], "in_place")
            with self.assertRaisesRegex(workspace.WorkspaceError, "Git"):
                workspace.prepare_workspace({
                    "id": 7, "type": "local_directory", "url": str(source),
                    "executor_id": "exec-1", "execution_mode": "worktree",
                }, {"id": 1}, "run-2", Path(temp) / "workspaces")

    def test_local_directory_worktree_replays_dirty_state_without_touching_source(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("committed\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            (source / "staged.txt").write_text("user staged edit\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "staged.txt"], check=True)
            (source / "README.md").write_text("user unstaged edit\n", encoding="utf-8")
            (source / "notes.txt").write_text("user untracked file\n", encoding="utf-8")
            source_status = subprocess.run(["git", "-C", str(source), "status", "--porcelain"],
                                           check=True, capture_output=True, text=True).stdout
            source_index = (source / ".git" / "index").read_bytes()

            checkout = workspace.prepare_workspace({
                "id": 7, "type": "local_directory", "url": str(source),
                "executor_id": "exec-1", "execution_mode": "worktree",
            }, {"id": 3}, "run-3", root / "workspaces")

            self.assertEqual(checkout["mode"], "worktree")
            self.assertNotEqual(Path(checkout["path"]).resolve(), source.resolve())
            agent_tree = Path(checkout["path"])
            self.assertEqual((agent_tree / "README.md").read_text(), "user unstaged edit\n")
            self.assertEqual((agent_tree / "staged.txt").read_text(), "user staged edit\n")
            self.assertEqual((agent_tree / "notes.txt").read_text(), "user untracked file\n")
            (agent_tree / "agent.txt").write_text("agent result\n", encoding="utf-8")
            changes = workspace.collect_changes(checkout)
            self.assertEqual(changes["changed_files"], ["agent.txt"])
            self.assertIn("agent result", changes["diff"])
            self.assertNotIn("user unstaged edit", changes["diff"])
            self.assertEqual(subprocess.run(["git", "-C", str(source), "status", "--porcelain"],
                                            check=True, capture_output=True, text=True).stdout,
                             source_status)
            self.assertEqual((source / ".git" / "index").read_bytes(), source_index)
            self.assertEqual(subprocess.run(["git", "-C", str(source), "branch", "--show-current"],
                                            check=True, capture_output=True, text=True).stdout.strip(), "main")
            workspace.remove_workspace(checkout)

    def test_local_worktree_resumes_task_branch_and_merges_new_user_edits(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            (source / "README.md").write_text("user initial edit\n", encoding="utf-8")
            resource = {"id": 12, "type": "local_directory", "url": str(source),
                        "executor_id": "exec-1", "execution_mode": "worktree"}
            first = workspace.prepare_workspace(resource, {"id": 8}, "first", root / "workspaces")
            first_path = Path(first["path"])
            (first_path / "README.md").write_text("agent first turn\n", encoding="utf-8")
            first_result = workspace.collect_changes(first)
            workspace.remove_workspace(first)

            (source / "user.txt").write_text("user follow-up\n", encoding="utf-8")
            continuation = workspace.prepare_workspace(
                resource, {"id": 8}, "second", root / "workspaces",
                resume=first_result,
            )
            continued = Path(continuation["path"])
            self.assertEqual(continuation["branch"], first_result["branch"])
            self.assertEqual((continued / "README.md").read_text(), "agent first turn\n")
            self.assertEqual((continued / "user.txt").read_text(), "user follow-up\n")
            (continued / "followup.txt").write_text("second turn\n", encoding="utf-8")
            result = workspace.collect_changes(continuation)
            self.assertIn("second turn", result["diff"])
            self.assertIn("user follow-up", result["diff"])
            self.assertEqual(subprocess.run(["git", "-C", str(source), "branch", "--show-current"],
                                            check=True, capture_output=True, text=True).stdout.strip(), "main")
            workspace.remove_workspace(continuation)

    def test_local_worktree_runs_for_distinct_tasks_concurrently(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            resource = {"id": 14, "type": "local_directory", "url": str(source),
                        "executor_id": "exec-1", "execution_mode": "worktree"}
            one = workspace.prepare_workspace(resource, {"id": 10}, "one", root / "workspaces")
            two = workspace.prepare_workspace(resource, {"id": 11}, "two", root / "workspaces")
            self.assertNotEqual(one["path"], two["path"])
            self.assertNotEqual(one["branch"], two["branch"])
            (Path(one["path"]) / "one.txt").write_text("task one\n", encoding="utf-8")
            (Path(two["path"]) / "two.txt").write_text("task two\n", encoding="utf-8")
            self.assertEqual(workspace.collect_changes(one)["changed_files"], ["one.txt"])
            self.assertEqual(workspace.collect_changes(two)["changed_files"], ["two.txt"])
            workspace.remove_workspace(one)
            workspace.remove_workspace(two)

    def test_local_worktree_rejects_symlinks_back_into_user_checkout(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            protected = source / "README.md"
            protected.write_text("keep me\n", encoding="utf-8")
            (source / "escape-link").symlink_to(source.parent, target_is_directory=True)
            subprocess.run(["git", "-C", str(source), "add", "README.md", "escape-link"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            resource = {"id": 15, "type": "local_directory", "url": str(source),
                        "executor_id": "exec-1", "execution_mode": "worktree"}
            with self.assertRaisesRegex(workspace.WorkspaceError, "符号链接"):
                workspace.prepare_workspace(resource, {"id": 12}, "symlink", root / "workspaces")
            self.assertEqual(protected.read_text(), "keep me\n")
            self.assertEqual((source / ".git" / "index").exists(), True)

    def test_local_worktree_requires_git_commit_and_enforces_untracked_file_limit(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            subprocess.run(["git", "init", str(source)], check=True, capture_output=True)
            resource = {"id": 16, "type": "local_directory", "url": str(source),
                        "executor_id": "exec-1", "execution_mode": "worktree"}
            with self.assertRaisesRegex(workspace.WorkspaceError, "尚无提交"):
                workspace.prepare_workspace(resource, {"id": 13}, "empty", root / "workspaces")
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("seed\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            for index in range(workspace._MAX_LOCAL_SNAPSHOT_FILES + 1):
                (source / f"untracked-{index}.txt").write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(workspace.WorkspaceError, "超过 2000 个"):
                workspace.prepare_workspace(resource, {"id": 13}, "oversized", root / "workspaces")

    def test_local_worktree_conflict_is_retained_for_recovery(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            resource = {"id": 13, "type": "local_directory", "url": str(source),
                        "executor_id": "exec-1", "execution_mode": "worktree"}
            first = workspace.prepare_workspace(resource, {"id": 9}, "first", root / "workspaces")
            first_path = Path(first["path"])
            (first_path / "README.md").write_text("agent version\n", encoding="utf-8")
            first_result = workspace.collect_changes(first)
            workspace.remove_workspace(first)
            (source / "README.md").write_text("user version\n", encoding="utf-8")

            with self.assertRaisesRegex(workspace.WorkspaceError, "冲突"):
                workspace.prepare_workspace(resource, {"id": 9}, "second", root / "workspaces",
                                           resume=first_result)
            retained = list((root / "workspaces").glob("local-task-9-second"))
            self.assertEqual(len(retained), 1)
            self.assertTrue((retained[0] / "README.md").exists())
            self.assertIn("<<<<<<<", (retained[0] / "README.md").read_text())
            (retained[0] / "README.md").write_text("user and agent reconciled\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(retained[0]), "add", "README.md"], check=True)
            retry = workspace.prepare_workspace(resource, {"id": 9}, "third", root / "workspaces",
                                                resume=first_result)
            self.assertEqual(Path(retry["path"]), retained[0])
            self.assertEqual((Path(retry["path"]) / "README.md").read_text(), "user and agent reconciled\n")
            workspace.remove_workspace(retry)

    def test_repository_url_and_ref_validation_fails_closed(self):
        self.assertEqual(workspace.validate_repository_url(
            "https://github.com/example/repo.git", resolver=resolver_for("140.82.112.4")),
            "https://github.com/example/repo.git")
        self.assertEqual(workspace.validate_repository_url(
            "git@github.com:example/repo.git", resolver=resolver_for("140.82.112.4")),
            "git@github.com:example/repo.git")
        for url, resolver in (
            ("file:///tmp/source", resolver_for("140.82.112.4")),
            ("https://github.com@evil.example/a.git", resolver_for("140.82.112.4")),
            ("https://github.com/a.git", resolver_for("127.0.0.1")),
            ("https://evil.example/a.git", resolver_for("140.82.112.4")),
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                workspace.validate_repository_url(url, resolver=resolver)
        self.assertEqual(workspace.validate_ref("release/v2.1"), "release/v2.1")
        for ref in ("--upload-pack=evil", "../main", "main..evil", "main//evil", "main\\n"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                workspace.validate_ref(ref)

    def test_checkout_is_per_run_and_returns_only_reviewable_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "seed"
            origin = root / "origin.git"
            source.mkdir()
            subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("baseline\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "remote", "add", "origin", str(origin)], check=True)
            subprocess.run(["git", "-C", str(source), "push", "origin", "main"], check=True, capture_output=True)

            real_git = workspace._git

            def local_clone_git(args, *, cwd=None, env=None, timeout=120):
                rewritten = [str(origin) if arg == "https://github.com/example/repo.git" else arg for arg in args]
                # Local file transport is permitted only inside this test adapter.
                rewritten = [arg for index, arg in enumerate(rewritten)
                             if arg != "protocol.file.allow=never"
                             and not (arg == "-c" and index + 1 < len(rewritten)
                                      and rewritten[index + 1] == "protocol.file.allow=never")]
                cache_path = rewritten[rewritten.index("--git-dir") + 1] if "fetch" in rewritten and "--git-dir" in rewritten else None
                if cache_path:
                    real_git(["--git-dir", cache_path, "config", "remote.origin.url", str(origin)])
                result = real_git(rewritten, cwd=cwd, env={**(env or {}), "GIT_ALLOW_PROTOCOL": "file:https:ssh"}, timeout=timeout)
                if cache_path:
                    real_git(["--git-dir", cache_path, "config", "remote.origin.url",
                              "https://github.com/example/repo.git"])
                if "clone" in rewritten and "--bare" in rewritten:
                    real_git(["--git-dir", rewritten[-1], "config", "remote.origin.url",
                              "https://github.com/example/repo.git"])
                return result

            item = {"id": 5, "project_id": 9}
            run_id = "run-5"
            checkout = workspace.prepare_workspace(
                {"id": 17, "type": "github_repo", "url": "https://github.com/example/repo.git", "ref": "main"},
                item, run_id, root / "workspaces", resolver=resolver_for("140.82.112.4"), git=local_clone_git,
            )
            self.assertEqual(checkout["branch"], "agentflow/task-5-run-5")
            repo = Path(checkout["path"])
            (repo / "src").mkdir()
            (repo / "src" / "new.txt").write_text("new implementation\n", encoding="utf-8")
            metadata = workspace.collect_changes(checkout, max_diff_bytes=100_000, git=local_clone_git)
            self.assertEqual(metadata["changed_files"], ["src/new.txt"])
            self.assertIn("new implementation", metadata["diff"])
            self.assertNotEqual(metadata["commit"], metadata["base_commit"])
            cache = next((root / "workspaces" / ".repos").glob("*.git"))
            self.assertIn("new implementation", subprocess.run(
                ["git", "--git-dir", str(cache), "show", f"{metadata['branch']}:src/new.txt"],
                check=True, capture_output=True, text=True).stdout)
            second = workspace.prepare_workspace(
                {"id": 17, "type": "github_repo", "url": "https://github.com/example/repo.git", "ref": "main"},
                {"id": 5, "project_id": 9}, "run-6", root / "workspaces",
                resolver=resolver_for("140.82.112.4"), git=local_clone_git,
            )
            self.assertNotEqual(checkout["path"], second["path"])
            self.assertFalse((Path(second["path"]) / "src" / "new.txt").exists())
            self.assertEqual((source / "README.md").read_text(encoding="utf-8"), "baseline\n")
            workspace.remove_workspace(checkout, git=local_clone_git)
            self.assertFalse(Path(checkout["path"]).exists())
            self.assertTrue(subprocess.run(
                ["git", "--git-dir", str(cache), "show-ref", "--verify",
                 f"refs/heads/{metadata['branch']}"], capture_output=True).returncode == 0)
            workspace.remove_workspace(second, git=local_clone_git)
            continuation = workspace.prepare_workspace(
                {"id": 17, "type": "github_repo", "url": "https://github.com/example/repo.git", "ref": "main"},
                item, "run-7", root / "workspaces", resolver=resolver_for("140.82.112.4"),
                git=local_clone_git, resume=metadata,
            )
            continued_repo = Path(continuation["path"])
            self.assertEqual(continuation["branch"], metadata["branch"])
            self.assertEqual((continued_repo / "src" / "new.txt").read_text(), "new implementation\n")
            (continued_repo / "followup.txt").write_text("continued branch\n", encoding="utf-8")
            next_result = workspace.collect_changes(continuation, max_diff_bytes=100_000, git=local_clone_git)
            self.assertIn("new implementation", next_result["diff"])
            self.assertIn("continued branch", next_result["diff"])
            self.assertEqual(next_result["branch"], metadata["branch"])
            workspace.remove_workspace(continuation, git=local_clone_git)

    def test_github_worktree_resume_reuses_dirty_workspace_left_by_crashed_executor(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root = Path(temp)
            source = root / "seed"
            origin = root / "origin.git"
            source.mkdir()
            subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("baseline\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "remote", "add", "origin", str(origin)], check=True)
            subprocess.run(["git", "-C", str(source), "push", "origin", "main"], check=True, capture_output=True)
            real_git = workspace._git

            def local_clone_git(args, *, cwd=None, env=None, timeout=120):
                rewritten = [str(origin) if arg == "https://github.com/example/repo.git" else arg for arg in args]
                rewritten = [arg for index, arg in enumerate(rewritten)
                             if arg != "protocol.file.allow=never"
                             and not (arg == "-c" and index + 1 < len(rewritten)
                                      and rewritten[index + 1] == "protocol.file.allow=never")]
                cache_path = (rewritten[rewritten.index("--git-dir") + 1]
                              if "fetch" in rewritten and "--git-dir" in rewritten else None)
                if cache_path:
                    real_git(["--git-dir", cache_path, "config", "remote.origin.url", str(origin)])
                result = real_git(rewritten, cwd=cwd,
                                  env={**(env or {}), "GIT_ALLOW_PROTOCOL": "file:https:ssh"}, timeout=timeout)
                if cache_path:
                    real_git(["--git-dir", cache_path, "config", "remote.origin.url",
                              "https://github.com/example/repo.git"])
                if "clone" in rewritten and "--bare" in rewritten:
                    real_git(["--git-dir", rewritten[-1], "config", "remote.origin.url",
                              "https://github.com/example/repo.git"])
                return result

            resource = {"id": 23, "type": "github_repo",
                        "url": "https://github.com/example/repo.git", "ref": "main"}
            root_path = root / "workspaces"
            first = workspace.prepare_workspace(resource, {"id": 21}, "first-run", root_path,
                                                resolver=resolver_for("140.82.112.4"), git=local_clone_git)
            first_path = Path(first["path"])
            (first_path / "partial.txt").write_text("preserve crash output\n", encoding="utf-8")
            resumed = workspace.prepare_workspace(resource, {"id": 21}, "retry-run", root_path,
                resolver=resolver_for("140.82.112.4"), git=local_clone_git,
                resume={"branch": first["branch"], "commit": first["base_commit"],
                        "base_commit": first["base_commit"]})
            self.assertEqual(Path(resumed["path"]), first_path)
            self.assertEqual((first_path / "partial.txt").read_text(), "preserve crash output\n")
            finalized_before_ack = workspace.collect_changes(resumed, git=local_clone_git)
            resumed_after_commit = workspace.prepare_workspace(
                resource, {"id": 21}, "retry-after-finalize", root_path,
                resolver=resolver_for("140.82.112.4"), git=local_clone_git,
                resume={"branch": first["branch"], "commit": first["base_commit"],
                        "base_commit": first["base_commit"]},
            )
            self.assertEqual(Path(resumed_after_commit["path"]), first_path)
            self.assertEqual(resumed_after_commit["commit"], finalized_before_ack["commit"])
            self.assertEqual((first_path / "partial.txt").read_text(), "preserve crash output\n")
            workspace.remove_workspace(resumed_after_commit, git=local_clone_git)

    def test_refuses_symlink_workspace_root_and_oversized_diff(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "target"
            target.mkdir()
            link = root / "link"
            link.symlink_to(target, target_is_directory=True)
            with self.assertRaises(ValueError):
                workspace.ensure_workspace_root(link)

            source, origin = root / "seed", root / "origin.git"
            source.mkdir()
            subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "test@example.invalid"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Test"], check=True)
            (source / "README.md").write_text("baseline\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(source), "add", "README.md"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-m", "seed"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "remote", "add", "origin", str(origin)], check=True)
            subprocess.run(["git", "-C", str(source), "push", "origin", "main"], check=True, capture_output=True)
            real_git = workspace._git

            def local_clone_git(args, *, cwd=None, env=None, timeout=120):
                rewritten = [str(origin) if arg == "https://github.com/example/repo.git" else arg for arg in args]
                rewritten = [arg for index, arg in enumerate(rewritten)
                             if arg != "protocol.file.allow=never"
                             and not (arg == "-c" and index + 1 < len(rewritten)
                                      and rewritten[index + 1] == "protocol.file.allow=never")]
                cache_path = rewritten[rewritten.index("--git-dir") + 1] if "fetch" in rewritten and "--git-dir" in rewritten else None
                if cache_path:
                    real_git(["--git-dir", cache_path, "config", "remote.origin.url", str(origin)])
                result = real_git(rewritten, cwd=cwd, env={**(env or {}), "GIT_ALLOW_PROTOCOL": "file:https:ssh"}, timeout=timeout)
                if cache_path:
                    real_git(["--git-dir", cache_path, "config", "remote.origin.url",
                              "https://github.com/example/repo.git"])
                if "clone" in rewritten and "--bare" in rewritten:
                    real_git(["--git-dir", rewritten[-1], "config", "remote.origin.url",
                              "https://github.com/example/repo.git"])
                return result

            checkout = workspace.prepare_workspace(
                {"id": 18, "type": "github_repo", "url": "https://github.com/example/repo.git", "ref": "main"},
                {"id": 6, "project_id": 10}, "run-6", root / "workspaces",
                resolver=resolver_for("140.82.112.4"), git=local_clone_git,
            )
            (Path(checkout["path"]) / "large.bin").write_bytes(b"x" * 2048)
            with self.assertRaises(workspace.WorkspaceError):
                workspace.collect_changes(checkout, max_diff_bytes=100, git=local_clone_git)


if __name__ == "__main__":
    unittest.main()
