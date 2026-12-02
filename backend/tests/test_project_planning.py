import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.project import Project, ProjectMember
from models.agent import Agent
from models.memory_space import (MemorySpace, MemorySpaceEntry, MemorySpaceDocument,
                                 MemorySpaceDocumentChunk)
from models.orchestration import OrchestrationInstance, SceneRun
from models.conversation import Conversation
from models.collab import WorkItem
from tests._auth_harness import AuthHarness


class ProjectPlanningApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member"),
             ("carol", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)

    def create_project(self, client, **fields):
        response = client.post("/api/projects", json={"name": "Planning project", **fields})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_planning_fields_round_trip_without_replacing_runtime_status(self):
        alice = self.client("alice")
        created = self.create_project(
            alice,
            description="Coordinate the release",
            icon="🚀",
            priority="high",
            planning_status="in_progress",
            start_date="2026-03-01",
            due_date="2026-03-31",
        )

        self.assertEqual(created["description"], "Coordinate the release")
        self.assertEqual(created["icon"], "🚀")
        self.assertEqual(created["priority"], "high")
        self.assertEqual(created["planning_status"], "in_progress")
        self.assertEqual(created["start_date"], "2026-03-01")
        self.assertEqual(created["due_date"], "2026-03-31")
        self.assertEqual(created["status"], "pending")

        fetched = alice.get(f"/api/projects/{created['id']}").json()
        self.assertEqual(fetched["planning_status"], "in_progress")
        self.assertEqual(fetched["status"], "pending")
        self.assertEqual(fetched["start_date"], "2026-03-01")
        listed = alice.get("/api/projects").json()["projects"]
        listed_project = next(row for row in listed if row["id"] == created["id"])
        self.assertEqual(listed_project["description"], "Coordinate the release")
        self.assertEqual(listed_project["due_date"], "2026-03-31")
        other = self.create_project(alice, planning_status="planned")
        filtered = alice.get("/api/projects?planning_status=in_progress").json()["projects"]
        filtered_ids = {row["id"] for row in filtered}
        self.assertIn(created["id"], filtered_ids)
        self.assertNotIn(other["id"], filtered_ids)

    def test_project_list_reports_current_actor_project_use_access(self):
        alice = self.client("alice")
        own = self.create_project(alice, name="Usable Project")
        public = self.create_project(self.client("bob"), name="Public read only", visibility="public")

        rows = {row["id"]: row for row in alice.get("/api/projects").json()["projects"]}
        self.assertTrue(rows[own["id"]]["can_use"])
        self.assertFalse(rows[public["id"]]["can_use"])

    def test_referenced_project_cannot_be_deleted_until_automation_is_unbound(self):
        from models.project import Project

        alice = self.client("alice")
        project = self.create_project(alice, name="Bound project")
        automation = alice.post("/api/automations", json={
            "name": "Project delete guard", "runbook": {"goal": "keep project binding"},
            "owner_track": "agent", "owner_id_ref": "5", "project_id": project["id"],
        })
        self.assertEqual(automation.status_code, 200, automation.text)
        auto_id = automation.json()["automation"]["id"]

        blocked = alice.delete(f"/api/projects/{project['id']}")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertIsNotNone(self.db.get(Project, project["id"]))
        self.assertEqual(alice.put(f"/api/automations/{auto_id}",
                                   json={"project_id": None}).status_code, 200)
        self.assertEqual(alice.delete(f"/api/projects/{project['id']}").status_code, 200)

    def test_planning_lifecycle_updates_and_unset_dates_preserve_runtime_state(self):
        alice = self.client("alice")
        created = self.create_project(alice, planning_status="planned", due_date="2026-04-15")
        project_id = created["id"]
        self.assertEqual(created["priority"], "none")

        for status in ("in_progress", "paused", "completed", "cancelled", "planned"):
            response = alice.put(f"/api/projects/{project_id}", json={"planning_status": status})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["planning_status"], status)
            self.assertEqual(response.json()["status"], "pending")
            self.assertEqual(response.json()["due_date"], "2026-04-15")

        cleared = alice.put(f"/api/projects/{project_id}", json={"due_date": None}).json()
        self.assertIsNone(cleared["due_date"])
        self.assertEqual(cleared["planning_status"], "planned")

    def test_project_member_must_belong_to_project_workspace(self):
        from models.workspace import Workspace, WorkspaceMember
        alice = self.client("alice")
        workspace = Workspace(name="Alice private workspace", slug="alice-members-scope", created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        self.db.commit()
        created = alice.post("/api/projects", json={"name": "scoped members"},
                             headers={"X-Workspace-ID": str(workspace.id)})
        self.assertEqual(created.status_code, 200, created.text)
        response = alice.post(f"/api/projects/{created.json()['id']}/members",
                              json={"user_id": "bob"},
                              headers={"X-Workspace-ID": str(workspace.id)})
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(self.db.query(ProjectMember).filter_by(project_id=created.json()["id"]).count(), 0)

    def test_project_workspace_scope_isolation_for_public_list_search_and_detail(self):
        from models.workspace import Workspace, WorkspaceMember
        alice = self.client("alice")
        bob = self.client("bob")
        workspace = Workspace(name="Bob workspace", slug="bob-project-scope", created_by="bob")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="bob", role="member"))
        self.db.commit()
        bob_project = bob.post("/api/projects", json={"name": "shared-name", "visibility": "public"},
                               headers={"X-Workspace-ID": str(workspace.id)})
        self.assertEqual(bob_project.status_code, 200, bob_project.text)
        project_id = bob_project.json()["id"]

        self.assertEqual(alice.get("/api/projects", headers={"X-Workspace-ID": "1"}).json()["total"], 0)
        search = alice.get("/api/projects/search?q=shared-name", headers={"X-Workspace-ID": "1"})
        self.assertEqual(search.status_code, 200, search.text)
        self.assertNotIn(project_id, {row["id"] for row in search.json()["projects"]})
        detail = alice.get(f"/api/projects/{project_id}", headers={"X-Workspace-ID": "1"})
        self.assertEqual(detail.status_code, 404)

        visible = bob.get("/api/projects", headers={"X-Workspace-ID": str(workspace.id)}).json()
        self.assertEqual(visible["projects"][0]["workspace_id"], workspace.id)

    def test_project_creation_is_bound_to_selected_workspace(self):
        from models.workspace import Workspace, WorkspaceMember
        alice = self.client("alice")
        workspace = Workspace(name="Alice workspace", slug="alice-project-scope", created_by="alice")
        self.db.add(workspace)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
        self.db.commit()
        created = alice.post("/api/projects", json={"name": "scoped"},
                             headers={"X-Workspace-ID": str(workspace.id)})
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(created.json()["workspace_id"], workspace.id)
        self.assertEqual(alice.get("/api/projects", headers={"X-Workspace-ID": "1"}).json()["total"], 0)

    def test_deleting_project_unlinks_tasks_and_conversations_without_deleting_history(self):
        alice = self.client("alice")
        project = self.create_project(alice)
        agent = Agent(owner_id="alice", name="Project history agent", runtime="custom",
                      model_provider="openai", model_name="gpt-4o", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        task = WorkItem(workspace_id=1, project_id=project["id"], title="Keep task history",
                        creator_id="alice")
        conversation = Conversation(
            agent_id=agent.id, owner_id="alice", workspace_id=1,
            project_id=project["id"], title="Keep chat history",
        )
        self.db.add_all((task, conversation))
        self.db.commit()
        task_id, conversation_id = task.id, conversation.id

        response = alice.delete(f"/api/projects/{project['id']}")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(alice.get(f"/api/projects/{project['id']}").status_code, 404)
        self.db.refresh(task)
        self.db.refresh(conversation)
        self.assertIsNone(task.project_id)
        self.assertIsNone(conversation.project_id)
        self.assertEqual(task.workspace_id, 1)
        self.assertEqual(conversation.workspace_id, 1)
        self.assertIsNotNone(self.db.get(WorkItem, task_id))
        self.assertIsNotNone(self.db.get(Conversation, conversation_id))

    def test_project_search_is_acl_scoped_ranked_and_paginated(self):
        alice = self.client("alice")
        bob = self.client("bob")
        exact = self.create_project(alice, name="Release Alpha")
        prefix = self.create_project(alice, name="Release Alpha follow-up")
        description = self.create_project(
            alice, name="Research", description="Coordinate release alpha checks",
        )
        closed = self.create_project(alice, name="Release Alpha archived")
        self.db.query(Project).filter_by(id=closed["id"]).one().status = "completed"
        self.db.commit()
        private_bob = self.create_project(bob, name="Release Alpha confidential")

        first_page = alice.get("/api/projects/search?q=release%20alpha&limit=2").json()
        self.assertEqual([row["id"] for row in first_page["projects"]], [exact["id"], prefix["id"]])
        self.assertEqual(first_page["projects"][0]["match_source"], "title")
        self.assertNotIn("total", first_page)

        second_page = alice.get("/api/projects/search?q=release%20alpha&limit=2&offset=2").json()
        self.assertEqual([row["id"] for row in second_page["projects"]], [description["id"]])
        self.assertNotIn(closed["id"], {row["id"] for row in second_page["projects"]})
        self.assertNotIn(private_bob["id"], {row["id"] for row in second_page["projects"]})

        including_closed = alice.get(
            "/api/projects/search?q=release%20alpha&include_closed=true&limit=50"
        ).json()
        self.assertIn(closed["id"], {row["id"] for row in including_closed["projects"]})

    def test_project_search_includes_requirement_and_parsed_summary_with_source_snippets(self):
        alice = self.client("alice")
        summary = self.create_project(alice, name="Summary result")
        self.db.query(Project).filter_by(id=summary["id"]).one().parsed_summary = "Architecture strategy is ready"
        requirement = self.create_project(
            alice, name="Requirement result", requirement_raw="Need a strategy for failover",
        )
        split_fields = self.create_project(
            alice, name="Atlas", description="Review the routing plan",
        )
        self.db.commit()

        summary_result = alice.get("/api/projects/search?q=architecture%20strategy").json()["projects"]
        requirement_result = alice.get("/api/projects/search?q=strategy%20failover").json()["projects"]
        split_result = alice.get("/api/projects/search?q=atlas%20routing").json()["projects"]

        self.assertEqual([row["id"] for row in summary_result], [summary["id"]])
        self.assertEqual(summary_result[0]["match_source"], "summary")
        self.assertIn("Architecture strategy", summary_result[0]["matched_snippet"])
        self.assertEqual([row["id"] for row in requirement_result], [requirement["id"]])
        self.assertEqual(requirement_result[0]["match_source"], "requirement")
        self.assertIn("strategy for failover", requirement_result[0]["matched_snippet"])
        self.assertEqual([row["id"] for row in split_result], [split_fields["id"]])
        self.assertEqual(split_result[0]["match_source"], "multiple")
        self.assertNotIn("matched_snippet", split_result[0])

    def test_project_search_demotes_cancelled_non_exact_matches_but_keeps_exact_match(self):
        alice = self.client("alice")
        active = self.create_project(alice, name="Release Alpha active")
        cancelled = self.create_project(alice, name="Release Alpha cancelled")
        exact_cancelled = self.create_project(alice, name="Release Alpha")
        self.db.query(Project).filter_by(id=cancelled["id"]).one().status = "cancelled"
        self.db.query(Project).filter_by(id=exact_cancelled["id"]).one().status = "cancelled"
        # If relevance is the only ordering key, the newer cancelled project
        # can outrank active projects. Mutica demotes cancelled projects except
        # when the title is the exact query target.
        from datetime import timedelta
        from time_utils import utcnow
        self.db.query(Project).filter_by(id=cancelled["id"]).one().updated_at = utcnow() + timedelta(days=1)
        self.db.commit()

        results = alice.get("/api/projects/search?q=release%20alpha&include_closed=true").json()["projects"]
        self.assertEqual(results[0]["id"], exact_cancelled["id"])
        self.assertEqual(results[1]["id"], active["id"])
        self.assertEqual(results[2]["id"], cancelled["id"])

    def test_project_search_requires_query(self):
        response = self.client("alice").get("/api/projects/search")
        self.assertEqual(response.status_code, 400)
        self.assertIn("q", response.text.lower())

    def test_invalid_planning_values_and_calendar_dates_are_rejected(self):
        alice = self.client("alice")
        created = self.create_project(alice)
        project_id = created["id"]

        invalid_updates = (
            {"planning_status": "running"},
            {"priority": "p0"},
            {"start_date": "03/01/2026"},
        )
        for payload in invalid_updates:
            response = alice.put(f"/api/projects/{project_id}", json=payload)
            self.assertEqual(response.status_code, 400, (payload, response.text))

        invalid_create = alice.post("/api/projects", json={
            "name": "Invalid planning project", "planning_status": "active",
        })
        self.assertEqual(invalid_create.status_code, 400, invalid_create.text)

    def test_project_scene_reference_requires_owner_or_current_public_visibility(self):
        alice = self.client("alice")
        bob = self.client("bob")
        private_scene = OrchestrationInstance(
            owner_id="bob", name="Bob private scene", yaml_raw="apiVersion: ai-platform/v1",
            agent_ids=[], visibility="private", status="draft",
        )
        public_scene = OrchestrationInstance(
            owner_id="bob", name="Bob public scene", yaml_raw="apiVersion: ai-platform/v1",
            agent_ids=[], visibility="public", status="draft",
        )
        self.db.add_all([private_scene, public_scene])
        self.db.commit()

        denied = alice.post("/api/projects", json={
            "name": "Cannot mount private scene", "orchestration_id": private_scene.id,
        })
        self.assertEqual(denied.status_code, 404, denied.text)

        created = self.create_project(alice, orchestration_id=public_scene.id)
        project_id = created["id"]
        self.assertEqual(created["orchestration_id"], public_scene.id)

        bob_visibility = bob.put(
            f"/api/orchestration/{public_scene.id}/visibility", json={"visibility": "private"},
        )
        self.assertEqual(bob_visibility.status_code, 200, bob_visibility.text)
        refreshed = alice.get(f"/api/projects/{project_id}")
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        self.assertIsNone(refreshed.json()["orchestration_id"])
        listed = alice.get("/api/projects")
        self.assertEqual(listed.status_code, 200, listed.text)
        listed_project = next(row for row in listed.json()["projects"] if row["id"] == project_id)
        self.assertIsNone(listed_project["orchestration_id"])

        reattach = alice.put(
            f"/api/projects/{project_id}", json={"orchestration_id": public_scene.id},
        )
        self.assertEqual(reattach.status_code, 404, reattach.text)
        cleared = alice.put(
            f"/api/projects/{project_id}", json={"orchestration_id": None},
        )
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertIsNone(cleared.json()["orchestration_id"])

    def test_project_scene_run_uses_caller_project_and_workspace_permissions(self):
        alice = self.client("alice")
        bob = self.client("bob")
        scene = OrchestrationInstance(
            owner_id="alice", name="Project scene", yaml_raw="apiVersion: ai-platform/v1",
            agent_ids=[], visibility="public", status="draft",
        )
        self.db.add(scene)
        self.db.commit()
        project = self.create_project(
            alice, orchestration_id=scene.id, visibility="public",
        )
        project_id = project["id"]

        with patch("services.orchestration_executor.execute_scene", return_value={
            "scene_id": scene.id, "run_id": 81, "status": "succeeded", "output": "完成",
        }) as execute:
            response = alice.post(
                f"/api/projects/{project_id}/invoke-scene",
                json={"input": {"request": "整理需求"}},
                headers={"X-Workspace-ID": "1"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["run_id"], 81)
        args, kwargs = execute.call_args
        self.assertEqual(args[1].id, scene.id)
        self.assertEqual(args[2], "alice")
        self.assertEqual(args[3], {"request": "整理需求"})
        self.assertEqual(kwargs["trigger_source"], "project")
        self.assertEqual(kwargs["project_id"], project_id)
        self.assertEqual(kwargs["workspace_id"], 1)

        # A public project is readable to Bob, but that does not grant task/
        # execution participation or allow use of its private project context.
        denied = bob.post(
            f"/api/projects/{project_id}/invoke-scene",
            json={"input": {"request": "读取项目资料"}},
            headers={"X-Workspace-ID": "1"},
        )
        self.assertEqual(denied.status_code, 404, denied.text)
        execute.assert_called_once()

        self.db.add(ProjectMember(project_id=project_id, user_id="bob", added_by="alice"))
        self.db.commit()
        with patch("services.orchestration_executor.execute_scene", return_value={
            "scene_id": scene.id, "run_id": 82, "status": "succeeded", "output": "成员运行完成",
        }) as member_execute:
            member_run = bob.post(
                f"/api/projects/{project_id}/invoke-scene",
                json={"input": {"request": "按成员权限运行"}},
                headers={"X-Workspace-ID": "1"},
            )
        self.assertEqual(member_run.status_code, 200, member_run.text)
        member_execute.assert_called_once()

    def test_project_scene_http_invocation_executes_with_project_memory_and_persists_scope(self):
        alice = self.client("alice")
        bob = self.client("bob")
        agent = Agent(
            owner_id="alice", name="Project scene reader", description="", runtime="custom",
            model_provider="openai", model_name="gpt-test", api_key_encrypted="",
            model_config_json={}, status="running", visibility="private",
            system_prompt="按项目资料回答。",
        )
        self.db.add(agent)
        self.db.flush()
        scene = OrchestrationInstance(
            owner_id="alice", name="Project scene runner",
            yaml_raw=f"""apiVersion: ai-platform/v1
kind: AgentOrchestration
metadata:
  name: Project scene runner
spec:
  agents:
    - name: reader
      spec:
        agent_id: {agent.id}
  entrypoints: [reader]
  outputs: [reader]
  routes: []
""",
            agent_ids=[agent.id], visibility="private", status="draft",
        )
        self.db.add(scene)
        self.db.commit()
        project = self.create_project(alice, orchestration_id=scene.id)
        project_id = project["id"]
        space = self.db.query(MemorySpace).filter_by(project_id=project["id"]).one()
        self.db.add(MemorySpaceEntry(
            memory_space_id=space.id, owner_id="alice", title="发布规约",
            content="生产发布先完成灰度验证，并由值班负责人审批。",
        ))
        document = MemorySpaceDocument(
            memory_space_id=space.id, owner_id="alice", name="发布清单",
            filename="release.md", extension="md", file_path="/private/release.md",
            size_bytes=32, status="indexed",
        )
        self.db.add(document)
        self.db.flush()
        self.db.add(MemorySpaceDocumentChunk(
            document_id=document.id, memory_space_id=space.id, chunk_index=0,
            content="发布完成后保留回滚窗口并记录验证结果。",
        ))
        self.db.commit()
        observed = {}

        def generate(_agent, messages, _api_key, _tools=None):
            observed["messages"] = messages
            observed["conversation"] = self.db.query(Conversation).filter_by(
                channel_type="scene",
            ).one()
            return "场景已依据项目规约完成检查。", {}

        with patch("services.chat_service._generate", side_effect=generate), \
             patch("services.decision_inference.classify_chat_intent", return_value=None):
            response = alice.post(
                f"/api/projects/{project['id']}/invoke-scene",
                json={"input": {"request": "检查生产发布步骤"}},
                headers={"X-Workspace-ID": "1"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "succeeded")
        self.assertEqual(response.json()["output"], "场景已依据项目规约完成检查。")
        self.assertIn("生产发布先完成灰度验证", observed["messages"][0]["content"])
        self.assertIn("保留回滚窗口并记录验证结果", observed["messages"][0]["content"])
        self.assertNotIn("/private/release.md", observed["messages"][0]["content"])
        self.assertEqual(observed["conversation"].project_id, project["id"])
        self.assertEqual(observed["conversation"].workspace_id, 1)
        run = self.db.query(SceneRun).one()
        self.assertEqual(run.project_id, project["id"])
        self.assertEqual(run.workspace_id, 1)
        self.assertEqual(run.trigger_source, "project")

        self.db.add(ProjectMember(project_id=project_id, user_id="bob", added_by="alice"))
        scene.visibility = "private"
        self.db.commit()
        revoked = bob.post(
            f"/api/projects/{project_id}/invoke-scene",
            json={"input": {"request": "读取已撤权场景"}},
            headers={"X-Workspace-ID": "1"},
        )
        self.assertEqual(revoked.status_code, 404, revoked.text)

    def test_project_memory_space_visibility_is_independent_from_public_project_visibility(self):
        alice = self.client("alice")
        bob = self.client("bob")
        project = self.create_project(alice, visibility="public")
        space = self.db.query(MemorySpace).filter_by(project_id=project["id"]).one()
        entry = MemorySpaceEntry(
            memory_space_id=space.id, owner_id="alice", title="私人发布规约",
            content="PRIVATE_PROJECT_SPACE_CANARY",
        )
        self.db.add(entry)
        self.db.commit()

        from services.chat_service import _project_context
        bob_actor = {"id": "bob", "role": "member", "active": True}
        public_project_context = _project_context(
            self.db, project["id"], "bob", actor=bob_actor,
        )
        self.assertNotIn("PRIVATE_PROJECT_SPACE_CANARY", public_project_context)

        space.visibility = "public"
        self.db.commit()
        public_space_context = _project_context(
            self.db, project["id"], "bob", actor=bob_actor,
        )
        self.assertIn("PRIVATE_PROJECT_SPACE_CANARY", public_space_context)

        space.visibility = "private"
        self.db.add(ProjectMember(project_id=project["id"], user_id="bob", added_by="alice"))
        self.db.commit()
        member_context = _project_context(self.db, project["id"], "bob", actor=bob_actor)
        self.assertIn("PRIVATE_PROJECT_SPACE_CANARY", member_context)

    def test_members_can_read_planning_fields_but_public_viewers_cannot_write(self):
        alice = self.client("alice")
        bob = self.client("bob")
        private = self.create_project(alice, description="Private plan", planning_status="paused")
        self.db.add(ProjectMember(project_id=private["id"], user_id="bob", added_by="alice"))
        self.db.commit()

        member_read = bob.get(f"/api/projects/{private['id']}")
        self.assertEqual(member_read.status_code, 200)
        self.assertEqual(member_read.json()["planning_status"], "paused")
        member_write = bob.put(f"/api/projects/{private['id']}", json={"planning_status": "completed"})
        self.assertEqual(member_write.status_code, 404)

        public = self.create_project(alice, visibility="public", planning_status="in_progress")
        public_read = bob.get(f"/api/projects/{public['id']}")
        self.assertEqual(public_read.status_code, 200)
        self.assertEqual(public_read.json()["description"], None)
        public_write = bob.put(f"/api/projects/{public['id']}", json={"planning_status": "completed"})
        self.assertEqual(public_write.status_code, 404)

        saved = alice.get(f"/api/projects/{public['id']}").json()
        self.assertEqual(saved["planning_status"], "in_progress")

    def test_public_agent_can_be_selected_as_project_lead(self):
        from models.agent import Agent

        shared_agent = Agent(owner_id="bob", name="Shared planner", visibility="public",
                             runtime="custom", model_provider="openai", model_name="gpt-4o",
                             api_key_encrypted="")
        self.db.add(shared_agent)
        self.db.commit()
        self.db.refresh(shared_agent)

        response = self.client("alice").post("/api/projects", json={
            "name": "Project led by shared Agent",
            "lead_kind": "agent",
            "lead_id": str(shared_agent.id),
        })

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["lead_kind"], "agent")
        self.assertEqual(response.json()["lead_id"], str(shared_agent.id))


if __name__ == "__main__":
    unittest.main()
