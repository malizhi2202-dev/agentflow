"""Shared isolated database fixture for chat-service persistence tests."""
import unittest
from unittest.mock import patch
from services.chat_service import ChatService


class ChatDatabaseHarness:
    def setUp(self):
        from contextlib import ExitStack
        from sqlalchemy.orm import sessionmaker
        from models import Base
        from models.agent import Agent
        from models.workspace import Workspace, WorkspaceMember
        from services.encryption_service import encrypt
        from tests._mysql_harness import disposable_mysql_database
        self._database = disposable_mysql_database()
        self.engine = self._database.__enter__()
        self.addCleanup(self._database.__exit__, None, None, None)
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, autoflush=False)()
        self.db.add(Workspace(id=1, name="默认工作区", slug="default", description="",
                              issue_prefix="TASK", issue_counter=0, created_by="system"))
        self.db.add(WorkspaceMember(workspace_id=1, user_id="admin", role="admin"))
        self.agent = Agent(id=15, owner_id="admin", name="测试Agent", runtime="custom",
                           system_prompt="You are helpful", description="测试描述",
                           role_def="回答问题", sop="核实结果", model_provider="openai",
                           model_name="test", api_key_encrypted=encrypt("test-key"))
        self.db.add(self.agent)
        self.db.commit()
        self.cs = ChatService()
        self.patches = ExitStack()
        self.patches.enter_context(patch("services.execution_contract.assert_can_execute"))
        self.patches.enter_context(patch("services.chat_service.runtime_exec.enabled", return_value=False))
        self.patches.enter_context(patch("services.chat_service.tracer.trace_model_call"))
        self.patches.enter_context(patch("services.chat_service.log_audit"))

    def tearDown(self):
        self.patches.close()
        self.db.close()

