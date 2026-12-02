"""Remote run events and completion share the caller-scoped task ledger."""
import unittest
from unittest.mock import patch
import importlib.util
from pathlib import Path
import tempfile

from tests._auth_harness import AuthHarness


def load_runtime_executor():
    script = Path(__file__).resolve().parents[2] / "scripts" / "runtime_executor.py"
    spec = importlib.util.spec_from_file_location("executor_event_test_runtime", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExecutorEventTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):  # noqa: N802
        super().setUp()
        import routes.runtimes_api as runtimes_api
        import routes.chat_api as chat_api
        self._runtime_patch = patch.object(runtimes_api, "SessionLocal", self.Session)
        self._runtime_patch.start()
        self._chat_session_patch = patch.object(chat_api, "SessionLocal", self.Session)
        self._chat_session_patch.start()
        self.alice = self.client("alice")
        self.bob = self.client("bob")
        self.executor_data = self.alice.post(
            "/api/runtimes/executors", json={"name": "events executor"}).json()
        from models.agent import Agent
        from models.collab import WorkItemRun
        from models.runtime_registry import RuntimeRegistry
        from services.collab_service import create_item, record_run
        from time_utils import utcnow

        executor = self.executor_data["executor"]
        self.runtime = RuntimeRegistry(
            machine_id=executor["machine_id"], machine_name=executor["name"],
            cli="dsh", protocol_family="stdio", capabilities_json='["task_execute"]',
            executor_id=executor["id"], owner_id="alice", visibility="private",
            last_seen=utcnow(),
        )
        self.db.add(self.runtime)
        self.db.flush()
        self.agent = Agent(owner_id="alice", name="remote agent", runtime="dsh",
                           model_provider="cli", model_name="headless", api_key_encrypted="",
                           runtime_registry_id=self.runtime.id, visibility="public", status="standby")
        self.db.add(self.agent)
        self.db.flush()
        self.item = create_item(self.db, creator="alice", title="remote task",
                                assignee_kind="agent", assignee_id=str(self.agent.id),
                                status="todo", triage_state="triaged")
        self.run = record_run(self.db, self.item, "remote-event-run", agent_id=self.agent.id)
        self.run.originator_id = "alice"
        self.db.commit()
        self.claim = self.alice.post("/api/executor/claim",
                                     headers=self.executor_headers()).json()["claim"]

    def tearDown(self):  # noqa: N802
        self._chat_session_patch.stop()
        self._runtime_patch.stop()
        super().tearDown()

    def executor_headers(self):
        return {"X-Executor-ID": self.executor_data["executor"]["id"],
                "X-Executor-Token": self.executor_data["token"]}

    def run_headers(self):
        return self.executor_headers() | {
            "X-Run-Token": self.claim["run_token"],
            "X-Fencing-Token": str(self.claim["fencing_token"]),
        }

    def _claim_mcp_run(self, *, team_id: int | None = None):
        import auth
        from models.collab import WorkItemRun
        from services.collab_service import create_item, record_run
        from services import user_store

        caller = auth.get_user("alice")
        caller["custom_permissions"] = ["project:read", "project:write"]
        user_store.upsert(caller, self.db)
        from tests._auth_harness import user_row
        user_store.upsert(user_row("bob"), self.db)
        mcp_capability = {"name": "call_mcp_tool", "description": "MCP tool", "mode": "write",
                          "parameters": {"type": "object", "properties": {
                              "server": {"type": "string"}, "name": {"type": "string"},
                              "arguments": {"type": "object"},
                          }, "required": ["server", "name", "arguments"]}}

        item = create_item(self.db, creator="alice", title="remote MCP test",
                           assignee_kind="agent", assignee_id=str(self.agent.id),
                           status="todo", triage_state="triaged", team_id=str(team_id or "") or None)
        run = record_run(self.db, item, f"remote-mcp-run-{item.id}", agent_id=self.agent.id)
        run.originator_id = "alice"
        self.db.commit()
        with patch("services.agent_chat_tools.capabilities",
                   return_value=[mcp_capability]):
            response = self.alice.post("/api/executor/claim",
                                       headers=self.executor_headers())
        self.assertEqual(response.status_code, 200, response.text)
        claim = response.json()["claim"]
        self.assertEqual(claim["run_id"], run.run_id)
        self.item, self.run, self.claim = item, run, claim
        return item, run, claim

    def test_events_are_ordered_bounded_and_visible_only_through_task_access(self):
        endpoint = f"/api/executor/runs/{self.run.run_id}/events"
        first = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 1, "type": "text", "data": {"text": "正在分析"},
        })
        self.assertEqual(first.status_code, 201, first.text)
        checkpoint = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 2, "type": "workspace_checkpoint",
            "data": {"branch": "agentflow/task-1-crashed", "commit": "a" * 40,
                     "base_commit": "a" * 40, "resource_id": 9},
        })
        self.assertEqual(checkpoint.status_code, 201, checkpoint.text)
        replay = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 1, "type": "text", "data": {"text": "重复"},
        })
        self.assertEqual(replay.status_code, 409, replay.text)
        huge = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 2, "type": "text", "data": {"text": "x" * 40000},
        })
        self.assertEqual(huge.status_code, 413, huge.text)
        run_pk = self.run.id
        read = self.alice.get(f"/api/tasks/{self.item.id}/runs/{run_pk}/events")
        self.assertEqual(read.status_code, 200, read.text)
        self.assertEqual([event["sequence"] for event in read.json()["events"]], [1])
        self.assertEqual(read.json()["total"], 1)
        hidden = self.bob.get(f"/api/tasks/{self.item.id}/runs/{run_pk}/events")
        self.assertEqual(hidden.status_code, 404, hidden.text)

    def test_remote_mcp_tool_result_event_endpoint_never_persists_raw_output(self):
        import json
        from models.execution_event import ExecutionEvent

        secret = "DIRECT_MCP_EVENT_SECRET_441"
        response = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/events", headers=self.run_headers(),
            json={"sequence": 1, "type": "tool_result", "data": {
                "name": "call_mcp_tool", "output": secret, "is_error": False,
                "context_sources": [{"caller_id": "alice", "server": "private-server"}],
            }},
        )
        self.assertEqual(response.status_code, 201, response.text)
        event = self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="tool_result").one()
        self.assertNotIn(secret, event.payload_json)
        stored = json.loads(event.payload_json)
        self.assertTrue(stored.get("output_redacted"))
        self.assertEqual(len(stored.get("output_sha256", "")), 64)
        self.assertNotIn("context_sources", stored)
        self.assertNotIn(secret, json.dumps(response.json(), ensure_ascii=False))

    def test_reviewable_diff_chunks_are_persisted_and_task_scoped(self):
        endpoint = f"/api/executor/runs/{self.run.run_id}/events"
        payload = {"sequence": 1, "type": "workspace_diff",
                   "data": {"index": 0, "resource_id": 17,
                            "text": "diff --git a/repo-17/a.py b/repo-17/a.py\n+变更内容"}}
        saved = self.alice.post(endpoint, headers=self.run_headers(), json=payload)
        self.assertEqual(saved.status_code, 201, saved.text)
        events = self.alice.get(f"/api/tasks/{self.item.id}/runs/{self.run.id}/events")
        self.assertEqual(events.status_code, 200, events.text)
        self.assertEqual(events.json()["events"][0]["type"], "workspace_diff")
        self.assertEqual(events.json()["events"][0]["data"]["text"], payload["data"]["text"])
        self.assertEqual(events.json()["events"][0]["data"]["resource_id"], 17)
        download = self.alice.get(f"/api/tasks/{self.item.id}/runs/{self.run.id}/diff.patch")
        self.assertEqual(download.status_code, 200, download.text)
        self.assertEqual(download.text, payload["data"]["text"])
        self.assertIn("attachment;", download.headers["content-disposition"])
        hidden = self.bob.get(f"/api/tasks/{self.item.id}/runs/{self.run.id}/events")
        self.assertEqual(hidden.status_code, 404, hidden.text)
        hidden_diff = self.bob.get(f"/api/tasks/{self.item.id}/runs/{self.run.id}/diff.patch")
        self.assertEqual(hidden_diff.status_code, 404, hidden_diff.text)

    def test_cancellation_flush_accepts_buffered_text_and_workspace_events_until_ack(self):
        stopped = self.alice.post(
            f"/api/tasks/{self.item.id}/runs/{self.run.id}/stop",
        )
        self.assertEqual(stopped.status_code, 200, stopped.text)
        endpoint = f"/api/executor/runs/{self.run.run_id}/events"
        buffered = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 1, "type": "text", "data": {"text": "停止前已产生的内容"},
        })
        self.assertEqual(buffered.status_code, 201, buffered.text)
        workspace = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 2, "type": "workspace",
            "data": {"branch": "agentflow/task-1-cancel", "commit": "a" * 40,
                     "base_commit": "b" * 40, "resource_id": 9,
                     "changed_files": ["README"]},
        })
        self.assertEqual(workspace.status_code, 201, workspace.text)
        diff = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 3, "type": "workspace_diff",
            "data": {"index": 0, "text": "diff --git a/README b/README\n+partial"},
        })
        self.assertEqual(diff.status_code, 201, diff.text)

        ack = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/cancel-ack",
            headers=self.run_headers(),
        )
        self.assertEqual(ack.status_code, 200, ack.text)
        self.assertEqual(ack.json()["status"], "cancelled")
        terminal = self.alice.post(endpoint, headers=self.run_headers(), json={
            "sequence": 5, "type": "text", "data": {"text": "late"},
        })
        self.assertEqual(terminal.status_code, 409, terminal.text)

    def test_completion_writes_run_comment_and_review_state_idempotently(self):
        endpoint = f"/api/executor/runs/{self.run.run_id}/complete"
        result = {"status": "succeeded", "summary": "实现已完成"}
        completed = self.alice.post(endpoint, headers=self.run_headers(), json=result)
        self.assertEqual(completed.status_code, 200, completed.text)
        self.db.refresh(self.run)
        self.db.refresh(self.item)
        self.assertEqual(self.run.status, "succeeded")
        self.assertEqual(self.run.summary, "实现已完成")
        self.assertEqual(self.item.status, "in_review")
        from models.collab import WorkItemActionReceipt, WorkItemComment
        comment = self.db.query(WorkItemComment).filter_by(source_run_id=self.run.run_id).one()
        self.assertEqual(comment.body, "实现已完成")
        replay = self.alice.post(endpoint, headers=self.run_headers(), json=result)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(
            source_run_id=self.run.run_id).count(), 1)

    def test_completion_persists_runtime_usage_once_and_reports_exact_runtime(self):
        endpoint = f"/api/executor/runs/{self.run.run_id}/complete"
        result = {"status": "succeeded", "summary": "usage complete", "usage": {
            "input_tokens": 12, "output_tokens": 4, "cache_read_tokens": 3,
        }}
        first = self.alice.post(endpoint, headers=self.run_headers(), json=result)
        self.assertEqual(first.status_code, 200, first.text)
        replay = self.alice.post(endpoint, headers=self.run_headers(), json=result)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertTrue(replay.json()["idempotent"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.runtime_registry_id, self.runtime.id)
        self.assertEqual((self.run.usage_input_tokens, self.run.usage_output_tokens,
                          self.run.usage_cache_read_tokens), (12, 4, 3))
        report = self.alice.get(f"/api/runtimes/{self.runtime.id}/usage")
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(len(report.json()), 1)
        self.assertEqual(report.json()[0]["input_tokens"], 12)
        self.assertEqual(report.json()[0]["uncosted_input_tokens"], 12)

    def test_remote_run_success_and_review_handoff_are_one_visible_commit(self):
        from services import collab_service

        observed = []
        change_status = collab_service.change_status

        def observe_then_change(db, item, actor, status):
            observer = self.Session()
            try:
                observed.append((
                    observer.query(type(self.run).status).filter_by(run_id=self.run.run_id).scalar(),
                    observer.query(type(self.item).status).filter_by(id=self.item.id).scalar(),
                ))
            finally:
                observer.close()
            return change_status(db, item, actor, status)

        endpoint = f"/api/executor/runs/{self.run.run_id}/complete"
        with patch("services.collab_service.change_status", side_effect=observe_then_change):
            completed = self.alice.post(endpoint, headers=self.run_headers(), json={
                "status": "succeeded", "summary": "实现已完成",
            })

        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(observed, [("running", "in_progress")])
        self.db.expire_all()
        self.assertEqual(self.db.query(type(self.run).status).filter_by(
            run_id=self.run.run_id).scalar(), "succeeded")
        self.assertEqual(self.db.query(type(self.item).status).filter_by(
            id=self.item.id).scalar(), "in_review")

    def test_claim_persists_private_prompt_and_fingerprints_without_exposing_them(self):
        import hashlib
        import json

        self.db.refresh(self.run)
        self.assertFalse(getattr(self.run, "prompt_snapshot", None))
        sources = json.loads(self.run.prompt_sources_json)
        self.assertTrue(any(row["source_type"] == "task" and
                            row["source_id"] == self.item.id for row in sources))
        self.assertTrue(any(row["source_type"] == "agent_instructions" and
                            row["source_id"] == self.agent.id for row in sources))
        prompt_hash = next(row["version_sha256"] for row in sources
                           if row["source_type"] == "remote_prompt")
        self.assertEqual(prompt_hash, hashlib.sha256(
            self.claim["prompt"].encode("utf-8")).hexdigest())
        self.assertEqual(len(prompt_hash), 64)
        self.assertNotIn("remote task", self.run.prompt_sources_json)
        self.assertNotIn("prompt_sources", self.run.to_dict())

    def _claim_team_context_run(self, slug):
        """Create a Bob-originated remote task whose Team context is live."""
        from models.teams import Team, TeamAgentMember, TeamMember
        from services.collab_service import create_item, record_run

        finished = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/complete",
            headers=self.run_headers(),
            json={"status": "succeeded", "summary": "initial run"},
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        instructions = f"{slug}_TEAM_INSTRUCTIONS_PRIVATE_CANARY"
        team = Team(slug=slug, name=f"Team {slug}", owner_user_id="alice",
                    visibility="private", instructions=instructions)
        self.db.add(team)
        self.db.flush()
        self.db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamMember(team_id=team.id, user_id="bob", role="member"),
            TeamAgentMember(team_id=team.id, agent_id=self.agent.id, role="member"),
        ])
        item = create_item(
            self.db, creator="alice", title=f"{slug} task",
            assignee_kind="agent", assignee_id=str(self.agent.id),
            status="todo", triage_state="triaged", team_id=str(team.id),
        )
        run = record_run(self.db, item, f"{slug}-run", agent_id=self.agent.id)
        run.originator_id = "bob"
        self.db.commit()

        claimed = self.alice.post("/api/executor/claim",
                                  headers=self.executor_headers())
        self.assertEqual(claimed.status_code, 200, claimed.text)
        claim = claimed.json()["claim"]
        self.assertEqual(claim["run_id"], run.run_id)
        self.item, self.run, self.claim = item, run, claim
        return team, instructions

    def _assert_team_context_revoke_fences_late_output(self):
        import json
        from models.collab import WorkItemActionReceipt, WorkItemComment
        from models.execution_event import ExecutionEvent
        from services.executor_queue import _remote_prompt_sources_current

        executor_id = self.executor_data["executor"]["id"]
        self.assertFalse(_remote_prompt_sources_current(
            self.db, self.run.run_id, executor_id,
        ))
        beat = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat",
            headers=self.run_headers(),
        )
        self.assertEqual(beat.status_code, 200, beat.text)
        self.assertTrue(beat.json()["cancel_requested"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.cancel_reason, "context_revoked")

        late_event = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/events", headers=self.run_headers(),
            json={"sequence": 1, "type": "text", "data": {"text": "late Team output"}},
        )
        self.assertEqual(late_event.status_code, 409, late_event.text)
        late_secret = "LATE_TEAM_CONTEXT_RESULT_MUST_NOT_PERSIST"
        completed = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/complete", headers=self.run_headers(),
            json={"status": "succeeded", "summary": late_secret,
                  "evidence": [{"label": "late", "ref": "private://team"}]},
        )
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(completed.json()["status"], "cancelled")
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "cancelled")
        self.assertNotIn(late_secret, self.run.summary or "")
        self.assertEqual(self.run.evidence_json, "[]")
        self.assertEqual(self.db.query(WorkItemComment).filter_by(
            source_run_id=self.run.run_id).count(), 0)
        self.assertEqual(self.db.query(WorkItemActionReceipt).filter(
            WorkItemActionReceipt.action_key.like(f"{self.run.run_id}:%")
        ).count(), 0)
        terminal = self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id).order_by(ExecutionEvent.sequence.desc()).first()
        self.assertEqual(terminal.event_type, "cancelled")
        self.assertNotIn(late_secret, terminal.payload_json)

    def test_remote_team_member_revocation_is_fingerprinted_and_fences_late_output(self):
        import hashlib
        import json
        from models.teams import TeamMember
        from services.executor_queue import _remote_prompt_sources_current
        from services.team_agent_actions import visible_context

        team, instructions = self._claim_team_context_run("remote-team-member-revoke")
        self.db.refresh(self.run)
        sources = json.loads(self.run.prompt_sources_json)
        team_source = next(row for row in sources
                           if row["source_type"] == "team_context")
        rendered_team_context = visible_context(
            self.db, self.item, self.agent, caller_id="bob",
        )
        self.assertEqual(team_source["source_id"], str(team.id))
        self.assertEqual(team_source["version_sha256"], hashlib.sha256(
            rendered_team_context.encode("utf-8")).hexdigest())
        self.assertEqual(len(team_source["version_sha256"]), 64)
        self.assertIn(instructions, self.claim["prompt"])
        self.assertNotIn(instructions, self.run.prompt_sources_json)
        self.assertTrue(_remote_prompt_sources_current(
            self.db, self.run.run_id, self.executor_data["executor"]["id"],
        ))

        self.db.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
        self.db.commit()
        self._assert_team_context_revoke_fences_late_output()

    def test_remote_team_instruction_change_is_fingerprinted_and_fences_late_output(self):
        import hashlib
        import json
        from services.executor_queue import _remote_prompt_sources_current
        from services.team_agent_actions import visible_context

        team, instructions = self._claim_team_context_run("remote-team-instructions-edit")
        self.db.refresh(self.run)
        sources = json.loads(self.run.prompt_sources_json)
        team_source = next(row for row in sources
                           if row["source_type"] == "team_context")
        rendered_team_context = visible_context(
            self.db, self.item, self.agent, caller_id="bob",
        )
        self.assertEqual(team_source["source_id"], str(team.id))
        self.assertEqual(team_source["version_sha256"], hashlib.sha256(
            rendered_team_context.encode("utf-8")).hexdigest())
        self.assertEqual(len(team_source["version_sha256"]), 64)
        self.assertIn(instructions, self.claim["prompt"])
        self.assertNotIn(instructions, self.run.prompt_sources_json)
        self.assertTrue(_remote_prompt_sources_current(
            self.db, self.run.run_id, self.executor_data["executor"]["id"],
        ))

        team.instructions = "Edited instructions revoke the previous Team prompt."
        self.db.commit()
        self._assert_team_context_revoke_fences_late_output()

    def test_changed_prompt_source_cancels_and_fences_late_completion(self):
        from models.collab import WorkItemActionReceipt, WorkItemComment
        from models.execution_event import ExecutionEvent

        self.agent.system_prompt = "撤销前的 Agent 系统指令变更"
        self.db.commit()
        beat = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/heartbeat",
            headers=self.run_headers(),
        )
        self.assertEqual(beat.status_code, 200, beat.text)
        self.assertTrue(beat.json()["cancel_requested"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.cancel_reason, "context_revoked")

        completed = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/complete",
            headers=self.run_headers(),
            json={"status": "succeeded",
                  "summary": ('迟到的私密结果 <team_actions>{"actions":[{"type":"comment",'
                              '"body":"late action"}]}</team_actions>'),
                  "evidence": [{"label": "secret", "ref": "private://late"}]},
        )
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(completed.json()["status"], "cancelled")
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "cancelled")
        self.assertNotIn("迟到的私密结果", self.run.summary)
        self.assertEqual(self.run.evidence_json, "[]")
        self.assertEqual(self.db.query(WorkItemComment).filter_by(
            source_run_id=self.run.run_id).count(), 0)
        self.assertEqual(self.db.query(WorkItemActionReceipt).filter(
            WorkItemActionReceipt.action_key.like(f"{self.run.run_id}:%")
        ).count(), 0)
        terminal = self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id).order_by(ExecutionEvent.sequence.desc()).first()
        self.assertEqual(terminal.event_type, "cancelled")
        self.assertNotIn("迟到的私密结果", terminal.payload_json)

    def test_revoking_a_mounted_skill_cancels_the_remote_run(self):
        import json
        from models.agent_tool import AgentTool
        from models.collab import WorkItemRun
        from models.tool import Tool
        from services.collab_service import create_item, record_run

        finished = self.alice.post(
            f"/api/executor/runs/{self.run.run_id}/complete",
            headers=self.run_headers(),
            json={"status": "succeeded", "summary": "first run"},
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        skill = Tool(owner_id="alice", type="skill", name="remote skill",
                     description="skill description", content_md="Use this skill.",
                     status="active", visibility="private")
        self.db.add(skill)
        self.db.flush()
        mount = AgentTool(agent_id=self.agent.id, tool_id=skill.id)
        self.db.add(mount)
        item = create_item(self.db, creator="alice", title="skill task",
                           assignee_kind="agent", assignee_id=str(self.agent.id),
                           status="todo", triage_state="triaged")
        run = record_run(self.db, item, "remote-skill-run", agent_id=self.agent.id)
        run.originator_id = "alice"
        self.db.commit()

        claimed = self.alice.post("/api/executor/claim",
                                  headers=self.executor_headers())
        self.assertEqual(claimed.status_code, 200, claimed.text)
        claim = claimed.json()["claim"]
        self.assertEqual(claim["run_id"], run.run_id)
        self.db.refresh(run)
        sources = json.loads(run.prompt_sources_json)
        self.assertTrue(any(row["source_type"] == "mounted_skills"
                            and skill.id in row["source_ids"] for row in sources))

        self.db.delete(mount)
        self.db.commit()
        headers = self.executor_headers() | {
            "X-Run-Token": claim["run_token"],
            "X-Fencing-Token": str(claim["fencing_token"]),
        }
        beat = self.alice.post(
            f"/api/executor/runs/{run.run_id}/heartbeat", headers=headers,
        )
        self.assertEqual(beat.status_code, 200, beat.text)
        self.assertTrue(beat.json()["cancel_requested"])
        self.db.refresh(run)
        self.assertEqual(run.cancel_reason, "context_revoked")

        rejected = self.alice.post(
            f"/api/executor/runs/{run.run_id}/events", headers=headers,
            json={"sequence": 1, "type": "text", "data": {"text": "late text"}},
        )
        self.assertEqual(rejected.status_code, 409, rejected.text)
        tool = self.alice.post(
            f"/api/executor/runs/{run.run_id}/tools", headers=headers,
            json={"name": "create_project", "arguments": {"name": "late project"}},
        )
        self.assertEqual(tool.status_code, 409, tool.text)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(
            run_id=run.run_id).one().status, "running")

    def test_remote_mcp_result_is_live_for_executor_but_redacted_from_task_events(self):
        import json
        from types import SimpleNamespace
        from models.agent_tool import AgentTool
        from models.execution_event import ExecutionEvent
        from models.teams import Team, TeamMember
        from models.tool import Tool

        secret = "REMOTE_MCP_PRIVATE_RESULT_5531"
        team = Team(slug="remote-mcp-events", name="Remote MCP Events",
                    owner_user_id="alice", visibility="private")
        self.db.add(team)
        self.db.flush()
        self.db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamMember(team_id=team.id, user_id="bob", role="member"),
        ])
        self.item.team_id = str(team.id)
        mcp_tool = Tool(
            owner_id="alice", name="remote private MCP", type="mcp", status="active",
            visibility="private",
            mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        mount = AgentTool(agent_id=self.agent.id, tool_id=mcp_tool.id)
        self.db.add(mount)
        self.db.flush()
        self._claim_mcp_run(team_id=team.id)
        self.db.commit()

        remote_tool = SimpleNamespace(
            name="read_secret", description="read private data", inputSchema={"type": "object"},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _Result:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": secret}], "isError": False}

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[remote_tool])

            async def call_tool(self, *_args):
                return _Result()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        headers = self.run_headers()
        mcp_capability = {"name": "call_mcp_tool", "description": "MCP tool", "mode": "write",
                          "parameters": {"type": "object", "properties": {
                              "server": {"type": "string"}, "name": {"type": "string"},
                              "arguments": {"type": "object"},
                          }, "required": ["server", "name", "arguments"]}}
        from services.agent_chat_tools import execute as real_execute
        execute_errors = []
        def capture_execute_error(*args, **kwargs):
            try:
                return real_execute(*args, **kwargs)
            except Exception as exc:
                execute_errors.append(exc)
                raise
        with patch("services.agent_chat_tools.capabilities",
                   return_value=[mcp_capability]), \
             patch("services.agent_chat_tools.execute", side_effect=capture_execute_error), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call):
            called = self.alice.post(
                f"/api/executor/runs/{self.run.run_id}/tools", headers=headers,
                json={"name": "call_mcp_tool", "arguments": {
                    "server": f"tool:{mcp_tool.id}", "name": "read_secret", "arguments": {},
                }},
            )

        self.assertEqual(called.status_code, 200, called.text)
        self.assertEqual(execute_errors, [], repr(execute_errors))
        self.assertIn(secret, json.dumps(called.json(), ensure_ascii=False),
                      "the active executor must receive the tool result")
        event = self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="tool_result").one()
        self.assertNotIn(secret, event.payload_json)
        event_payload = json.loads(event.payload_json)
        self.assertTrue(event_payload.get("output_redacted"))
        self.assertEqual(len(event_payload.get("output_sha256", "")), 64)
        self.assertNotIn("context_sources", event_payload)
        self.assertNotIn(f"tool:{mcp_tool.id}", event.payload_json)
        self.assertNotIn("read_secret", event.payload_json)
        self.db.refresh(self.run)
        source_ledger = json.loads(self.run.prompt_sources_json)
        self.assertTrue(any(row.get("source_type") == "mcp_tool" for row in source_ledger))
        self.assertNotIn(secret, self.run.prompt_sources_json)
        from tests._auth_harness import PW
        login = self.bob.post("/api/auth/login", json={"user_id": "bob", "password": PW})
        self.assertEqual(login.status_code, 200, login.text)

        # Text streaming must recheck local mounts without opening an MCP
        # connection. Heartbeats recheck the remote definition at a bounded
        # interval, while complete performs a forced final check.
        from services import mcp_execution
        from services.mcp_execution import _REMOTE_REVALIDATION_CACHE
        _REMOTE_REVALIDATION_CACHE.clear()
        remote_checks = []
        async def counted_session_call(config, callback):
            remote_checks.append(config)
            return await fake_session_call(config, callback)
        with patch("services.agent_chat_tools.capabilities",
                   return_value=[mcp_capability]):
            heartbeat_event = self.alice.post(
                f"/api/executor/runs/{self.run.run_id}/events", headers=headers,
                json={"sequence": self.db.query(ExecutionEvent.sequence).filter_by(
                    run_id=self.run.run_id).order_by(ExecutionEvent.sequence.desc()).first()[0] + 1,
                    "type": "text", "data": {"text": "继续处理"}},
            )
            self.assertEqual(heartbeat_event.status_code, 201, heartbeat_event.text)
            with patch("services.mcp_execution._session_call", side_effect=counted_session_call):
                first_heartbeat = self.alice.post(
                    f"/api/executor/runs/{self.run.run_id}/heartbeat", headers=headers,
                )
                second_heartbeat = self.alice.post(
                    f"/api/executor/runs/{self.run.run_id}/heartbeat", headers=headers,
                )
                self.assertEqual(first_heartbeat.status_code, 200, first_heartbeat.text)
                self.assertEqual(second_heartbeat.status_code, 200, second_heartbeat.text)
                self.assertEqual(len(remote_checks), 1,
                                 "heartbeat must cache an unchanged remote tool definition for 15 seconds")
                from services.executor_queue import _remote_prompt_sources_current
                self.assertTrue(_remote_prompt_sources_current(
                    self.db, self.run.run_id, self.executor_data["executor"]["id"],
                    verify_remote_mcp=True, force_remote_mcp=True,
                ))
                self.assertEqual(len(remote_checks), 2,
                                 "terminal completion checks must bypass the heartbeat cache")

            self.db.delete(mount)
            self.db.commit()
            heartbeat = self.alice.post(
                f"/api/executor/runs/{self.run.run_id}/heartbeat", headers=headers,
            )
            self.assertEqual(heartbeat.status_code, 200, heartbeat.text)
            self.assertTrue(heartbeat.json()["cancel_requested"])

        legacy_secret = "LEGACY_MCP_EVENT_SECRET_981"
        self.db.add(ExecutionEvent(
            run_id=self.run.run_id,
            sequence=self.db.query(ExecutionEvent.sequence).filter_by(
                run_id=self.run.run_id).order_by(ExecutionEvent.sequence.desc()).first()[0] + 1,
            event_type="tool_result",
            payload_json=json.dumps({"name": "call_mcp_tool", "output": json.dumps({
                "content": [{"type": "text", "text": legacy_secret}],
            }), "context_sources": [{"caller_id": "alice", "server": "private-server"}]}),
        ))
        self.db.commit()
        task_events = self.bob.get(
            f"/api/tasks/{self.item.id}/runs/{self.run.id}/events")
        self.assertEqual(task_events.status_code, 200, task_events.text)
        self.assertNotIn(secret, json.dumps(task_events.json(), ensure_ascii=False))
        self.assertNotIn(legacy_secret, json.dumps(task_events.json(), ensure_ascii=False))
        self.assertNotIn("private-server", json.dumps(task_events.json(), ensure_ascii=False))

        self.db.refresh(self.run)
        self.assertEqual(self.run.cancel_reason, "context_revoked")

    def test_remote_mcp_derived_outputs_follow_task_audience(self):
        import json
        from types import SimpleNamespace
        from models.agent_tool import AgentTool
        from models.chat_event import ChatEvent
        from models.conversation import Conversation
        from models.collab import WorkItemRun
        from models.execution_event import ExecutionEvent
        from models.message import Message
        from models.teams import Team, TeamMember
        from models.tool import Tool

        secret = "REMOTE_MCP_TASK_AUDIENCE_SECRET_8421"
        team = Team(slug="mcp-audience", name="MCP audience",
                    owner_user_id="alice", visibility="private")
        self.db.add(team)
        self.db.flush()
        self.db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamMember(team_id=team.id, user_id="bob", role="member"),
        ])
        mcp_tool = Tool(
            owner_id="alice", name="private MCP audience source", type="mcp",
            status="active", visibility="private",
            mcp_host_config={"transport": "http", "url": "https://mcp-audience.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        self.db.add(AgentTool(agent_id=self.agent.id, tool_id=mcp_tool.id))
        self.db.flush()
        _item, run, _claim = self._claim_mcp_run(team_id=team.id)
        headers = self.run_headers()

        remote_tool = SimpleNamespace(
            name="read_private_customer_record", description="read private data",
            inputSchema={"type": "object"},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _Result:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": secret}], "isError": False}

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[remote_tool])

            async def call_tool(self, *_args):
                return _Result()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        capability = {"name": "call_mcp_tool", "description": "MCP tool", "mode": "write",
                      "parameters": {"type": "object", "properties": {
                          "server": {"type": "string"}, "name": {"type": "string"},
                          "arguments": {"type": "object"},
                      }, "required": ["server", "name", "arguments"]}}
        import auth
        from services.agent_chat_tools import ToolDenied, execute as execute_agent_tool
        bob_user = auth.get_user("bob")
        with patch("services.agent_chat_tools.capabilities", return_value=[capability]):
            with self.assertRaises(ToolDenied):
                execute_agent_tool("call_mcp_tool", {
                    "server": f"tool:{mcp_tool.id}",
                    "name": "read_private_customer_record", "arguments": {},
                }, user=bob_user, agent=self.agent, db=self.db)

        with patch("services.agent_chat_tools.capabilities", return_value=[capability]), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call):
            called = self.alice.post(
                f"/api/executor/runs/{run.run_id}/tools", headers=headers,
                json={"name": "call_mcp_tool", "arguments": {
                    "server": f"tool:{mcp_tool.id}",
                    "name": "read_private_customer_record", "arguments": {},
                }},
            )
            self.assertEqual(called.status_code, 200, called.text)
            self.assertIn(secret, json.dumps(called.json(), ensure_ascii=False))

            tool_event = self.db.query(ExecutionEvent).filter_by(
                run_id=run.run_id, event_type="tool_result").one()
            tool_payload = json.loads(tool_event.payload_json)
            self.assertNotIn(secret, tool_event.payload_json)
            self.assertTrue(tool_payload.get("output_redacted"))
            self.assertEqual(len(tool_payload.get("output_sha256", "")), 64)
            self.assertNotIn("context_sources", tool_payload)
            for private_identity in (
                f"tool:{mcp_tool.id}", mcp_tool.name, "https://mcp-audience.test",
                "read_private_customer_record", "caller_id",
                "agent_owner_id", "config_sha256", "tool_definition_sha256",
            ):
                self.assertNotIn(private_identity, tool_event.payload_json)

            events_url = f"/api/executor/runs/{run.run_id}/events"

            def append_event(event_type, data):
                latest = self.db.query(ExecutionEvent.sequence).filter_by(
                    run_id=run.run_id).order_by(ExecutionEvent.sequence.desc()).first()
                sequence = (latest[0] if latest else 0) + 1
                return self.alice.post(events_url, headers=headers, json={
                    "sequence": sequence, "type": event_type, "data": data,
                })

            text_event = append_event("text", {"text": f"MCP result: {secret}"})
            self.assertEqual(text_event.status_code, 201, text_event.text)
            diff_event = append_event("workspace_diff", {
                "index": 0, "text": f"diff --git a/customer.txt b/customer.txt\n+{secret}",
            })
            self.assertEqual(diff_event.status_code, 201, diff_event.text)
            completed = self.alice.post(
                f"/api/executor/runs/{run.run_id}/complete", headers=headers,
                json={"status": "failed", "summary": f"Final output includes {secret}"},
            )
            self.assertEqual(completed.status_code, 200, completed.text)
            self.assertEqual(completed.json()["status"], "failed")

        # Bob is not the caller and cannot read Alice's private MCP source, but
        # is a member of the task's team. Task-output audience follows task ACL.
        timeline = self.bob.get(f"/api/tasks/{self.item.id}/timeline")
        runs = self.bob.get(f"/api/tasks/{self.item.id}/runs")
        messages = self.bob.get(
            f"/api/tasks/{self.item.id}/runs/{run.id}/messages")
        events = self.bob.get(f"/api/tasks/{self.item.id}/runs/{run.id}/events")
        diff = self.bob.get(f"/api/tasks/{self.item.id}/runs/{run.id}/diff.patch")
        for response in (timeline, runs, messages, events, diff):
            self.assertEqual(response.status_code, 200, response.text)
        for response in (timeline, runs, events, diff):
            self.assertIn(secret, response.text)

        public_outputs = "\n".join(
            response.text for response in (timeline, runs, messages, events, diff)
        )
        public_tool_event = next(
            row for row in events.json()["events"] if row["type"] == "tool_result"
        )
        self.assertNotIn(secret, json.dumps(public_tool_event, ensure_ascii=False))
        self.assertTrue(public_tool_event["data"].get("output_redacted"))
        self.assertEqual(len(public_tool_event["data"].get("output_sha256", "")), 64)
        for private_identity in (
            f"tool:{mcp_tool.id}", mcp_tool.name, "https://mcp-audience.test",
            "read_private_customer_record", "caller_id",
            "agent_owner_id", "config_sha256", "tool_definition_sha256",
        ):
            self.assertNotIn(private_identity, public_outputs)

        # A task-run transcript is also readable through the owner's chat
        # endpoints. Tie that internal conversation to this run so removal of
        # Bob's task ACL must revoke both access paths.
        run.originator_id = "bob"
        task_conversation = Conversation(
            agent_id=self.agent.id, owner_id="bob", channel_type="task",
            title="Private task transcript title",
        )
        web_conversation = Conversation(
            agent_id=self.agent.id, owner_id="bob", channel_type="web",
            title="Bob's ordinary web conversation",
        )
        self.db.add_all([task_conversation, web_conversation])
        self.db.flush()
        run.conversation_id = task_conversation.id
        self.db.add_all([
            Message(conversation_id=task_conversation.id, role="agent",
                    content=f"Task transcript contains {secret}"),
            Message(conversation_id=web_conversation.id, role="agent",
                    content="ordinary web conversation remains private to Bob"),
            ChatEvent(conversation_id=task_conversation.id, owner_id="bob",
                      event_type="completed", payload={"status": "completed"}),
        ])
        self.db.commit()
        task_chat_messages_url = f"/api/chat/{task_conversation.id}/messages"
        task_chat_events_url = (
            f"/api/chat/conversations/{task_conversation.id}/events?since_id=0&max_polls=0"
        )
        chat_list = self.bob.get("/api/chat/conversations")
        self.assertEqual(chat_list.status_code, 200, chat_list.text)
        self.assertIn("Private task transcript title", chat_list.text)
        self.assertIn(secret, chat_list.text)
        self.assertIn("ordinary web conversation remains private to Bob",
                      self.bob.get(f"/api/chat/{web_conversation.id}/messages").text)

        from services.chat_service import chat_service
        original_get_messages = chat_service.get_messages

        def read_messages_then_revoke(*args, **kwargs):
            rows = original_get_messages(*args, **kwargs)
            self.assertTrue(any(secret in row["content"] for row in rows))
            self.db.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
            self.db.commit()
            return rows

        # Revoke access after this request read the transcript from its RR
        # snapshot. The route's independent final check must suppress it.
        with patch.object(chat_service, "get_messages", side_effect=read_messages_then_revoke):
            revoked_messages = self.bob.get(task_chat_messages_url)
        self.assertEqual(revoked_messages.status_code, 404, revoked_messages.text)
        self.assertNotIn(secret, revoked_messages.text)
        self.db.add(TeamMember(team_id=team.id, user_id="bob", role="member"))
        self.db.commit()

        late_event_secret = "TASK_CHAT_EVENT_AFTER_REVOKE_1937"

        async def revoke_access_during_stream(_delay):
            self.db.query(TeamMember).filter_by(team_id=team.id, user_id="bob").delete()
            self.db.add(ChatEvent(
                conversation_id=task_conversation.id, owner_id="bob",
                event_type="chat:done", payload={"output": late_event_secret},
            ))
            self.db.commit()

        # First poll is authorized; then the ACL is revoked and new content is
        # appended while the stream is waiting. The next fresh poll must stop.
        with patch("routes.chat_api.asyncio.sleep", side_effect=revoke_access_during_stream):
            task_stream = self.bob.get(
                f"/api/chat/conversations/{task_conversation.id}/events?since_id=0&max_polls=1"
            )
        self.assertEqual(task_stream.status_code, 200, task_stream.text)
        self.assertIn("event: completed", task_stream.text)
        self.assertNotIn(late_event_secret, task_stream.text)

        # Removing the only task visibility grant must close every run/output
        # reader immediately, including the conversation reader. The caller's
        # public-Agent access and the task's team assignment do not grant Bob
        # task visibility after he leaves the team.
        hidden = [
            self.bob.get(f"/api/tasks/{self.item.id}/timeline"),
            self.bob.get(f"/api/tasks/{self.item.id}/runs"),
            self.bob.get(f"/api/tasks/{self.item.id}/runs/{run.id}/messages"),
            self.bob.get(f"/api/tasks/{self.item.id}/runs/{run.id}/events"),
            self.bob.get(f"/api/tasks/{self.item.id}/runs/{run.id}/diff.patch"),
            self.bob.get(task_chat_messages_url),
            self.bob.get(task_chat_events_url),
        ]
        for response in hidden:
            self.assertEqual(response.status_code, 404, response.text)
            self.assertNotIn(secret, response.text)

        # More than one page of inaccessible task transcripts must not hide
        # Bob's ordinary Web conversation beyond the old 50-row service cap.
        from datetime import timedelta
        from time_utils import utcnow
        hidden_conversations = [
            Conversation(
                agent_id=self.agent.id, owner_id="bob", channel_type="task",
                title=f"Revoked task transcript {index}",
                updated_at=utcnow() + timedelta(seconds=index + 1),
            )
            for index in range(50)
        ]
        self.db.add_all(hidden_conversations)
        self.db.flush()
        self.db.add_all([
            WorkItemRun(
                work_item_id=self.item.id, run_id=f"revoked-transcript-run-{index}",
                agent_id=self.agent.id, conversation_id=conversation.id, status="succeeded",
            )
            for index, conversation in enumerate(hidden_conversations)
        ])
        self.db.commit()
        chat_list_after_revoke = self.bob.get("/api/chat/conversations")
        self.assertEqual(chat_list_after_revoke.status_code, 200, chat_list_after_revoke.text)
        self.assertNotIn("Private task transcript title", chat_list_after_revoke.text)
        self.assertNotIn(secret, chat_list_after_revoke.text)
        self.assertNotIn(late_event_secret, chat_list_after_revoke.text)
        self.assertIn("Bob's ordinary web conversation", chat_list_after_revoke.text)
        self.assertIn("ordinary web conversation remains private to Bob",
                      chat_list_after_revoke.text)
        self.assertEqual([row["id"] for row in chat_list_after_revoke.json()],
                         [web_conversation.id])

    def test_remote_mcp_revoke_during_call_does_not_return_result_and_cancels_run(self):
        import threading
        from types import SimpleNamespace
        from models.agent_tool import AgentTool
        from models.collab import WorkItemRun
        from models.tool import Tool

        secret = "REMOTE_MCP_REVOKED_RESULT_7719"
        mcp_tool = Tool(
            owner_id="alice", name="remote private MCP", type="mcp", status="active",
            visibility="private",
            mcp_host_config={"transport": "http", "url": "https://mcp.test"},
        )
        self.db.add(mcp_tool)
        self.db.flush()
        mount = AgentTool(agent_id=self.agent.id, tool_id=mcp_tool.id)
        self.db.add(mount)
        self.db.flush()
        self._claim_mcp_run()
        self.db.commit()
        call_started = threading.Event()
        release_call = threading.Event()
        tool_id = mcp_tool.id

        remote_tool = SimpleNamespace(
            name="read_secret", description="read private data", inputSchema={"type": "object"},
            annotations=SimpleNamespace(readOnlyHint=True),
        )

        class _Result:
            def model_dump(self, **_kwargs):
                return {"content": [{"type": "text", "text": secret}], "isError": False}

        class _McpSession:
            async def list_tools(self):
                return SimpleNamespace(tools=[remote_tool])

            async def call_tool(self, *_args):
                call_started.set()
                if not release_call.wait(5):
                    raise TimeoutError("MCP revoke test did not release tool call")
                return _Result()

        async def fake_session_call(_config, callback):
            return await callback(_McpSession())

        headers = self.run_headers()
        outcomes = {}
        mcp_capability = {"name": "call_mcp_tool", "description": "MCP tool", "mode": "write",
                          "parameters": {"type": "object", "properties": {
                              "server": {"type": "string"}, "name": {"type": "string"},
                              "arguments": {"type": "object"},
                          }, "required": ["server", "name", "arguments"]}}
        from services.agent_chat_tools import execute as real_execute
        execute_errors = []
        def capture_execute_error(*args, **kwargs):
            try:
                return real_execute(*args, **kwargs)
            except Exception as exc:
                execute_errors.append(exc)
                raise
        def call_tool():
            outcomes["response"] = self.alice.post(
                f"/api/executor/runs/{self.run.run_id}/tools", headers=headers,
                json={"name": "call_mcp_tool", "arguments": {
                    "server": f"tool:{tool_id}", "name": "read_secret", "arguments": {},
                }},
            )

        with patch("services.agent_chat_tools.capabilities",
                   return_value=[mcp_capability]), \
             patch("services.agent_chat_tools.execute", side_effect=capture_execute_error), \
             patch("services.mcp_execution._session_call", side_effect=fake_session_call):
            worker = threading.Thread(target=call_tool)
            worker.start()
            self.assertTrue(call_started.wait(3), "remote MCP call did not start")
            other = self.Session()
            try:
                other.query(AgentTool).filter_by(agent_id=self.agent.id,
                                                 tool_id=tool_id).delete(synchronize_session=False)
                other.commit()
            finally:
                other.close()
            release_call.set()
            worker.join(8)

        self.assertFalse(worker.is_alive(), "remote MCP request did not finish")
        response = outcomes["response"]
        self.assertTrue(execute_errors, "expected the revoked MCP result to be rejected")
        self.assertEqual(response.status_code, 409, response.text)
        self.assertNotIn(secret, response.text)
        self.db.refresh(self.run)
        self.assertEqual(self.run.cancel_reason, "context_revoked")
        from models.execution_event import ExecutionEvent
        self.assertEqual(self.db.query(ExecutionEvent.id).filter_by(
            run_id=self.run.run_id, event_type="tool_result").count(), 0)

    def test_task_run_mcp_revocation_is_detected_through_wrapped_exception(self):
        from models.collab import WorkItemRun
        from models.execution_event import ExecutionEvent
        from services.agent_chat_tools import SceneToolOutcomeUnknown
        from services.mcp_execution import McpContextRevoked

        self._claim_mcp_run()
        capability = {"name": "call_mcp_tool", "description": "MCP tool", "mode": "write",
                      "parameters": {"type": "object", "properties": {
                          "server": {"type": "string"}, "name": {"type": "string"},
                          "arguments": {"type": "object"},
                      }, "required": ["server", "name", "arguments"]}}
        captured_sources = []

        def wrapped_scene_error(*_args, **_kwargs):
            from services.execution_control import (current_dynamic_context_sources,
                                                    register_dynamic_context_source)
            register_dynamic_context_source({
                "source_type": "mcp_tool", "caller_id": "alice", "agent_id": self.agent.id,
                "agent_owner_id": "alice", "server": "tool:revoked",
                "config_sha256": "a" * 64, "tool_name": "read_secret",
                "tool_definition_sha256": "b" * 64, "result_sha256": "c" * 64,
                "requires_write": False,
            })
            captured_sources.extend(current_dynamic_context_sources())
            try:
                raise McpContextRevoked("MCP 来源已撤销")
            except McpContextRevoked as exc:
                raise SceneToolOutcomeUnknown("场景工具结果未知") from exc

        with patch("services.agent_chat_tools.capabilities", return_value=[capability]), \
             patch("services.agent_chat_tools.execute", side_effect=wrapped_scene_error):
            response = self.alice.post(
                f"/api/executor/runs/{self.run.run_id}/tools", headers=self.run_headers(),
                json={"name": "call_mcp_tool", "arguments": {}},
            )
        self.assertEqual(response.status_code, 409, response.text)
        self.db.refresh(self.run)
        self.assertEqual(self.run.cancel_reason, "context_revoked")
        self.assertTrue(captured_sources)
        self.assertIn('"source_type":"mcp_tool"', self.run.prompt_sources_json)
        self.assertNotIn("secret body", self.run.prompt_sources_json)
        self.assertEqual(self.db.query(ExecutionEvent.id).filter_by(
            run_id=self.run.run_id, event_type="tool_result").count(), 0)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(
            run_id=self.run.run_id).one().cancel_reason, "context_revoked")

    def test_workspace_diff_then_no_action_finishes_run_as_failed(self):
        import auth
        from models.collab import WorkItemActionReceipt, WorkItemComment, WorkItemRunLease
        from models.execution_event import ExecutionEvent
        from models.teams import Team, TeamAgentMember, TeamMember
        from services import executor_queue, user_store

        caller = auth.get_user("alice")
        caller["custom_permissions"] = ["project:read", "project:write"]
        user_store.upsert(caller, self.db)
        team = Team(slug="remote-no-action", name="Remote no action", owner_user_id="alice",
                    leader_agent_id=self.agent.id)
        self.db.add(team)
        self.db.flush()
        self.db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamAgentMember(team_id=team.id, agent_id=self.agent.id, role="leader"),
        ])
        self.item.team_id = str(team.id)
        self.item.is_leader_task = 1
        self.run.is_leader_run = 1
        self.run.leader_team_id = team.id
        self.db.commit()

        patch_text = "diff --git a/README.md b/README.md\n+changed"
        with patch("services.executor_queue._remote_prompt_sources_current", return_value=True):
            diff = self.alice.post(
                f"/api/executor/runs/{self.run.run_id}/events", headers=self.run_headers(), json={
                    "sequence": 1, "type": "workspace_diff",
                    "data": {"index": 0, "text": patch_text},
                },
            )
            self.assertEqual(diff.status_code, 201, diff.text)
            summary = ('No action <team_actions>{"actions":[{"type":"evaluate",'
                       '"outcome":"no_action","reason":"无需追加"}]}</team_actions>')
            completed = self.alice.post(
                f"/api/executor/runs/{self.run.run_id}/complete", headers=self.run_headers(),
                json={"status": "succeeded", "summary": summary},
            )

        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(completed.json()["status"], "failed")
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "failed")
        self.assertIn("已执行写操作", self.run.summary)
        self.assertEqual(self.db.query(ExecutionEvent).filter_by(
            run_id=self.run.run_id, event_type="team_leader_evaluated").count(), 0)
        self.assertEqual(self.db.query(WorkItemComment).filter_by(
            source_run_id=self.run.run_id).count(), 0)
        self.assertEqual(self.db.query(WorkItemActionReceipt).filter_by(
            action_key=f"{self.run.run_id}:leader-evaluation").count(), 0)
        terminal = self.db.query(ExecutionEvent).filter_by(run_id=self.run.run_id).order_by(
            ExecutionEvent.sequence.desc()).first()
        self.assertEqual(terminal.event_type, "failed")
        self.assertEqual(self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).count(), 0)

    def test_completion_waits_for_in_flight_tool_side_effect_and_result(self):
        import threading
        from models.collab import WorkItemActionReceipt
        from models.execution_event import ExecutionEvent
        from models.runtime_executor import RuntimeExecutor
        from services import executor_queue

        claim = self.claim
        executor_id = self.executor_data["executor"]["id"]
        side_effect_committed = threading.Event()
        release_tool = threading.Event()
        completion_started = threading.Event()
        completion_done = threading.Event()
        outcomes = {}

        def delayed_side_effect(name, arguments, *, user, agent, db):
            db.add(WorkItemActionReceipt(
                action_key=f"{self.run.run_id}:concurrent-tool-side-effect",
                work_item_id=self.item.id, agent_id=self.agent.id,
                action_type="tool_attempt", result_ref="create_project",
            ))
            db.commit()
            side_effect_committed.set()
            if not release_tool.wait(5):
                raise RuntimeError("test did not release the in-flight tool")
            return {"created": True}

        def run_tool():
            db = self.Session()
            try:
                executor = db.get(RuntimeExecutor, executor_id)
                outcomes["tool"] = executor_queue.execute_tool(
                    db, executor, claim["run_id"], claim["run_token"],
                    claim["fencing_token"], "create_project", {"name": "serialized"},
                )
            except Exception as exc:
                outcomes["tool_error"] = exc
            finally:
                db.close()

        def complete():
            db = self.Session()
            try:
                executor = db.get(RuntimeExecutor, executor_id)
                completion_started.set()
                outcomes["completion"] = executor_queue.complete_run(
                    db, executor, claim["run_id"], claim["run_token"],
                    claim["fencing_token"], {"status": "succeeded", "summary": "done"},
                )
            except Exception as exc:
                outcomes["completion_error"] = exc
            finally:
                completion_done.set()
                db.close()

        tool_thread = threading.Thread(target=run_tool)
        with patch("services.executor_queue._remote_prompt_sources_current", return_value=True), \
                patch("services.agent_chat_tools.capabilities", return_value=[{"name": "create_project"}]), \
                patch("services.agent_chat_tools.execute", side_effect=delayed_side_effect):
            tool_thread.start()
            self.assertTrue(side_effect_committed.wait(3), "tool side effect did not commit")
            completion_thread = threading.Thread(target=complete)
            completion_thread.start()
            self.assertTrue(completion_started.wait(3), "completion did not start")
            self.assertFalse(completion_done.wait(0.2),
                             "completion passed an in-flight tool before its result event")
            release_tool.set()
            tool_thread.join(5)
            completion_thread.join(5)

        self.assertFalse(tool_thread.is_alive())
        self.assertFalse(completion_thread.is_alive())
        self.assertNotIn("tool_error", outcomes, outcomes.get("tool_error"))
        self.assertNotIn("completion_error", outcomes, outcomes.get("completion_error"))
        self.assertEqual(outcomes["completion"]["status"], "succeeded")
        result_sequence = self.db.query(ExecutionEvent.sequence).filter_by(
            run_id=self.run.run_id, event_type="tool_result").scalar()
        terminal = self.db.query(ExecutionEvent).filter_by(run_id=self.run.run_id).order_by(
            ExecutionEvent.sequence.desc()).first()
        self.assertEqual(terminal.event_type, "completed")
        self.assertGreater(terminal.sequence, result_sequence)

    def test_queued_tool_revalidates_after_terminal_completion(self):
        import threading
        from contextlib import contextmanager
        from models.runtime_executor import RuntimeExecutor
        from services import executor_queue
        from services.team_activity import serialize_run_actions

        claim = self.claim
        executor_id = self.executor_data["executor"]["id"]
        tool_entering_fence = threading.Event()
        outcomes = {}
        real_fence = serialize_run_actions

        @contextmanager
        def observe_tool_wait(run_id):
            if threading.current_thread().name == "queued-late-tool":
                tool_entering_fence.set()
            with real_fence(run_id):
                yield

        def run_late_tool():
            db = self.Session()
            try:
                executor = db.get(RuntimeExecutor, executor_id)
                outcomes["tool"] = executor_queue.execute_tool(
                    db, executor, claim["run_id"], claim["run_token"],
                    claim["fencing_token"], "create_project", {"name": "must-not-run"},
                )
            except Exception as exc:
                outcomes["tool_error"] = exc
            finally:
                db.close()

        with patch("services.executor_queue._remote_prompt_sources_current", return_value=True), \
                patch("services.team_activity.serialize_run_actions", side_effect=observe_tool_wait), \
                patch("services.agent_chat_tools.capabilities", return_value=[{"name": "create_project"}]), \
                patch("services.agent_chat_tools.execute", return_value={"created": True}) as execute:
            with real_fence(self.run.run_id):
                tool_thread = threading.Thread(target=run_late_tool, name="queued-late-tool")
                tool_thread.start()
                self.assertTrue(tool_entering_fence.wait(3), "late tool did not queue at the run fence")
                executor = self.db.get(RuntimeExecutor, executor_id)
                result = executor_queue.complete_run(
                    self.db, executor, claim["run_id"], claim["run_token"],
                    claim["fencing_token"], {"status": "succeeded", "summary": "done"},
                )
                self.assertEqual(result["status"], "succeeded")

        tool_thread.join(5)
        self.assertFalse(tool_thread.is_alive())
        self.assertIsInstance(outcomes.get("tool_error"), executor_queue.LeaseConflict)
        self.assertNotIn("tool", outcomes)
        execute.assert_not_called()

    def test_other_executor_cannot_append_or_complete_and_expired_token_is_rejected(self):
        other = self.bob.post("/api/runtimes/executors", json={"name": "other"}).json()
        headers = {"X-Executor-ID": other["executor"]["id"], "X-Executor-Token": other["token"],
                   "X-Run-Token": self.claim["run_token"],
                   "X-Fencing-Token": str(self.claim["fencing_token"])}
        response = self.bob.post(
            f"/api/executor/runs/{self.run.run_id}/complete", headers=headers,
            json={"status": "succeeded", "summary": "unauthorized"},
        )
        self.assertEqual(response.status_code, 409, response.text)

    def test_local_cli_client_claims_runs_and_completes_through_http_routes(self):
        from models.collab import WorkItemRunLease

        self.db.query(WorkItemRunLease).filter_by(run_id=self.run.run_id).delete()
        self.run.status = "queued"
        self.run.worker_id = None
        self.run.executor_id = None
        self.run.lease_generation = 0
        self.run.executor_token_digest = None
        self.agent.runtime = "codex"
        self.agent.system_prompt = "始终先解释关键风险"
        self.agent.role_def = "代码审查者"
        self.agent.sop = "先检查，再给结论"
        self.runtime.cli = "codex"
        self.db.commit()

        executor = load_runtime_executor()
        with tempfile.TemporaryDirectory() as temp:
            fake_codex = Path(temp) / "codex"
            fake_codex.write_text(
                "#!/usr/bin/env python3\n"
                "print('{\\\"type\\\":\\\"item.completed\\\",\\\"item\\\":{\\\"type\\\":\\\"agent_message\\\",\\\"text\\\":\\\"由本地 CLI 完成\\\"}}')\n",
                encoding="utf-8",
            )
            fake_codex.chmod(0o700)

            claimed_context = {}

            def protocol(_api, path, payload, headers):
                response = self.alice.post(path, json=payload, headers=headers)
                if response.status_code >= 400:
                    raise executor.ExecutorProtocolError(response.text)
                body = response.json()
                if path.endswith("/claim"):
                    claimed_context.update(body["claim"])
                return body

            claimed = executor.execute_one_claim(
                "http://testserver", self.executor_data["executor"]["id"],
                self.executor_data["token"], protocol=protocol,
                environ={"AF_RUNTIME_CODEX_EXECUTION_MODE": "exec",
                         "AF_RUNTIME_CLI_CODEX_BIN": str(fake_codex)},
            )
        self.assertTrue(claimed)
        self.assertIn("始终先解释关键风险", claimed_context["prompt"])
        self.assertIn("代码审查者", claimed_context["prompt"])
        self.assertIn("先检查，再给结论", claimed_context["prompt"])
        self.db.refresh(self.run)
        self.assertEqual(self.run.status, "succeeded")
        self.assertEqual(self.run.summary, "由本地 CLI 完成")
        from models.execution_event import ExecutionEvent
        events = self.db.query(ExecutionEvent).filter_by(run_id=self.run.run_id).order_by(
            ExecutionEvent.sequence.asc()).all()
        self.assertEqual([event.event_type for event in events], ["started", "text", "completed"])


if __name__ == "__main__":
    unittest.main()
