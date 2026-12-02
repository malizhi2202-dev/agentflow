import os
import sys
import unittest
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.collab import WorkItem
from models.memory_space import MemorySpace, MemorySpaceEntry
from models.project import Project
from tests._auth_harness import AuthHarness


class ProjectMemberApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member"),
             ("carol", "member"), ("dave", "member")]

    def setUp(self):
        AuthHarness.setUp(self)
        self.addCleanup(AuthHarness.tearDown, self)
        self.project = Project(owner_id="alice", name="Member project", visibility="private")
        self.db.add(self.project)
        self.db.flush()
        self.space = MemorySpace(project_id=self.project.id, owner_id="alice",
                                 name="Project memory", visibility="private")
        self.db.add(self.space)
        self.db.flush()
        self.db.add(MemorySpaceEntry(memory_space_id=self.space.id, owner_id="alice",
                                    title="Shared brief", content="project member content"))
        self.db.commit()
        self.project_id = self.project.id

    def test_owner_manages_paginated_members_and_members_get_project_scope(self):
        alice, bob, carol = self.client("alice"), self.client("bob"), self.client("carol")
        self.assertEqual(alice.post(f"/api/projects/{self.project_id}/members",
                                    json={"user_id": "bob"}).status_code, 201)
        self.assertEqual(alice.post(f"/api/projects/{self.project_id}/members",
                                    json={"user_id": "carol"}).status_code, 201)
        listing = alice.get(f"/api/projects/{self.project_id}/members?limit=1&offset=0")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["total"], 2)
        self.assertEqual(len(listing.json()["members"]), 1)
        self.assertEqual(listing.json()["owner"]["id"], "alice")

        self.assertEqual(bob.get(f"/api/projects/{self.project_id}").status_code, 200)
        visible_projects = bob.get("/api/projects").json()["projects"]
        self.assertIn(self.project_id, [item["id"] for item in visible_projects])
        self.assertEqual(bob.get(f"/api/projects/{self.project_id}/memory-space/entries").status_code, 200)

        created = bob.post("/api/tasks", json={
            "title": "Member task", "project_id": self.project_id,
        })
        self.assertEqual(created.status_code, 200, created.text)
        task_id = created.json()["task"]["id"]
        self.assertEqual(carol.get(f"/api/tasks/{task_id}").status_code, 200)
        self.assertEqual(bob.post(f"/api/tasks/{task_id}/comment",
                                  json={"body": "member comment"}).status_code, 200)

        # Project membership grants project read/task participation, never owner controls.
        self.assertEqual(bob.put(f"/api/projects/{self.project_id}",
                                 json={"name": "Take over"}).status_code, 404)
        self.assertEqual(bob.post(f"/api/projects/{self.project_id}/members",
                                  json={"user_id": "carol"}).status_code, 404)
        self.assertEqual(bob.post(f"/api/projects/{self.project_id}/memory-space/entries",
                                  json={"title": "No", "content": "No"}).status_code, 404)

        self.assertEqual(bob.delete(f"/api/projects/{self.project_id}/members/carol").status_code, 404)
        self.assertEqual(alice.delete(f"/api/projects/{self.project_id}/members/carol").status_code, 200)
        self.assertEqual(carol.get(f"/api/projects/{self.project_id}").status_code, 404)
        self.assertEqual(carol.get(f"/api/tasks/{task_id}").status_code, 404)

    def test_public_project_visibility_does_not_grant_member_management_or_task_write(self):
        self.project.visibility = "public"
        self.db.add(WorkItem(title="Public task", project_id=self.project_id,
                             creator_id="alice", originator_id="alice", accountable_id="alice"))
        self.db.commit()
        carol = self.client("carol")
        self.assertEqual(carol.get(f"/api/projects/{self.project_id}").status_code, 200)
        self.assertEqual(carol.post("/api/tasks", json={
            "title": "Unauthorised", "project_id": self.project_id,
        }).status_code, 404)
        self.assertEqual(carol.get(f"/api/projects/{self.project_id}/members").status_code, 404)

    def test_owner_handoff_moves_project_memory_and_audit_atomically_without_escalating_former_owner(self):
        from models.memory_space import MemorySpaceDocument, MemorySpaceDocumentChunk
        from models.project import ProjectMember
        from models.user import AuditLog

        document = MemorySpaceDocument(
            memory_space_id=self.space.id, owner_id="alice", name="Guide", description="kept",
            filename="guide.md", extension="md", file_path=f"/memory/{self.space.id}/guide.md",
            size_bytes=12, status="indexed", chunk_count=1, total_chars=8,
        )
        self.db.add(document)
        self.db.flush()
        chunk = MemorySpaceDocumentChunk(
            document_id=document.id, memory_space_id=self.space.id,
            chunk_index=0, content="unchanged chunk",
        )
        self.db.add_all([
            chunk,
            ProjectMember(project_id=self.project_id, user_id="alice", added_by="root"),
            ProjectMember(project_id=self.project_id, user_id="bob", added_by="alice"),
        ])
        self.db.commit()
        from models.memory_space import MemorySpaceEntry
        entry_id = self.db.query(MemorySpaceEntry.id).filter_by(
            memory_space_id=self.space.id,
        ).one()[0]
        document_id, chunk_id, memory_id = document.id, chunk.id, self.space.id

        alice = self.client("alice")
        options = alice.get(f"/api/projects/{self.project_id}/owner-transfer-options")
        self.assertEqual(options.status_code, 200, options.text)
        self.assertIn("bob", [row["id"] for row in options.json()["owners"]])
        self.assertNotIn("alice", [row["id"] for row in options.json()["owners"]])

        response = alice.post(f"/api/projects/{self.project_id}/transfer-owner",
                             json={"new_owner_id": "bob"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["project"]["owner_id"], "bob")
        self.assertEqual(response.json()["project"]["lead_kind"], self.project.lead_kind)

        self.db.expire_all()
        from models.project import Project
        from models.memory_space import MemorySpaceEntry
        project = self.db.query(Project).filter_by(id=self.project_id).one()
        space = self.db.query(MemorySpace).filter_by(id=memory_id).one()
        entry = self.db.query(MemorySpaceEntry).filter_by(id=entry_id).one()
        stored_document = self.db.query(MemorySpaceDocument).filter_by(id=document_id).one()
        stored_chunk = self.db.query(MemorySpaceDocumentChunk).filter_by(id=chunk_id).one()
        self.assertEqual(project.owner_id, "bob")
        self.assertEqual(space.owner_id, "bob")
        self.assertEqual((entry.owner_id, entry.title, entry.content),
                         ("bob", "Shared brief", "project member content"))
        self.assertEqual((stored_document.owner_id, stored_document.file_path,
                          stored_document.name),
                         ("bob", f"/memory/{memory_id}/guide.md", "Guide"))
        self.assertEqual(stored_chunk.content, "unchanged chunk")
        self.assertEqual(self.db.query(ProjectMember).filter_by(
            project_id=self.project_id, user_id="bob").count(), 0)
        self.assertEqual(self.db.query(ProjectMember).filter_by(
            project_id=self.project_id, user_id="alice").count(), 1)

        # The new owner receives ordinary project-owner controls. The former owner
        # remains a project member, with read/task/comment rights but no owner controls.
        bob = self.client("bob")
        self.assertEqual(bob.get(f"/api/projects/{self.project_id}").json()["owner_id"], "bob")
        self.assertEqual(bob.post(f"/api/projects/{self.project_id}/memory-space/entries",
                                  json={"title": "New owner edit", "content": "allowed"}).status_code, 200)
        self.assertEqual(alice.get(f"/api/projects/{self.project_id}/memory-space/entries").status_code, 200)
        self.assertEqual(alice.get(f"/api/projects/{self.project_id}").status_code, 200)
        self.assertEqual(alice.put(f"/api/projects/{self.project_id}",
                                   json={"name": "Should fail"}).status_code, 404)
        self.assertEqual(alice.post(f"/api/projects/{self.project_id}/memory-space/entries",
                                    json={"title": "Should fail", "content": "denied"}).status_code, 404)

        audit = self.db.query(AuditLog).filter_by(action="project.owner.transfer").one()
        self.assertEqual(audit.target_type, "project")
        self.assertIn("Member project", audit.target)
        self.assertEqual(audit.detail, '{"project_id":1,"previous_owner_id":"alice","new_owner_id":"bob"}')

    def test_owner_handoff_rejects_workspace_and_private_resource_blockers_without_side_effects(self):
        from models.agent import Agent
        from models.orchestration import OrchestrationInstance
        from models.project_file_operation import ProjectFileOperation
        from models.project_resource import ProjectResource
        from models.project import ProjectMember
        from models.user import AuditLog

        # Dave exists but is not a member of the project's workspace.
        from models.workspace import WorkspaceMember
        self.db.query(WorkspaceMember).filter_by(user_id="dave").delete()
        self.db.add(ProjectMember(project_id=self.project_id, user_id="bob", added_by="alice"))
        local = ProjectResource(project_id=self.project_id, type="local_directory",
                                url="/home/alice/private", executor_id="executor-alice",
                                execution_mode="in_place", created_by="alice")
        repo = ProjectResource(project_id=self.project_id, type="github_repo",
                               url="https://github.com/example/project.git", ref="main",
                               created_by="alice")
        agent = Agent(owner_id="alice", name="Private project Agent", runtime="codex",
                      workspace_id=self.project.workspace_id, model_provider="cli",
                      model_name="gpt-6-luna", api_key_encrypted="")
        scene = OrchestrationInstance(owner_id="alice", name="Private project scene",
                                      yaml_raw="spec: {}", agent_ids=[], visibility="private")
        self.db.add_all([local, repo, agent, scene])
        self.db.flush()
        operation = ProjectFileOperation(
            id="handoff-file-operation", source_message_id=987654,
            project_id=self.project_id, resource_id=repo.id, owner_id="alice",
            requester_id="alice", executor_id="executor-alice", relative_path="handoff.txt",
            content_encrypted="encrypted", status="queued",
        )
        self.project.agent_id = agent.id
        self.project.orchestration_id = scene.id
        self.db.add(operation)
        self.db.commit()
        alice = self.client("alice")

        non_member = alice.post(f"/api/projects/{self.project_id}/transfer-owner",
                                json={"new_owner_id": "dave"})
        self.assertEqual(non_member.status_code, 400, non_member.text)
        blocked = alice.post(f"/api/projects/{self.project_id}/transfer-owner",
                             json={"new_owner_id": "bob"})
        self.assertEqual(blocked.status_code, 409, blocked.text)
        detail = blocked.json()["detail"]
        self.assertEqual(detail["code"], "project_owner_handoff_blocked")
        self.assertEqual({item["code"] for item in detail["blockers"]}, {
            "owner_bound_local_directory", "active_file_operations",
            "private_agent_reference", "private_scene_reference",
        })
        self.db.expire_all()
        self.assertEqual(self.db.query(Project).filter_by(id=self.project_id).one().owner_id, "alice")
        self.assertEqual(self.db.query(MemorySpace).filter_by(id=self.space.id).one().owner_id, "alice")
        self.assertEqual(self.db.query(ProjectMember).filter_by(
            project_id=self.project_id, user_id="bob").count(), 1)
        self.assertEqual(self.db.query(AuditLog).filter_by(action="project.owner.transfer").count(), 0)
        self.assertEqual(self.db.query(ProjectFileOperation).filter_by(
            id="handoff-file-operation").one().status, "queued")

    def test_owner_handoff_is_authorized_and_concurrent_attempts_have_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from models.project import Project, ProjectMember
        from models.user import AuditLog

        alice_a, alice_b = self.client("alice"), self.client("alice")
        barrier = Barrier(2)

        def transfer(client, recipient):
            barrier.wait(timeout=5)
            return client.post(f"/api/projects/{self.project_id}/transfer-owner",
                               json={"new_owner_id": recipient})

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda args: transfer(*args),
                                      [(alice_a, "bob"), (alice_b, "carol")]))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 404])
        self.db.expire_all()
        project = self.db.query(Project).filter_by(id=self.project_id).one()
        self.assertIn(project.owner_id, {"bob", "carol"})
        self.assertEqual(self.db.query(AuditLog).filter_by(action="project.owner.transfer").count(), 1)
        self.assertEqual(self.db.query(ProjectMember).filter_by(
            project_id=self.project_id, user_id="alice").count(), 1)

    def test_owner_handoff_rejects_invalid_targets_and_non_owner_without_mutation(self):
        from models.user import AuditLog

        alice, bob = self.client("alice"), self.client("bob")
        self.assertEqual(bob.post(f"/api/projects/{self.project_id}/transfer-owner",
                                  json={"new_owner_id": "carol"}).status_code, 404)
        self.assertEqual(alice.post(f"/api/projects/{self.project_id}/transfer-owner",
                                    json={"new_owner_id": "alice"}).status_code, 409)
        self.assertEqual(alice.post(f"/api/projects/{self.project_id}/transfer-owner",
                                    json={"new_owner_id": "missing-user"}).status_code, 400)

        from services import project_owner_handoff
        with patch.object(project_owner_handoff, "load_users", return_value={"users": [
            {"id": "bob", "name": "bob", "active": False, "role": "member"},
        ]}):
            inactive = alice.post(f"/api/projects/{self.project_id}/transfer-owner",
                                  json={"new_owner_id": "bob"})
        self.assertEqual(inactive.status_code, 400)

        self.db.expire_all()
        self.assertEqual(self.db.query(Project).filter_by(id=self.project_id).one().owner_id, "alice")
        self.assertEqual(self.db.query(MemorySpace).filter_by(id=self.space.id).one().owner_id, "alice")
        self.assertEqual(self.db.query(AuditLog).filter_by(action="project.owner.transfer").count(), 0)

    def test_workspace_admin_can_transfer_project_owner(self):
        from models.user import AuditLog

        response = self.client("root").post(
            f"/api/projects/{self.project_id}/transfer-owner",
            json={"new_owner_id": "bob"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["project"]["owner_id"], "bob")
        audit = self.db.query(AuditLog).filter_by(action="project.owner.transfer").one()
        self.assertEqual(audit.user_id, "root")
        self.db.expire_all()
        self.assertEqual(self.db.query(Project).filter_by(id=self.project_id).one().owner_id, "bob")

    def test_owner_handoff_audit_failure_rolls_back_project_memory_and_members(self):
        from models.project import ProjectMember
        from models.user import AuditLog

        def fail_after_audit_flush(session, _flush_context):
            if any(isinstance(row, AuditLog) and row.action == "project.owner.transfer"
                   for row in session.new):
                raise IntegrityError("INSERT audit", {}, RuntimeError("injected audit failure"))

        event.listen(Session, "after_flush", fail_after_audit_flush)
        try:
            response = self.client("alice").post(
                f"/api/projects/{self.project_id}/transfer-owner",
                json={"new_owner_id": "bob"},
            )
        finally:
            event.remove(Session, "after_flush", fail_after_audit_flush)

        self.assertEqual(response.status_code, 409, response.text)
        self.db.expire_all()
        self.assertEqual(self.db.query(Project).filter_by(id=self.project_id).one().owner_id, "alice")
        self.assertEqual(self.db.query(MemorySpace).filter_by(id=self.space.id).one().owner_id, "alice")
        self.assertEqual(self.db.query(MemorySpaceEntry).filter_by(
            memory_space_id=self.space.id).one().owner_id, "alice")
        self.assertEqual(self.db.query(ProjectMember).filter_by(
            project_id=self.project_id, user_id="alice").count(), 0)
        self.assertEqual(self.db.query(ProjectMember).filter_by(
            project_id=self.project_id, user_id="bob").count(), 0)
        self.assertEqual(self.db.query(AuditLog).filter_by(action="project.owner.transfer").count(), 0)


if __name__ == "__main__":
    unittest.main()
