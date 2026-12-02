"""Workspace directory and membership controls are owner scoped."""
import unittest
import os
import tempfile
import threading
import time
from unittest.mock import patch

from tests._auth_harness import AuthHarness
from models.workspace import Workspace, WorkspaceMember


class WorkspacesApiTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member"), ("root", "admin")]

    def setUp(self):  # noqa: N802
        super().setUp()
        self.alice = self.client("alice")
        self.bob = self.client("bob")

    def test_list_returns_only_workspaces_where_user_is_a_member(self):
        created = self.alice.post("/api/workspaces", json={"name": "研发空间", "issue_prefix": "DEV"})
        self.assertEqual(created.status_code, 201, created.text)
        workspace = created.json()["workspace"]

        alice_ids = {row["id"] for row in self.alice.get("/api/workspaces").json()["workspaces"]}
        bob_ids = {row["id"] for row in self.bob.get("/api/workspaces").json()["workspaces"]}
        self.assertIn(workspace["id"], alice_ids)
        self.assertNotIn(workspace["id"], bob_ids)

    def test_workspace_owner_delete_removes_workspace_tasks_and_memberships(self):
        from models.automation import Automation
        from models.collab import WorkItem
        from models.task_attachment import TaskAttachment, TaskAttachmentCleanup
        from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceDocumentChunk
        from models.project import Project
        from models.task_status import TaskStatusCatalog

        workspace_id = self.alice.post("/api/workspaces", json={"name": "待删除空间"}).json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        project = Project(workspace_id=workspace_id, owner_id="alice", name="应随空间删除")
        self.db.add(project)
        self.db.flush()
        memory_space = MemorySpace(project_id=project.id, owner_id="alice", name="项目记忆")
        self.db.add(memory_space)
        self.db.flush()
        document = MemorySpaceDocument(memory_space_id=memory_space.id, owner_id="alice",
                                       name="测试文档", filename="test.txt", extension="txt",
                                       file_path="/tmp/agentflow-test-document-does-not-exist",
                                       size_bytes=1)
        self.db.add(document)
        self.db.flush()
        self.db.add(MemorySpaceDocumentChunk(memory_space_id=memory_space.id,
                                             document_id=document.id, chunk_index=0,
                                             content="应随工作区删除"))
        task = WorkItem(workspace_id=workspace_id, number=1, identifier_prefix="WS",
                        project_id=project.id, title="应随空间删除", creator_id="alice")
        self.db.add(task)
        self.db.flush()
        task_upload_root = tempfile.TemporaryDirectory(prefix="workspace-task-attachments-")
        self.addCleanup(task_upload_root.cleanup)
        attachment_root_patch = patch("config.TASK_ATTACHMENT_UPLOAD_ROOT", task_upload_root.name)
        attachment_root_patch.start()
        self.addCleanup(attachment_root_patch.stop)
        from services.task_attachments import new_attachment_id, store_task_upload
        attachment_id = new_attachment_id()
        attachment_path = store_task_upload(workspace_id, task.id, attachment_id, b"attachment")
        self.db.add(TaskAttachment(
            id=attachment_id, work_item_id=task.id, workspace_id=workspace_id,
            uploader_id="alice", filename="spec.txt", content_type="text/plain",
            size_bytes=10, file_path=attachment_path,
        ))
        self.db.add(TaskStatusCatalog(workspace_id=workspace_id, status_key="custom", name="自定义",
                                      category="todo"))
        automation = Automation(workspace_id=workspace_id, owner_id="alice", name="应随空间删除")
        self.db.add(automation)
        self.db.commit()
        task_id = task.id
        automation_id = automation.id
        project_id = project.id
        memory_space_id = memory_space.id

        response = self.alice.delete(f"/api/workspaces/{workspace_id}")

        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(Workspace, workspace_id))
        self.assertIsNone(self.db.get(WorkItem, task_id))
        self.assertIsNone(self.db.get(Automation, automation_id))
        self.assertIsNone(self.db.get(Project, project_id))
        self.assertIsNone(self.db.get(MemorySpace, memory_space_id))
        self.assertEqual(self.db.query(WorkspaceMember).filter_by(workspace_id=workspace_id).count(), 0)
        self.assertEqual(self.db.query(TaskStatusCatalog).filter_by(workspace_id=workspace_id).count(), 0)
        self.assertEqual(self.db.query(TaskAttachment).filter_by(work_item_id=task_id).count(), 0)
        self.assertEqual(self.db.query(TaskAttachmentCleanup).filter_by(work_item_id=task_id).count(), 1)
        from services.task_attachments import process_pending_cleanup
        self.assertEqual(process_pending_cleanup(self.db), 1)
        self.assertFalse(os.path.exists(attachment_path))
        self.assertEqual(self.alice.get(f"/api/workspaces/{workspace_id}").status_code, 404)
        self.assertEqual(self.bob.get("/api/tasks", headers={"X-Workspace-ID": str(workspace_id)}).status_code, 404)

    def test_workspace_delete_retries_failed_memory_upload_cleanup(self):
        from models.memory_space import MemorySpace, MemorySpaceDocument
        from models.project import Project
        from services.workspace_file_cleanup import process_pending_cleanup

        with tempfile.TemporaryDirectory(prefix="workspace-cleanup-") as upload_root:
            import config
            from routes import projects_api
            original_root = projects_api._MEMORY_UPLOAD_ROOT
            original_config_root = config.MEMORY_UPLOAD_ROOT
            projects_api._MEMORY_UPLOAD_ROOT = upload_root
            config.MEMORY_UPLOAD_ROOT = upload_root
            self.addCleanup(setattr, projects_api, "_MEMORY_UPLOAD_ROOT", original_root)
            self.addCleanup(setattr, config, "MEMORY_UPLOAD_ROOT", original_config_root)

            workspace_id = self.alice.post("/api/workspaces", json={"name": "文件清理重试"}).json()["workspace"]["id"]
            project = Project(workspace_id=workspace_id, owner_id="alice", name="项目")
            self.db.add(project)
            self.db.flush()
            space = MemorySpace(project_id=project.id, owner_id="alice", name="资料")
            self.db.add(space)
            self.db.flush()
            memory_space_id = space.id
            upload_dir = os.path.join(upload_root, str(space.id))
            os.makedirs(upload_dir)
            file_path = os.path.join(upload_dir, "guide.txt")
            with open(file_path, "w", encoding="utf-8") as uploaded:
                uploaded.write("workspace private upload")
            self.db.add(MemorySpaceDocument(
                memory_space_id=space.id, owner_id="alice", name="说明", filename="guide.txt",
                extension="txt", file_path=file_path, size_bytes=os.path.getsize(file_path),
            ))
            self.db.commit()

            with patch("routes.projects_api.os.unlink", side_effect=OSError("temporary storage error")):
                response = self.alice.delete(f"/api/workspaces/{workspace_id}")

            self.assertEqual(response.status_code, 204, response.text)
            self.assertTrue(os.path.exists(file_path))
            from models.workspace_file_cleanup import WorkspaceFileCleanup
            queued = self.db.query(WorkspaceFileCleanup).filter_by(
                memory_space_id=memory_space_id, status="pending",
            ).one()
            self.assertGreaterEqual(queued.attempts, 1)

            self.assertEqual(process_pending_cleanup(self.db), 1)
            self.assertFalse(os.path.exists(file_path))
            self.db.expire_all()
            self.assertIsNone(self.db.get(WorkspaceFileCleanup, queued.id))

    def test_workspace_delete_does_not_delete_external_im_binding_with_numeric_id(self):
        from models.im_binding import ImBinding

        workspace_id = self.alice.post("/api/workspaces", json={"name": "外部身份绑定隔离"}).json()["workspace"]["id"]
        binding = ImBinding(
            workspace_id=str(workspace_id), external_user_id="external-user",
            external_tenant="", user_id="alice", status="bound",
        )
        self.db.add(binding)
        self.db.commit()
        binding_id = binding.id

        response = self.alice.delete(f"/api/workspaces/{workspace_id}")

        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertIsNotNone(
            self.db.get(ImBinding, binding_id),
            "external provider workspace ids must not be confused with AgentFlow workspace ids",
        )

    def test_workspace_delete_requires_owner_and_protects_default_workspace(self):
        workspace_id = self.alice.post("/api/workspaces", json={"name": "删除权限"}).json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        member_delete = self.bob.delete(f"/api/workspaces/{workspace_id}")
        self.assertEqual(member_delete.status_code, 403, member_delete.text)

        default_id = self.db.query(Workspace.id).filter_by(slug="default").scalar()
        default_delete = self.alice.delete(f"/api/workspaces/{default_id}")
        self.assertEqual(default_delete.status_code, 400, default_delete.text)
        self.assertIsNotNone(self.db.get(Workspace, default_id))

    def test_workspace_delete_removes_running_automation_run(self):
        from models.automation import Automation, AutomationRun

        workspace_id = self.alice.post("/api/workspaces", json={"name": "运行中工作区"}).json()["workspace"]["id"]
        automation = Automation(workspace_id=workspace_id, owner_id="alice", name="执行中")
        self.db.add(automation)
        self.db.flush()
        run = AutomationRun(automation_id=automation.id, workspace_id=workspace_id, status="running")
        self.db.add(run)
        self.db.commit()
        run_id = run.id

        response = self.alice.delete(f"/api/workspaces/{workspace_id}")

        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(Workspace, workspace_id))
        self.assertIsNone(self.db.get(AutomationRun, run_id))

    def test_workspace_delete_is_blocked_while_local_file_write_is_running(self):
        import datetime
        from models.project import Project
        from models.project_file_operation import ProjectFileOperation
        from models.project_resource import ProjectResource
        from time_utils import utcnow

        workspace_id = self.alice.post("/api/workspaces", json={
            "name": "文件写入运行期间不删除",
        }).json()["workspace"]["id"]
        project = Project(workspace_id=workspace_id, owner_id="alice", name="有本地目录的项目")
        self.db.add(project)
        self.db.flush()
        resource = ProjectResource(
            project_id=project.id, type="local_directory", url="/tmp/external-project",
            executor_id="executor-alice", execution_mode="in_place", created_by="alice",
        )
        self.db.add(resource)
        self.db.flush()
        operation = ProjectFileOperation(
            id="00000000-0000-4000-8000-000000000123", source_message_id=992233,
            project_id=project.id, resource_id=resource.id, owner_id="alice",
            requester_id="alice", executor_id="executor-alice", relative_path="notes.md",
            content_encrypted="encrypted", status="running", lease_token_digest="active-lease",
            lease_expires_at=utcnow() + datetime.timedelta(seconds=60),
        )
        self.db.add(operation)
        self.db.commit()
        operation_id = operation.id

        response = self.alice.delete(f"/api/workspaces/{workspace_id}")

        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("文件写入", response.json()["detail"])
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Workspace, workspace_id))
        self.assertEqual(self.db.get(ProjectFileOperation, operation_id).status, "running")

    def test_automation_run_claim_waits_for_workspace_teardown_lock(self):
        from sqlalchemy.orm import sessionmaker
        from models.automation import Automation, AutomationRun
        from services.automation_executor import _claim

        workspace_id = self.alice.post("/api/workspaces", json={"name": "自动化认领删除围栏"}).json()["workspace"]["id"]
        automation = Automation(workspace_id=workspace_id, owner_id="alice", name="待认领")
        self.db.add(automation)
        self.db.flush()
        run = AutomationRun(automation_id=automation.id, workspace_id=workspace_id, status="queued")
        self.db.add(run)
        self.db.commit()
        run_id = run.id

        # DELETE holds this parent-row lock while checking active runs and
        # deleting queued runs. Worker admission must serialize on the same row.
        self.db.rollback()
        workspace = self.db.query(Workspace).filter_by(id=workspace_id).with_for_update().one()
        session_factory = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        started, completed = threading.Event(), threading.Event()
        outcome: list[object] = []

        def claim():
            db = session_factory()
            try:
                started.set()
                outcome.append(_claim(db, run_id))
            except Exception as exc:
                outcome.append(exc)
            finally:
                db.close()
                completed.set()

        thread = threading.Thread(target=claim, daemon=True)
        try:
            thread.start()
            self.assertTrue(started.wait(timeout=2))
            time.sleep(0.2)
            self.assertFalse(completed.is_set(), "automation claim must wait behind workspace teardown lock")
            self.db.query(AutomationRun).filter_by(id=run_id).delete(synchronize_session=False)
            self.db.query(Automation).filter_by(id=automation.id).delete(synchronize_session=False)
            self.db.query(WorkspaceMember).filter_by(workspace_id=workspace_id).delete(
                synchronize_session=False)
            self.db.query(Workspace).filter_by(id=workspace_id).delete(synchronize_session=False)
            self.db.commit()
        finally:
            if self.db.in_transaction():
                self.db.rollback()
            thread.join(timeout=5)

        self.assertFalse(thread.is_alive(), "automation claim did not resolve after workspace lock release")
        self.assertEqual([False], outcome)
        self.assertIsNone(self.db.get(Workspace, workspace_id))

    def test_workspace_delete_requests_chat_and_scene_cancel_before_retry(self):
        import datetime
        from models.agent import Agent
        from models.chat_run import ChatRun
        from models.conversation import Conversation
        from models.message import Message
        from models.orchestration import OrchestrationInstance, SceneRun
        from time_utils import utcnow
        from sqlalchemy.orm import sessionmaker

        workspace_id = self.alice.post("/api/workspaces", json={"name": "对话运行中"}).json()["workspace"]["id"]
        agent = Agent(owner_id="alice", name="对话 Agent", runtime="hermes",
                      model_provider="cli", model_name="hermes", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        conversation = Conversation(agent_id=agent.id, owner_id="alice", workspace_id=workspace_id)
        self.db.add(conversation)
        self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user", content="继续")
        agent_message = Message(conversation_id=conversation.id, role="agent", content="")
        self.db.add_all([user_message, agent_message])
        self.db.flush()
        chat_run = ChatRun(conversation_id=conversation.id, user_message_id=user_message.id,
                           agent_message_id=agent_message.id, runtime_name="hermes", status="running",
                           lease_owner="chat-worker", lease_expires_at=utcnow() +
                           datetime.timedelta(seconds=60))
        scene = OrchestrationInstance(owner_id="alice", name="正在运行的场景",
                                      yaml_raw="apiVersion: ai-platform/v1")
        self.db.add_all([chat_run, scene])
        self.db.flush()
        scene_run = SceneRun(scene_id=scene.id, caller_id="alice", workspace_id=workspace_id,
                             status="running", scene_yaml_snapshot="{}", input_json={},
                             lease_owner="scene-worker", lease_expires_at=utcnow() +
                             datetime.timedelta(seconds=60))
        self.db.add(scene_run)
        self.db.commit()
        chat_run_id, scene_run_id = chat_run.id, scene_run.id

        response = self.alice.delete(f"/api/workspaces/{workspace_id}")

        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("停止", response.json()["detail"])
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(ChatRun, chat_run_id).cancel_requested_at)
        cancelled_scene = self.db.get(SceneRun, scene_run_id)
        self.assertIsNotNone(cancelled_scene.cancel_requested_at)
        self.assertEqual(cancelled_scene.status, "running")

        from services.chat_queue import _heartbeat
        chat_cancel = threading.Event()
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(target=_heartbeat, args=(
            sessionmaker(bind=self.engine, expire_on_commit=False), chat_run_id,
            "chat-worker", heartbeat_stop, chat_cancel,
        ), daemon=True)
        heartbeat.start()
        try:
            self.assertTrue(chat_cancel.wait(timeout=3), "chat worker heartbeat did not observe cancellation")
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=2)

        from services.orchestration_executor import _finish_scene_run
        cancelled_scene.output_json = {"must_not_publish": True}
        self.assertTrue(_finish_scene_run(self.db, cancelled_scene, "succeeded",
                                          lease_owner="scene-worker"))
        self.db.expire_all()
        finished_scene = self.db.get(SceneRun, scene_run_id)
        self.assertEqual(finished_scene.status, "cancelled")
        self.assertIsNone(finished_scene.output_json)

    def test_workspace_delete_discards_queued_runs_and_removes_workspace(self):
        from models.agent import Agent
        from models.automation import Automation, AutomationRun
        from models.chat_run import ChatRun
        from models.collab import WorkItem, WorkItemRun
        from models.conversation import Conversation
        from models.message import Message
        from models.orchestration import OrchestrationInstance, SceneRun

        workspace_id = self.alice.post("/api/workspaces", json={"name": "清理排队运行"}).json()["workspace"]["id"]
        agent = Agent(owner_id="alice", name="队列 Agent", runtime="hermes",
                      model_provider="cli", model_name="hermes", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        conversation = Conversation(agent_id=agent.id, owner_id="alice", workspace_id=workspace_id)
        self.db.add(conversation)
        self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user", content="排队中的输入")
        agent_message = Message(conversation_id=conversation.id, role="agent", content="")
        self.db.add_all([user_message, agent_message])
        self.db.flush()
        chat_run = ChatRun(conversation_id=conversation.id, user_message_id=user_message.id,
                           agent_message_id=agent_message.id, runtime_name="hermes", status="queued")
        task = WorkItem(workspace_id=workspace_id, number=1, identifier_prefix="QR",
                        title="排队任务", creator_id="alice")
        automation = Automation(workspace_id=workspace_id, owner_id="alice", name="排队自动化")
        scene = OrchestrationInstance(owner_id="alice", name="排队场景", yaml_raw="apiVersion: ai-platform/v1")
        self.db.add_all([chat_run, task, automation, scene])
        self.db.flush()
        task_run = WorkItemRun(work_item_id=task.id, run_id="queued-delete-task", status="queued")
        automation_run = AutomationRun(automation_id=automation.id, workspace_id=workspace_id, status="queued")
        scene_run = SceneRun(scene_id=scene.id, caller_id="alice", workspace_id=workspace_id,
                             status="queued", scene_yaml_snapshot="{}", input_json={})
        self.db.add_all([task_run, automation_run, scene_run])
        self.db.commit()
        chat_run_id = chat_run.id
        task_run_id = task_run.id
        automation_run_id = automation_run.id
        scene_run_id = scene_run.id

        response = self.alice.delete(f"/api/workspaces/{workspace_id}")

        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(Workspace, workspace_id))
        self.assertIsNone(self.db.get(ChatRun, chat_run_id))
        self.assertIsNone(self.db.get(WorkItemRun, task_run_id))
        self.assertIsNone(self.db.get(AutomationRun, automation_run_id))
        self.assertIsNone(self.db.get(SceneRun, scene_run_id))

    def test_workspace_delete_requests_remote_run_cancel_and_keeps_lease_until_ack(self):
        import datetime
        import hashlib
        from models.agent import Agent
        from models.automation import Automation, AutomationRun
        from models.collab import WorkItem, WorkItemRun, WorkItemRunLease
        from models.runtime_executor import RuntimeExecutor
        from services import executor_queue, runtime_executor_service
        from time_utils import utcnow

        workspace_id = self.alice.post("/api/workspaces", json={"name": "停止远程运行"}).json()["workspace"]["id"]
        agent = Agent(owner_id="alice", name="远程任务 Agent", runtime="codex",
                      model_provider="cli", model_name="codex", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        item = WorkItem(workspace_id=workspace_id, number=1, identifier_prefix="STOP",
                        title="删除时取消", creator_id="alice")
        automation = Automation(workspace_id=workspace_id, owner_id="alice", name="运行中的自动化")
        self.db.add_all([item, automation])
        self.db.flush()
        automation_run = AutomationRun(
            automation_id=automation.id, workspace_id=workspace_id, status="running",
            task_id=item.id,
        )
        executor, token = runtime_executor_service.create(self.db, "alice", "运行节点")
        run_id = "workspace-delete-running-run"
        run_token = "test-run-token-for-cancellation"
        fencing_token = 71
        now = utcnow()
        run = WorkItemRun(
            work_item_id=item.id, run_id=run_id, agent_id=agent.id, status="running",
            worker_id=f"executor:{executor.id}", executor_id=executor.id,
            lease_generation=fencing_token,
            executor_token_digest=hashlib.sha256(run_token.encode()).hexdigest(),
            heartbeat_at=now, started_at=now,
        )
        lease = WorkItemRunLease(
            work_item_id=item.id, agent_id=agent.id, run_id=run_id,
            worker_id=f"executor:{executor.id}", executor_id=executor.id,
            generation=fencing_token,
            lease_expires_at=now + datetime.timedelta(seconds=120),
            run_token_digest=hashlib.sha256(run_token.encode()).hexdigest(), acquired_at=now,
        )
        self.db.add_all([automation_run, run, lease])
        self.db.commit()
        item_id, run_id_value, lease_id = item.id, run.id, lease.id
        automation_run_id = automation_run.id

        response = self.alice.delete(f"/api/workspaces/{workspace_id}")

        self.assertEqual(response.status_code, 204, response.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(Workspace, workspace_id))
        self.assertIsNone(self.db.get(WorkItem, item_id))
        self.assertIsNone(self.db.get(AutomationRun, automation_run_id))
        cancelled_run = self.db.get(WorkItemRun, run_id_value)
        self.assertEqual(cancelled_run.status, "running")
        self.assertIsNotNone(cancelled_run.cancel_requested_at)
        self.assertEqual(cancelled_run.cancel_reason, "workspace_deleted")
        self.assertIsNotNone(self.db.get(WorkItemRunLease, lease_id))

        authenticated = runtime_executor_service.authenticate(self.db, executor.id, token)
        self.assertTrue(executor_queue.heartbeat(
            self.db, authenticated, run_id, run_token, fencing_token,
        )["cancel_requested"])
        self.assertEqual(executor_queue.cancel_ack(
            self.db, authenticated, run_id, run_token, fencing_token,
        )["status"], "cancelled")
        self.assertIsNone(self.db.get(WorkItemRunLease, lease_id))
        self.db.expire_all()
        self.assertEqual(self.db.get(WorkItemRun, run_id_value).status, "cancelled")

    def test_online_chat_admission_waits_for_workspace_delete_lock(self):
        from sqlalchemy.orm import sessionmaker
        from models.agent import Agent
        from models.chat_run import ChatRun
        from models.conversation import Conversation
        from models.message import Message
        from services.chat_queue import begin_online_chat_run
        from services.execution_control import execution_scope

        workspace_id = self.alice.post("/api/workspaces", json={"name": "聊天准入删除围栏"}).json()["workspace"]["id"]
        agent = Agent(owner_id="alice", name="聊天围栏 Agent", runtime="hermes",
                      model_provider="cli", model_name="hermes", api_key_encrypted="")
        self.db.add(agent)
        self.db.flush()
        conversation = Conversation(agent_id=agent.id, owner_id="alice", workspace_id=workspace_id)
        self.db.add(conversation)
        self.db.flush()
        user_message = Message(conversation_id=conversation.id, role="user", content="测试")
        agent_message = Message(conversation_id=conversation.id, role="agent", content="", status="processing")
        self.db.add_all([user_message, agent_message])
        self.db.commit()
        conversation_id, user_message_id, agent_message_id = conversation.id, user_message.id, agent_message.id

        # This is the lock held by DELETE /api/workspaces/{id} while checking
        # active runs and removing the workspace graph.
        self.db.rollback()
        workspace = self.db.query(Workspace).filter_by(id=workspace_id).with_for_update().one()
        session_factory = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)
        started, completed = threading.Event(), threading.Event()
        outcome: list[object] = []

        def admit():
            from services.execution_control import execution_scope
            db = session_factory()
            try:
                with execution_scope(threading.Event()):
                    started.set()
                    outcome.append(begin_online_chat_run(
                        db, conversation_id, user_message_id, agent_message_id, "hermes"))
            except Exception as exc:
                outcome.append(exc)
            finally:
                db.close()
                completed.set()

        thread = threading.Thread(target=admit, daemon=True)
        try:
            thread.start()
            self.assertTrue(started.wait(timeout=2))
            time.sleep(0.2)
            self.assertFalse(completed.is_set(), "online chat admission must wait behind workspace teardown lock")
            self.db.query(Message).filter(Message.conversation_id == conversation_id).delete(
                synchronize_session=False)
            self.db.query(Conversation).filter(Conversation.id == conversation_id).delete(
                synchronize_session=False)
            self.db.query(WorkspaceMember).filter_by(workspace_id=workspace_id).delete(
                synchronize_session=False)
            self.db.delete(workspace)
            self.db.commit()
        finally:
            if self.db.in_transaction():
                self.db.rollback()
            thread.join(timeout=5)

        self.assertFalse(thread.is_alive(), "online chat admission did not resolve after workspace lock release")
        self.assertEqual(len(outcome), 1)
        self.assertIsInstance(outcome[0], RuntimeError)
        self.assertIn("工作区", str(outcome[0]))
        self.assertEqual(self.db.query(ChatRun).filter(ChatRun.conversation_id == conversation_id).count(), 0)

    def test_scene_run_cannot_be_inserted_for_a_deleted_or_missing_workspace(self):
        from sqlalchemy.exc import IntegrityError
        from models.orchestration import OrchestrationInstance, SceneRun

        scene = OrchestrationInstance(owner_id="alice", name="并发场景", yaml_raw="spec: {}")
        self.db.add(scene)
        self.db.commit()
        missing_workspace_id = self.db.query(Workspace.id).order_by(Workspace.id.desc()).scalar() + 100000
        self.db.add(SceneRun(
            scene_id=scene.id, caller_id="alice", workspace_id=missing_workspace_id,
            status="queued", scene_yaml_snapshot="spec: {}", input_json={},
        ))
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
        else:
            self.fail("scene run insert must be fenced by a workspace foreign key")

    def test_scene_admission_waits_for_workspace_delete_lock_and_fails_cleanly(self):
        from sqlalchemy.orm import sessionmaker
        from models.orchestration import OrchestrationInstance, SceneRun
        from services.orchestration_executor import SceneExecutionError, execute_scene

        created = self.alice.post("/api/workspaces", json={"name": "场景并发删除围栏"})
        workspace_id = created.json()["workspace"]["id"]
        scene = OrchestrationInstance(owner_id="alice", name="并发场景", yaml_raw="spec: {}")
        self.db.add(scene)
        self.db.commit()
        scene_id = scene.id
        self.db.rollback()
        workspace = self.db.query(Workspace).filter_by(id=workspace_id).with_for_update().one()

        started = threading.Event()
        reached_workspace_check = threading.Event()
        completed = threading.Event()
        outcome: list[object] = []
        session_factory = sessionmaker(bind=self.engine, autocommit=False, autoflush=False)

        def invoke_scene():
            db = session_factory()
            try:
                target = db.get(OrchestrationInstance, scene_id)
                started.set()
                outcome.append(execute_scene(db, target, "alice", {}, workspace_id=workspace_id))
            except Exception as exc:  # captured for the parent test thread
                outcome.append(exc)
            finally:
                db.close()
                completed.set()

        from services import workspaces as workspace_service
        original_user_in_workspace = workspace_service.user_in_workspace

        def tracked_workspace_check(*args, **kwargs):
            actor = original_user_in_workspace(*args, **kwargs)
            reached_workspace_check.set()
            return actor

        with patch("services.orchestration_executor.execute_queued_scene_run"), \
                patch("services.orchestration_executor._scene_response", return_value={}), \
                patch("services.workspaces.user_in_workspace", side_effect=tracked_workspace_check):
            thread = threading.Thread(target=invoke_scene, daemon=True)
            thread.start()
            self.assertTrue(started.wait(timeout=2))
            self.assertTrue(reached_workspace_check.wait(timeout=2))
            time.sleep(0.2)
            self.assertFalse(completed.is_set(), "scene admission must wait behind workspace teardown lock")
            self.db.delete(workspace)
            self.db.commit()
            thread.join(timeout=5)

        self.assertFalse(thread.is_alive(), "scene admission did not resolve after workspace delete committed")
        self.assertEqual(len(outcome), 1)
        self.assertIsInstance(outcome[0], SceneExecutionError)
        self.db.expire_all()
        self.assertEqual(self.db.query(SceneRun).filter_by(workspace_id=workspace_id).count(), 0)

    def test_owner_can_read_and_update_workspace_details_without_overwriting_untouched_fields(self):
        created = self.alice.post("/api/workspaces", json={"name": "研发"})
        workspace_id = created.json()["workspace"]["id"]
        update = self.alice.patch(f"/api/workspaces/{workspace_id}", json={
            "name": "平台研发", "description": "统一描述", "context": "工作约定",
            "issue_prefix": "PLAT", "settings": {"co_authored_by_enabled": True},
            "repos": [{"url": "https://example.com/org/repo.git", "description": "主仓库"}],
        })
        self.assertEqual(200, update.status_code, update.text)
        body = update.json()["workspace"]
        self.assertEqual("平台研发", body["name"])
        self.assertEqual("PLAT", body["issue_prefix"])
        self.assertEqual("工作约定", body["context"])
        self.assertEqual({"co_authored_by_enabled": True}, body["settings"])
        self.assertEqual("https://example.com/org/repo.git", body["repos"][0]["url"])

        partial = self.alice.patch(f"/api/workspaces/{workspace_id}", json={"description": "更新说明"})
        self.assertEqual(200, partial.status_code, partial.text)
        detail = self.alice.get(f"/api/workspaces/{workspace_id}")
        self.assertEqual(200, detail.status_code, detail.text)
        self.assertEqual("平台研发", detail.json()["workspace"]["name"])
        self.assertEqual("更新说明", detail.json()["workspace"]["description"])
        self.assertEqual("工作约定", detail.json()["workspace"]["context"])

        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        denied = self.bob.patch(f"/api/workspaces/{workspace_id}", json={"name": "越权修改"})
        self.assertEqual(403, denied.status_code, denied.text)

    def test_workspace_update_rejects_invalid_prefix_and_repository_urls(self):
        workspace_id = self.alice.post("/api/workspaces", json={"name": "更新校验"}).json()["workspace"]["id"]
        invalid_prefix = self.alice.patch(f"/api/workspaces/{workspace_id}", json={"issue_prefix": "bad-"})
        invalid_repo = self.alice.patch(f"/api/workspaces/{workspace_id}", json={
            "repos": [{"url": "file:///etc/passwd"}],
        })
        self.assertEqual(400, invalid_prefix.status_code, invalid_prefix.text)
        self.assertEqual(400, invalid_repo.status_code, invalid_repo.text)

    def test_owner_can_add_existing_user_and_member_can_select_workspace(self):
        created = self.alice.post("/api/workspaces", json={"name": "协作空间"})
        self.assertEqual(created.status_code, 201, created.text)
        workspace = created.json()["workspace"]

        added = self.alice.post(f"/api/workspaces/{workspace['id']}/members",
                                json={"user_id": "bob"})
        self.assertEqual(added.status_code, 201, added.text)
        selected = self.bob.get("/api/tasks", headers={"X-Workspace-ID": str(workspace["id"])})
        self.assertEqual(selected.status_code, 200, selected.text)
        self.assertEqual(selected.json()["total"], 0)

        members = self.alice.get(f"/api/workspaces/{workspace['id']}/members")
        self.assertEqual(members.status_code, 200, members.text)
        self.assertEqual({row["user_id"] for row in members.json()["members"]}, {"alice", "bob"})
        self.assertTrue(all(row.get("id") for row in members.json()["members"]))
        self.assertTrue(added.json()["member"].get("id"))

    def test_non_member_cannot_read_or_add_members(self):
        created = self.alice.post("/api/workspaces", json={"name": "私有空间"})
        workspace_id = created.json()["workspace"]["id"]
        self.assertEqual(self.bob.get(f"/api/workspaces/{workspace_id}/members").status_code, 404)
        self.assertEqual(self.bob.post(f"/api/workspaces/{workspace_id}/members",
                                       json={"user_id": "root"}).status_code, 404)

    def test_revoked_default_membership_is_not_silently_recreated(self):
        default = self.db.query(WorkspaceMember).filter_by(user_id="alice").one()
        self.db.delete(default)
        self.db.commit()

        response = self.alice.get("/api/workspaces")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("default", {row["slug"] for row in response.json()["workspaces"]})
        self.assertIsNone(self.db.query(WorkspaceMember).filter_by(user_id="alice").first())

    def test_workspace_name_prefix_and_member_inputs_are_validated(self):
        for payload in ({}, {"name": "中文", "issue_prefix": "bad-prefix"}):
            response = self.alice.post("/api/workspaces", json=payload)
            self.assertEqual(response.status_code, 400, response.text)
        created = self.alice.post("/api/workspaces", json={"name": "有效空间"})
        workspace_id = created.json()["workspace"]["id"]
        invalid = self.alice.post(f"/api/workspaces/{workspace_id}/members",
                                  json={"user_id": "missing-user"})
        self.assertEqual(invalid.status_code, 400, invalid.text)

    def test_owner_can_update_member_role_but_last_owner_cannot_be_demoted(self):
        created = self.alice.post("/api/workspaces", json={"name": "成员角色管理"})
        workspace_id = created.json()["workspace"]["id"]
        added = self.alice.post(f"/api/workspaces/{workspace_id}/members",
                                json={"user_id": "bob"})
        self.assertEqual(added.status_code, 201, added.text)
        member_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").one().id

        promoted = self.alice.patch(
            f"/api/workspaces/{workspace_id}/members/{member_id}", json={"role": "admin"})
        self.assertEqual(promoted.status_code, 200, promoted.text)
        self.assertEqual(promoted.json()["member"]["role"], "admin")
        sole_owner = self.alice.patch(
            f"/api/workspaces/{workspace_id}/members/"
            f"{self.db.query(WorkspaceMember).filter_by(workspace_id=workspace_id, user_id='alice').one().id}",
            json={"role": "member"})
        self.assertEqual(sole_owner.status_code, 400, sole_owner.text)

    def test_admin_cannot_change_owner_or_promote_member_to_owner(self):
        created = self.alice.post("/api/workspaces", json={"name": "管理员角色边界"})
        workspace_id = created.json()["workspace"]["id"]
        added = self.alice.post(f"/api/workspaces/{workspace_id}/members",
                                json={"user_id": "bob"})
        self.assertEqual(added.status_code, 201, added.text)
        member_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").one().id
        self.db.query(WorkspaceMember).filter_by(workspace_id=workspace_id, user_id="bob").one().role = "admin"
        self.db.commit()
        owner_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="alice").one().id

        demote_owner = self.bob.patch(
            f"/api/workspaces/{workspace_id}/members/{owner_id}", json={"role": "member"})
        promote_owner = self.bob.patch(
            f"/api/workspaces/{workspace_id}/members/{member_id}", json={"role": "owner"})
        self.assertEqual(demote_owner.status_code, 403, demote_owner.text)
        self.assertEqual(promote_owner.status_code, 403, promote_owner.text)

    def test_workspace_managers_can_list_active_member_candidates(self):
        created = self.alice.post("/api/workspaces", json={"name": "成员候选人"})
        workspace_id = created.json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})

        candidates = self.alice.get(f"/api/workspaces/{workspace_id}/member-candidates")
        member_denied = self.bob.get(f"/api/workspaces/{workspace_id}/member-candidates")

        self.assertEqual(candidates.status_code, 200, candidates.text)
        ids = {row["user_id"] for row in candidates.json()["candidates"]}
        self.assertNotIn("alice", ids)
        self.assertNotIn("bob", ids)
        self.assertIn("root", ids)
        self.assertEqual(member_denied.status_code, 403, member_denied.text)

    def test_owner_can_remove_member_but_cannot_remove_last_owner(self):
        created = self.alice.post("/api/workspaces", json={"name": "成员撤销"})
        workspace_id = created.json()["workspace"]["id"]
        added = self.alice.post(f"/api/workspaces/{workspace_id}/members",
                                json={"user_id": "bob"})
        self.assertEqual(added.status_code, 201, added.text)
        member_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").one().id

        removed = self.alice.delete(f"/api/workspaces/{workspace_id}/members/{member_id}")
        self.assertEqual(removed.status_code, 204, removed.text)
        self.assertIsNone(self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").first())
        owner_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="alice").one().id
        last_owner = self.alice.delete(f"/api/workspaces/{workspace_id}/members/{owner_id}")
        self.assertEqual(last_owner.status_code, 400, last_owner.text)

    def test_member_can_leave_and_sole_owner_cannot_leave(self):
        created = self.alice.post("/api/workspaces", json={"name": "成员退出"})
        workspace_id = created.json()["workspace"]["id"]
        added = self.alice.post(f"/api/workspaces/{workspace_id}/members",
                                json={"user_id": "bob"})

        leave = self.bob.post(f"/api/workspaces/{workspace_id}/leave")
        self.assertEqual(leave.status_code, 204, leave.text)
        self.assertIsNone(self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").first())
        sole_owner = self.alice.post(f"/api/workspaces/{workspace_id}/leave")
        self.assertEqual(sole_owner.status_code, 400, sole_owner.text)

    def test_removal_revokes_workspace_access_but_preserves_history_and_other_memberships(self):
        from models.collab import WorkItem

        created = self.alice.post("/api/workspaces", json={"name": "撤权保留历史"})
        workspace_id = created.json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        member_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").one().id
        task = WorkItem(workspace_id=workspace_id, number=1, identifier_prefix="WS",
                        title="保留的任务历史", creator_id="alice")
        self.db.add(task)
        self.db.commit()
        task_id = task.id

        removed = self.alice.delete(f"/api/workspaces/{workspace_id}/members/{member_id}")
        self.assertEqual(removed.status_code, 204, removed.text)
        denied = self.bob.get("/api/tasks", headers={"X-Workspace-ID": str(workspace_id)})
        self.assertEqual(denied.status_code, 404, denied.text)
        self.assertIsNotNone(self.db.get(WorkItem, task_id))
        self.assertGreater(self.db.query(WorkspaceMember).filter(
            WorkspaceMember.user_id == "bob",
            WorkspaceMember.workspace_id != workspace_id,
        ).count(), 0, "membership in another workspace must remain")

    def test_session_refresh_does_not_preserve_removed_workspace_access(self):
        from datetime import timedelta
        from models.session import SessionToken
        from services.session_service import hash_token
        from time_utils import utcnow

        workspace_id = self.alice.post("/api/workspaces", json={
            "name": "续签后撤销成员"}).json()["workspace"]["id"]
        added = self.alice.post(f"/api/workspaces/{workspace_id}/members",
                                json={"user_id": "bob"})
        self.assertEqual(201, added.status_code, added.text)
        member_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").one().id
        scope = {"X-Workspace-ID": str(workspace_id)}
        self.assertEqual(200, self.bob.get(f"/api/workspaces/{workspace_id}").status_code)
        self.assertEqual(200, self.bob.get("/api/tasks", headers=scope).status_code)

        old_cookie = self.bob.cookies.get("af_session")
        row = self.db.query(SessionToken).filter_by(token_hash=hash_token(old_cookie)).one()
        row.absolute_expires_at = utcnow() + timedelta(minutes=10)
        self.db.commit()
        refreshed = self.bob.post("/api/auth/refresh")
        self.assertEqual(200, refreshed.status_code, refreshed.text)
        self.assertTrue(refreshed.json()["renewed"])
        self.assertNotEqual(old_cookie, self.bob.cookies.get("af_session"))
        self.assertEqual(200, self.bob.get("/api/tasks", headers=scope).status_code)

        removed = self.alice.delete(f"/api/workspaces/{workspace_id}/members/{member_id}")
        self.assertEqual(204, removed.status_code, removed.text)
        self.assertEqual(200, self.bob.post("/api/auth/refresh").status_code)
        self.assertEqual(404, self.bob.get(f"/api/workspaces/{workspace_id}").status_code)
        self.assertEqual(404, self.bob.get("/api/tasks", headers=scope).status_code)
        self.assertNotIn(workspace_id, {workspace["id"] for workspace in
                         self.bob.get("/api/workspaces").json()["workspaces"]})

    def test_inbox_hides_task_snapshot_after_workspace_membership_is_revoked(self):
        from services import collab_service

        created = self.alice.post("/api/workspaces", json={"name": "收件箱撤权隔离"})
        workspace_id = created.json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        task = collab_service.create_item(
            self.db, creator="alice", title="私有任务快照", assignee_kind="member",
            assignee_id="bob", workspace_id=workspace_id, status="todo",
        )
        member = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob",
        ).one()

        visible_before_removal = self.bob.get(
            "/api/inbox", headers={"X-Workspace-ID": str(workspace_id)},
        )
        self.assertEqual(visible_before_removal.status_code, 200, visible_before_removal.text)
        before_items = (visible_before_removal.json()["action_required"]
                        + visible_before_removal.json()["muted"])
        self.assertTrue(any(item.get("title") == "私有任务快照" for item in before_items))
        inbox_item_id = next(item["id"] for item in before_items
                             if item.get("title") == "私有任务快照")
        default_workspace_inbox = self.bob.get("/api/inbox")
        self.assertEqual(default_workspace_inbox.status_code, 200, default_workspace_inbox.text)
        default_items = (default_workspace_inbox.json()["action_required"]
                         + default_workspace_inbox.json()["muted"])
        self.assertFalse(any(item.get("title") == "私有任务快照" for item in default_items))
        default_read_all = self.bob.post("/api/inbox/read-all")
        self.assertEqual(default_read_all.status_code, 200, default_read_all.text)
        self.assertEqual(default_read_all.json()["count"], 0)
        workspace_read_all = self.bob.post(
            "/api/inbox/read-all", headers={"X-Workspace-ID": str(workspace_id)},
        )
        self.assertEqual(workspace_read_all.status_code, 200, workspace_read_all.text)
        self.assertEqual(workspace_read_all.json()["count"], 1)
        cross_workspace_read = self.bob.post(f"/api/inbox/{inbox_item_id}/read")
        self.assertEqual(cross_workspace_read.status_code, 404, cross_workspace_read.text)

        removed = self.alice.delete(f"/api/workspaces/{workspace_id}/members/{member.id}")
        self.assertEqual(removed.status_code, 204, removed.text)

        inbox = self.bob.get("/api/inbox")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        visible_items = inbox.json()["action_required"] + inbox.json()["muted"]
        self.assertFalse(any(item.get("title") == "私有任务快照" for item in visible_items))
        revoked_workspace = self.bob.post(
            f"/api/inbox/{inbox_item_id}/read", headers={"X-Workspace-ID": str(workspace_id)},
        )
        self.assertEqual(revoked_workspace.status_code, 404, revoked_workspace.text)

    def test_inbox_unread_and_unarchive_actions_are_recipient_and_workspace_scoped(self):
        from models.collab import InboxItem
        from services import collab_service

        created = self.alice.post("/api/workspaces", json={"name": "收件箱操作隔离"})
        workspace_id = created.json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        task = collab_service.create_item(
            self.db, creator="alice", title="待跟进", assignee_kind="member", assignee_id="bob",
            workspace_id=workspace_id, status="todo",
        )
        collab_service.notify(self.db, task, "assigned", actor="alice", action_required=True)
        row = self.db.query(InboxItem).filter_by(
            user_id="bob", work_item_id=task.id,
        ).order_by(InboxItem.id.desc()).first()
        headers = {"X-Workspace-ID": str(workspace_id)}

        self.assertEqual(self.bob.post(f"/api/inbox/{row.id}/read", headers=headers).status_code, 200)
        unread = self.bob.post(f"/api/inbox/{row.id}/unread", headers=headers)
        self.assertEqual(unread.status_code, 200, unread.text)
        self.assertFalse(unread.json()["item"]["read"])
        self.assertEqual(self.bob.post(f"/api/inbox/{row.id}/archive", headers=headers).status_code, 200)
        archive_page = self.bob.get("/api/inbox/archived/page?limit=1&offset=0", headers=headers)
        self.assertEqual(archive_page.status_code, 200, archive_page.text)
        self.assertEqual(archive_page.json()["total"], 1)
        self.assertEqual([item["id"] for item in archive_page.json()["items"]], [row.id])
        restored = self.bob.post(f"/api/inbox/{row.id}/unarchive", headers=headers)
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertFalse(restored.json()["item"]["archived"])

        self.assertEqual(self.alice.post(f"/api/inbox/{row.id}/unread", headers=headers).status_code, 404)
        member = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").one()
        self.alice.delete(f"/api/workspaces/{workspace_id}/members/{member.id}")
        revoked = self.bob.post(f"/api/inbox/{row.id}/unarchive", headers=headers)
        self.assertEqual(revoked.status_code, 404, revoked.text)

    def test_inbox_unread_summary_counts_only_currently_visible_workspace_items(self):
        from models.project import Project, ProjectMember
        from services.collab_service import create_item, notify

        created = self.alice.post("/api/workspaces", json={"name": "第二收件箱工作区"})
        self.assertEqual(201, created.status_code, created.text)
        other_workspace_id = created.json()["workspace"]["id"]
        added = self.alice.post(f"/api/workspaces/{other_workspace_id}/members",
                                json={"user_id": "bob"})
        self.assertEqual(201, added.status_code, added.text)

        visible_task = create_item(
            self.db, creator="alice", title="可见的跨工作区通知",
            assignee_kind="member", assignee_id="bob", workspace_id=other_workspace_id,
        )
        notify(self.db, visible_task, "assigned", actor="alice", action_required=True)

        private_project = Project(owner_id="alice", name="已撤权项目", visibility="private")
        self.db.add(private_project)
        self.db.flush()
        project_member = ProjectMember(project_id=private_project.id, user_id="bob", added_by="alice")
        self.db.add(project_member)
        self.db.flush()
        hidden_task = create_item(self.db, creator="alice", title="不应计数的旧通知")
        hidden_task.project_id = private_project.id
        self.db.commit()
        notify(self.db, hidden_task, "comment", actor="alice", mentions=["bob"],
               body="撤权后不可见")
        self.db.delete(project_member)
        self.db.commit()

        response = self.bob.get("/api/inbox/unread-summary")
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual([{"workspace_id": str(other_workspace_id), "count": 1}], response.json())
        self.assertNotIn("title", response.text)
        self.assertNotIn("不应计数的旧通知", response.text)

    def test_archived_inbox_facets_filter_and_count_visible_actor_status_priority(self):
        from models.collab import InboxItem
        from models.project import Project, ProjectMember
        from services import collab_service

        created = self.alice.post("/api/workspaces", json={"name": "归档筛选"})
        workspace_id = created.json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        headers = {"X-Workspace-ID": str(workspace_id)}
        rows = []
        for title, status, priority, event_type, actor in (
            ("Alice task", "todo", "high", "assigned", "alice"),
            ("Agent task", "done", "low", "comment", "agent:23"),
            ("System task", "blocked", "medium", "status", "system"),
        ):
            task = collab_service.create_item(
                self.db, creator="alice", title=title, assignee_kind="member",
                assignee_id="bob", workspace_id=workspace_id, status=status,
                priority_level=priority,
            )
            collab_service.notify(self.db, task, event_type, actor=actor,
                                  action_required=event_type == "assigned")
            item = self.db.query(InboxItem).filter_by(
                user_id="bob", work_item_id=task.id,
            ).order_by(InboxItem.id.desc()).first()
            rows.append(item)
        legacy_task = collab_service.create_item(
            self.db, creator="alice", title="历史 actor 未知", assignee_kind="member",
            assignee_id="bob", workspace_id=workspace_id, status="backlog", priority_level="none",
        )
        legacy_row = self.db.query(InboxItem).filter_by(
            user_id="bob", work_item_id=legacy_task.id,
        ).one()
        legacy_row.actor_type = None
        legacy_row.actor_id = None
        legacy_row.archived_at = legacy_task.created_at
        private_project = Project(owner_id="alice", name="私有归档筛选", visibility="private",
                                  workspace_id=workspace_id)
        self.db.add(private_project)
        self.db.flush()
        project_member = ProjectMember(project_id=private_project.id, user_id="bob", added_by="alice")
        self.db.add(project_member)
        hidden_task = collab_service.create_item(
            self.db, creator="alice", title="撤权后不应出现在分面",
            workspace_id=workspace_id, status="todo", priority_level="urgent",
        )
        hidden_task.project_id = private_project.id
        self.db.commit()
        collab_service.notify(self.db, hidden_task, "comment", actor="alice", mentions=["bob"])
        hidden_row = self.db.query(InboxItem).filter_by(user_id="bob", work_item_id=hidden_task.id).one()
        self.db.delete(project_member)
        hidden_row.archived_at = hidden_task.created_at
        self.db.commit()
        rows.append(legacy_row)
        self.bob.post(f"/api/inbox/{rows[1].id}/read", headers=headers)
        for row in rows:
            response = self.bob.post(f"/api/inbox/{row.id}/archive", headers=headers)
            self.assertEqual(200, response.status_code, response.text)

        facets = self.bob.get("/api/inbox/archived/facets", headers=headers)
        self.assertEqual(200, facets.status_code, facets.text)
        self.assertEqual({"todo": 1, "done": 1, "blocked": 1, "backlog": 1}, facets.json()["statuses"])
        self.assertEqual({"high": 1, "low": 1, "medium": 1, "none": 1}, facets.json()["priorities"])
        self.assertEqual({"member:alice": 1, "agent:23": 1, "system": 1, "unknown": 1}, facets.json()["actors"])
        self.assertEqual(3, facets.json()["unread_count"])

        filtered = self.bob.get(
            "/api/inbox/archived/facets?statuses=todo&actors=member:alice", headers=headers,
        )
        self.assertEqual(200, filtered.status_code, filtered.text)
        self.assertEqual({"todo": 1}, filtered.json()["statuses"])
        self.assertEqual({"high": 1}, filtered.json()["priorities"])
        self.assertEqual({"member:alice": 1}, filtered.json()["actors"])
        self.assertEqual(1, filtered.json()["unread_count"])
        page = self.bob.get(
            "/api/inbox/archived/page?statuses=todo&priorities=high&actors=member:alice&unread_only=true",
            headers=headers,
        )
        self.assertEqual(200, page.status_code, page.text)
        self.assertEqual(1, page.json()["total"])
        self.assertEqual([rows[0].id], [item["id"] for item in page.json()["items"]])
        self.assertEqual(400, self.bob.get(
            "/api/inbox/archived/facets?actors=invalid", headers=headers,
        ).status_code)

    def test_workspace_row_lock_prevents_concurrent_removal_of_all_owners(self):
        from concurrent.futures import ThreadPoolExecutor

        created = self.alice.post("/api/workspaces", json={"name": "并发 owner 保护"})
        workspace_id = created.json()["workspace"]["id"]
        self.alice.post(f"/api/workspaces/{workspace_id}/members", json={"user_id": "bob"})
        bob_membership = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="bob").one()
        bob_membership.role = "owner"
        self.db.commit()
        alice_membership_id = self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, user_id="alice").one().id
        bob_membership_id = bob_membership.id

        def remove_as(user_id, target_id):
            return self.client(user_id).delete(
                f"/api/workspaces/{workspace_id}/members/{target_id}")

        with ThreadPoolExecutor(max_workers=2) as pool:
            alice_remove = pool.submit(remove_as, "alice", bob_membership_id)
            bob_remove = pool.submit(remove_as, "bob", alice_membership_id)
            responses = [alice_remove.result(), bob_remove.result()]

        self.assertEqual(sorted(response.status_code for response in responses), [204, 404])
        self.assertEqual(self.db.query(WorkspaceMember).filter_by(
            workspace_id=workspace_id, role="owner").count(), 1)


if __name__ == "__main__":
    unittest.main()
