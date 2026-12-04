"""Exercise real login and unified-team interactions in an isolated browser stack."""
from __future__ import annotations

import json
import datetime
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from passwords import hash_password
from mysql_acceptance_db import MySQLTestConnection, disposable_mysql_url


def seed_decision_history_candidate(
    *, online_scene: bool, archive_history_agent: bool = False,
    ensure_chat_workspace_membership: bool = False,
) -> dict[str, int]:
    """Seed one completed, redaction-safe triage run for the UI acceptance flow."""
    from database import SessionLocal, init_db
    from models.agent import Agent
    from models.chat_run import ChatRun
    from models.conversation import Conversation
    from models.domain import Domain
    from models.message import Message
    from models.workspace import Workspace, WorkspaceMember
    from models.agent_memory import AgentMemory
    from models.knowledge_source import KnowledgeSource
    from models.finetune_source_consent import FinetuneSourceConsent
    from models.runtime_registry import RuntimeRegistry
    from models.collab import WorkItemRun
    from models.tool import Tool
    from time_utils import utcnow

    init_db()
    db = SessionLocal()
    try:
        domain = Domain(name="浏览器验收评测域", owner_id="alice", finetune_enabled=True)
        db.add(domain)
        db.flush()
        history_workspace_id = 1
        if archive_history_agent or ensure_chat_workspace_membership:
            workspace = db.query(Workspace).filter_by(slug="default").one()
            history_workspace_id = int(workspace.id)
            membership = db.query(WorkspaceMember.id).filter_by(
                workspace_id=workspace.id, user_id="alice",
            ).first()
            if membership is None:
                db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
                db.flush()
        agent = Agent(
            owner_id="alice", name="历史样例验收 Agent", description="",
            runtime="dsh", model_provider="cli", model_name="headless",
            api_key_encrypted="", model_config_json={}, status=("archived" if archive_history_agent else "running"),
            visibility="private", domain_id=domain.id,
        )
        db.add(agent)
        db.flush()
        handoff_agent = Agent(
            owner_id="alice", name="浏览器接力验收 Agent", description="跨 Agent 会话接力浏览器测试",
            runtime="dsh", model_provider="cli", model_name="headless",
            api_key_encrypted="", model_config_json={}, status="running",
            visibility="private", domain_id=domain.id,
        )
        db.add(handoff_agent)
        db.flush()
        knowledge_source = KnowledgeSource(
            agent_id=agent.id, owner_id="alice", name="浏览器验收公开手册",
            source_type="local_file", url="file:///private/browser-acceptance/manual.md",
            config_json={"api_key": "must-never-appear"}, enabled=True,
            visibility="public", status="indexed", file_path="/private/browser-acceptance/manual.md",
            index_generation=1,
        )
        db.add(knowledge_source)
        db.flush()
        db.add(AgentMemory(
            agent_id=agent.id, owner_id="alice", key="browser-manual_chunk_1",
            value=json.dumps({"source_id": knowledge_source.id,
                              "text": "浏览器验收知识挂载内容：部署窗口为周三夜间。"}, ensure_ascii=False),
            memory_type="document", priority=5,
        ))
        bob_agent = Agent(
            owner_id="bob", name="浏览器验收 Bob Agent", description="",
            runtime="dsh", model_provider="cli", model_name="headless",
            api_key_encrypted="", model_config_json={}, status="running",
            visibility="private",
        )
        db.add(bob_agent)
        db.flush()
        shared_knowledge_source = KnowledgeSource(
            agent_id=bob_agent.id, owner_id="bob", name="Bob 公开验收手册",
            source_type="local_file", url="file:///private/bob/browser-acceptance.md",
            config_json={"api_key": "bob-source-secret"}, enabled=True,
            visibility="public", status="indexed", file_path="/private/bob/browser-acceptance.md",
            index_generation=1,
        )
        db.add(shared_knowledge_source)
        db.flush()
        db.add(AgentMemory(
            agent_id=bob_agent.id, owner_id="bob", key="browser-shared-manual_chunk_1",
            value=json.dumps({"source_id": shared_knowledge_source.id,
                              "text": "BROWSER_CROSS_OWNER_KNOWLEDGE_CANARY：周四仅允许 Alice 使用稳定 public mount。"},
                             ensure_ascii=False),
            memory_type="document", priority=5,
        ))
        conversation = Conversation(
            agent_id=agent.id, owner_id="alice", workspace_id=history_workspace_id,
            channel_type="web",
            title="A1 归档 Agent 历史验收",
        )
        db.add(conversation)
        db.flush()
        user_message = Message(
            conversation_id=conversation.id, role="user",
            content=("A1_HISTORY_USER_CANARY" if archive_history_agent
                     else "请帮我处理需求，联系邮箱 alice@example.com"), status="done",
        )
        agent_message = Message(
            conversation_id=conversation.id, role="agent",
            content=("A1_HISTORY_AGENT_CANARY" if archive_history_agent else "已完成。"), status="done",
            decision_json={"intent": "workspace_action", "confidence": 0.92,
                           "probabilities": {"workspace_action": 0.92}},
        )
        db.add_all((user_message, agent_message))
        db.flush()
        db.add(ChatRun(
            conversation_id=conversation.id, user_message_id=user_message.id,
            agent_message_id=agent_message.id, runtime_name="platform",
            execution_mode="sync", status="done", attempts=1,
        ))
        # Historical conversation training is opt-in; seed the explicit owner
        # consent event required by the product ACL instead of relying on a
        # pre-consent default.
        db.add(FinetuneSourceConsent(
            owner_id="alice", domain_id=domain.id, source_type="conversation",
            source_id=conversation.id, allowed=True,
        ))
        # Offline mode proves durable queuing; online mode uses a deterministic
        # isolated CLI fixture and never calls a developer's DSh account.
        runtime_usage_row = RuntimeRegistry(
            machine_id="browser-acceptance-offline", machine_name="Browser acceptance offline",
            cli="dsh", protocol_family="exec", owner_id="alice", visibility="private",
            # The online browser flow exercises many pages before invoking the
            # Project scene. Keep this deterministic fixture online throughout
            # that flow instead of letting its initial heartbeat age out.
            last_seen=(utcnow() + datetime.timedelta(minutes=30) if online_scene else
                       utcnow() - datetime.timedelta(days=1)),
        )
        db.add(runtime_usage_row)
        db.flush()
        db.add(WorkItemRun(
            work_item_id=0, run_id="browser-runtime-usage-fixture", agent_id=agent.id,
            originator_id="alice", status="succeeded", runtime_registry_id=runtime_usage_row.id,
            started_at=utcnow() - datetime.timedelta(minutes=1), finished_at=utcnow(),
            usage_provider="cli", usage_model="headless", usage_input_tokens=42,
            usage_output_tokens=7, usage_cache_read_tokens=0, usage_cache_write_tokens=0,
        ))
        public_skill = Tool(
            owner_id="bob", type="skill", name="浏览器验收公开技能",
            description="跨用户安全目录验收", visibility="public",
            permissions=["catalog-secret-permission"],
            mcp_host_config={"token": "catalog-secret-token"},
            config_json={"secret": "catalog-secret-config"},
            content_md="catalog-secret-content",
            files_json=[{"path": "SKILL.md", "content": "catalog-secret-file"}],
        )
        disabled_skill = Tool(
            owner_id="bob", type="skill", name="浏览器验收停用技能",
            description="不应出现在目录", visibility="public", status="disabled",
        )
        public_mcp = Tool(
            owner_id="bob", type="mcp", name="浏览器验收公开 MCP",
            description="MCP 安全目录验收", visibility="public",
            mcp_host_config={"transport": "http", "url": "https://mcp.example.test",
                             "headers": {"Authorization": "Bearer mcp-catalog-secret"}},
        )
        db.add_all((public_skill, disabled_skill, public_mcp))
        db.flush()
        db.commit()
        return {
            "domain_id": int(domain.id),
            "agent_id": int(agent.id),
            "history_conversation_id": int(conversation.id),
            "usage_runtime_id": int(runtime_usage_row.id),
            "handoff_agent_id": int(handoff_agent.id),
            "knowledge_source_id": int(knowledge_source.id),
            "shared_source_agent_id": int(bob_agent.id),
            "shared_knowledge_source_id": int(shared_knowledge_source.id),
            "public_skill_id": int(public_skill.id),
            "disabled_skill_id": int(disabled_skill.id),
            "public_mcp_id": int(public_mcp.id),
        }
    finally:
        db.close()


def seed_project_task_assignment_team(leader_agent_id: int) -> int:
    """Seed one private Team with Alice as owner and the deterministic Agent as Leader."""
    from database import SessionLocal
    from models.teams import Team, TeamAgentMember, TeamMember

    db = SessionLocal()
    try:
        team = Team(slug="browser-task-team", name="浏览器任务团队",
                    owner_user_id="alice", status="active",
                    leader_agent_id=leader_agent_id)
        db.add(team)
        db.flush()
        db.add_all([
            TeamMember(team_id=team.id, user_id="alice", role="owner"),
            TeamAgentMember(team_id=team.id, agent_id=leader_agent_id, role="leader"),
        ])
        db.commit()
        return int(team.id)
    finally:
        db.close()


def seed_task_filter_date_running(
    agent_id: int, *, include_updated_empty_fixtures: bool = False,
) -> dict[str, object]:
    """Seed discriminating created/updated-date and running UI filter rows."""
    from database import SessionLocal
    from models.collab import WorkItem, WorkItemRun
    from models.workspace import Workspace, WorkspaceMember
    from time_utils import utcnow

    now = utcnow()
    db = SessionLocal()
    try:
        workspace = db.query(Workspace).filter_by(slug="default").one()
        membership = db.query(WorkspaceMember).filter_by(
            workspace_id=workspace.id, user_id="alice",
        ).first()
        if membership is None:
            db.add(WorkspaceMember(workspace_id=workspace.id, user_id="alice", role="member"))
            db.flush()
        ids: dict[str, object] = {}
        fixture_created_at: dict[str, str] = {}
        fixture_updated_at: dict[str, str] = {}
        old_created = now - datetime.timedelta(days=3)
        fixtures = (
            (
                ("today_running", "筛选日期今天运行任务", now, now, True),
                ("today_idle", "筛选日期今天未运行任务", now, now, False),
                ("old_running", "筛选日期旧运行任务", old_created, old_created, True),
            ) if not include_updated_empty_fixtures else (
                ("today_running", "筛选日期今天运行任务", now, now, True),
                ("today_idle", "筛选日期今天未运行任务", now, now, False),
                ("old_running", "筛选日期旧创建今天更新运行任务", old_created, now, True),
                ("old_idle", "筛选日期旧创建昨天更新空运行任务",
                 old_created, now - datetime.timedelta(days=1), False),
            )
        )
        for number, (key, title, created_at, updated_at, running) in enumerate(fixtures, start=1):
            item = WorkItem(
                workspace_id=workspace.id, number=number, creator_id="alice", title=title,
                status="todo", triage_state="triaged", priority=80,
                priority_level="high",
                assignee_kind="agent" if running else None,
                assignee_id=str(agent_id) if running else None,
                created_at=created_at, updated_at=updated_at,
            )
            db.add(item)
            db.flush()
            ids[key] = int(item.id)
            fixture_created_at[key] = created_at.isoformat() + "Z"
            fixture_updated_at[key] = updated_at.isoformat() + "Z"
            if running:
                db.add(WorkItemRun(
                    work_item_id=item.id, run_id=f"filter-running-{key}",
                    agent_id=agent_id, status="running", started_at=now,
                ))
        db.commit()
        ids["workspace_id"] = int(workspace.id)
        ids["created_at"] = fixture_created_at
        ids["updated_at"] = fixture_updated_at
        return ids
    finally:
        db.close()

FRONTEND = ROOT / "frontend"
PLAYWRIGHT_ROOT = Path(os.environ.get(
    "PLAYWRIGHT_NODE_MODULES", str(Path.home() / ".npm" / "_npx" / "e41f203b7505f1fb" / "node_modules"),
))
CHROME = os.environ.get("PLAYWRIGHT_CHROME", "")
FLOW = ROOT / "scripts" / "e2e" / "browser_flow.cjs"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> int:
    mode = os.environ.get("BROWSER_ACCEPTANCE_MODE", "offline").strip().lower()
    if mode not in {"offline", "online"}:
        raise ValueError("BROWSER_ACCEPTANCE_MODE must be offline or online")
    a1_chat_isolation_only = os.environ.get("A1_CHAT_ISOLATION_UI_ONLY") == "1"
    if a1_chat_isolation_only and mode != "offline":
        raise ValueError("A1_CHAT_ISOLATION_UI_ONLY must run with BROWSER_ACCEPTANCE_MODE=offline")
    a1_unassigned_ui_only = os.environ.get("A1_UNASSIGNED_UI_ONLY") == "1"
    if a1_unassigned_ui_only and mode != "offline":
        raise ValueError("A1_UNASSIGNED_UI_ONLY must run with BROWSER_ACCEPTANCE_MODE=offline")
    chat_agent_handoff_ui_only = os.environ.get("CHAT_AGENT_HANDOFF_UI_ONLY") == "1"
    if chat_agent_handoff_ui_only and mode != "offline":
        raise ValueError("CHAT_AGENT_HANDOFF_UI_ONLY must run with BROWSER_ACCEPTANCE_MODE=offline")
    chat_suggestions_only = os.environ.get("CHAT_SUGGESTION_UI_ONLY") == "1"
    database_url = disposable_mysql_url()
    evaluation_domain_id = seed_decision_history_candidate(
        online_scene=(mode == "online"), archive_history_agent=a1_chat_isolation_only,
        ensure_chat_workspace_membership=(a1_unassigned_ui_only or chat_agent_handoff_ui_only
                                          or chat_suggestions_only),
    )
    password = secrets.token_urlsafe(24)
    feedback_only = os.environ.get("FEEDBACK_UI_ONLY") == "1"
    onboarding_only = os.environ.get("ONBOARDING_UI_ONLY") == "1"
    cli_login_only = os.environ.get("CLI_LOGIN_UI_ONLY") == "1"
    session_refresh_only = os.environ.get("SESSION_REFRESH_UI_ONLY") == "1"
    view_pref_only = os.environ.get("VIEW_PREF_UI_ONLY") == "1"
    task_attachments_only = os.environ.get("TASK_ATTACHMENTS_UI_ONLY") == "1"
    source_context_only = os.environ.get("SOURCE_CONTEXT_UI_ONLY") == "1"
    project_task_assign_only = os.environ.get("PROJECT_TASK_ASSIGN_UI_ONLY") == "1"
    project_task_assign_team_only = os.environ.get("PROJECT_TASK_ASSIGN_TEAM_UI_ONLY") == "1"
    task_filter_only = os.environ.get("TASK_FILTER_UI_ONLY") == "1"
    task_filter_null_only = os.environ.get("TASK_FILTER_NULL_UI_ONLY") == "1"
    task_filter_date_running_only = os.environ.get("TASK_FILTER_DATE_RUNNING_UI_ONLY") == "1"
    task_filter_updated_empty_only = os.environ.get("TASK_FILTER_UPDATED_EMPTY_UI_ONLY") == "1"
    task_comment_child_only = os.environ.get("TASK_COMMENT_CHILD_UI_ONLY") == "1"
    assignment_team_id = (seed_project_task_assignment_team(evaluation_domain_id["agent_id"])
                          if project_task_assign_team_only else None)
    task_filter_date_running_ids = (
        seed_task_filter_date_running(
            evaluation_domain_id["agent_id"],
            include_updated_empty_fixtures=task_filter_updated_empty_only,
        ) if task_filter_date_running_only or task_filter_updated_empty_only else None
    )
    feedback_canary = f"FEEDBACK_BROWSER_{secrets.token_hex(8)}" if feedback_only else ""
    decision_opt_in_only = os.environ.get("DECISION_OPT_IN_UI_ONLY") == "1"
    runtime_usage_only = os.environ.get("RUNTIME_USAGE_UI_ONLY") == "1"
    runtime_rename_only = os.environ.get("RUNTIME_RENAME_UI_ONLY") == "1"
    runtime_model_only = os.environ.get("RUNTIME_MODEL_UI_ONLY") == "1"
    swarm_only = os.environ.get("SWARM_UI_ONLY") == "1"
    web_nav_smoke_only = os.environ.get("WEB_NAV_SMOKE_UI_ONLY") == "1"
    decision_default_canary = f"DECISION_DEFAULT_{secrets.token_hex(8)}" if decision_opt_in_only else ""
    decision_override_canary = f"DECISION_OVERRIDE_{secrets.token_hex(8)}" if decision_opt_in_only else ""
    with tempfile.TemporaryDirectory(prefix="agentflow-browser-") as temp:
        root = Path(temp)
        workspace = root / "workspace"
        workspace.mkdir()
        cli_fixture = root / "browser_scene_cli.py"
        cli_fixture.write_text(
            "import os, sys, time\n"
            "prompt = sys.argv[-1] if len(sys.argv) > 1 else ''\n"
            "if 'Generate concise follow-up suggestions' in prompt:\n"
            "    print('{\\\"actions\\\":[{\\\"label\\\":\\\"继续比较风险\\\",\\\"prompt\\\":\\\"请进一步比较这个方案的主要风险。\\\",\\\"primary\\\":true}]}')\n"
            "elif '继续前轮' in prompt:\n"
            "    print('已接续：琥珀海岸')\n"
            "elif '跨 Agent 专属事实' in prompt:\n"
            "    print('已记录：琥珀海岸')\n"
            "elif '浏览器撤权在途检测' in prompt:\n"
            "    with open(os.environ['BROWSER_CLI_PROMPT_PATH'], 'w', encoding='utf-8') as f:\n"
            "        f.write(prompt)\n"
            "    open(os.environ['BROWSER_CLI_STARTED_PATH'], 'w').close()\n"
            "    deadline = time.monotonic() + 30\n"
            "    while not os.path.exists(os.environ['BROWSER_CLI_RELEASE_PATH']):\n"
            "        if time.monotonic() >= deadline: raise SystemExit('revocation gate timed out')\n"
            "        time.sleep(0.05)\n"
            "    print('STALE_KNOWLEDGE_SCENE_OUTPUT')\n"
            "elif '浏览器草稿恢复异步停止' in prompt:\n"
            "    with open(os.environ['BROWSER_DRAFT_PROMPT_PATH'], 'w', encoding='utf-8') as f:\n"
            "        f.write(prompt)\n"
            "    open(os.environ['BROWSER_DRAFT_STARTED_PATH'], 'w').close()\n"
            "    deadline = time.monotonic() + 30\n"
            "    while not os.path.exists(os.environ['BROWSER_DRAFT_RELEASE_PATH']):\n"
            "        if time.monotonic() >= deadline: raise SystemExit('draft restore gate timed out')\n"
            "        time.sleep(0.05)\n"
            "    print('STALE_STOPPED_CHAT_OUTPUT')\n"
            "else:\n"
            "    print('PROJECT_SCENE_ONLINE_RESULT')\n",
            encoding="utf-8",
        )
        cli_started_flag = root / "browser-scene-cli-started"
        cli_release_flag = root / "browser-scene-cli-release"
        cli_prompt_path = root / "browser-scene-cli-prompt.json"
        draft_started_flag = root / "browser-draft-cli-started"
        draft_release_flag = root / "browser-draft-cli-release"
        draft_prompt_path = root / "browser-draft-cli-prompt.json"
        users = [{"id": uid, "name": uid, "role": role, "active": True,
                  "password_hash": hash_password(password), "must_change_password": False,
                  "custom_permissions": ["project:read", "project:write"], "project_ids": []}
                 for uid, role in (("admin", "admin"), ("alice", "member"), ("bob", "member"))]
        (root / "users.json").write_text(json.dumps({"users": users}))
        backend_port, frontend_port = free_port(), free_port()
        backend_url = f"http://127.0.0.1:{backend_port}"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "backend"), PROJECT_ROOT=str(workspace),
                   PROJECT_CONFIG_FILE=str(root / "project-state.json"),
                   MEMORY_UPLOAD_ROOT=str(root / "uploads" / "project-memory"),
                   DATABASE_URL=database_url, DEPLOY_MODE="localhost",
                   AUTH_DEBUG_HEADER_ENABLED="false", RUNTIME_EXEC_ENABLED="false",
                   METRICS_DEMO="false")
        # The offline case still enables delegated execution so the stale
        # registry row gates claims. Keep the local fixture from registering as
        # a server-shared online runtime in that case.
        env["RUNTIME_EXEC_ENABLED"] = "true"
        env["SERVER_SHARED_RUNTIMES_ENABLED"] = "true" if mode == "online" else "false"
        env["RUNTIME_CMD_DSH"] = f"{sys.executable} {cli_fixture} {{prompt}}"
        env["RSI_CLI_NODE"] = sys.executable
        env["RSI_CLI_DSH_BIN"] = str(cli_fixture)
        env["RSI_CLI_DSH_PROFILE"] = "browser-acceptance"
        env["BROWSER_CLI_STARTED_PATH"] = str(cli_started_flag)
        env["BROWSER_CLI_RELEASE_PATH"] = str(cli_release_flag)
        env["BROWSER_CLI_PROMPT_PATH"] = str(cli_prompt_path)
        env["BROWSER_DRAFT_STARTED_PATH"] = str(draft_started_flag)
        env["BROWSER_DRAFT_RELEASE_PATH"] = str(draft_release_flag)
        env["BROWSER_DRAFT_PROMPT_PATH"] = str(draft_prompt_path)
        log = (root / "server.log").open("w")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                                   "--port", str(backend_port)], cwd=ROOT / "backend", env=env,
                                  stdout=log, stderr=log)
        try:
            # Startup applies the full MySQL migration set; allow for a busy
            # local database instead of treating a slow migration as a dead app.
            for _ in range(600):
                if server.poll() is not None:
                    raise RuntimeError(f"isolated backend exited: {log.name}")
                try:
                    if httpx.get(backend_url + "/api/auth/me", timeout=1).status_code == 401:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.2)
            else:
                raise TimeoutError(f"isolated backend startup timed out; see {log.name}")

            # Fail before the long UI flow if a shared server runtime has
            # silently turned the intended offline DSh fixture online.
            from database import SessionLocal
            from models.runtime_registry import RuntimeRegistry
            from services.runtime_registry import _status
            with SessionLocal() as verify_db:
                dsh_rows = verify_db.query(RuntimeRegistry).filter_by(cli="dsh").all()
                online_dsh = any(_status(row.last_seen) == "online" for row in dsh_rows)
            if online_dsh != (mode == "online"):
                raise RuntimeError(f"browser {mode} runtime fixture mismatch: online_dsh={online_dsh}")

            if onboarding_only:
                from services import user_store
                user_store.upsert({"id": "onboard", "name": "onboard", "role": "member",
                                   "password_hash": hash_password(password), "active": True,
                                   "custom_permissions": ["project:read", "project:write"]})

            config = {"frontend": str(FRONTEND), "playwrightRoot": str(PLAYWRIGHT_ROOT),
                      "chrome": str(CHROME), "frontendPort": frontend_port,
                      "backendUrl": backend_url, "password": password,
                      "evaluationDomainId": evaluation_domain_id["domain_id"],
                      "knowledgeSourceId": evaluation_domain_id["knowledge_source_id"],
                      "publicSkillId": evaluation_domain_id["public_skill_id"],
                      "disabledSkillId": evaluation_domain_id["disabled_skill_id"],
                      "publicMcpId": evaluation_domain_id["public_mcp_id"],
                      "agentId": evaluation_domain_id["agent_id"],
                      "handoffAgentId": evaluation_domain_id["handoff_agent_id"],
                      "sharedSourceAgentId": evaluation_domain_id["shared_source_agent_id"],
                      "sharedKnowledgeSourceId": evaluation_domain_id["shared_knowledge_source_id"],
                      "mode": mode,
                      "a1ChatIsolationOnly": a1_chat_isolation_only,
                      "a1UnassignedUiOnly": a1_unassigned_ui_only,
                      "chatAgentHandoffUiOnly": chat_agent_handoff_ui_only,
                      "chatSuggestionsOnly": chat_suggestions_only,
                      "historyConversationId": evaluation_domain_id["history_conversation_id"],
                      "cliStartedPath": str(cli_started_flag),
                      "cliReleasePath": str(cli_release_flag),
                      "cliPromptPath": str(cli_prompt_path),
                      "draftStartedPath": str(draft_started_flag),
                      "draftReleasePath": str(draft_release_flag),
                      "draftPromptPath": str(draft_prompt_path),
                      "draftScreenshotPath": f"/tmp/agentflow-chat-draft-{mode}-{os.getpid()}.png",
                      "projectSceneOnline": mode == "online",
                      "quickActionsOnly": os.environ.get("QACT_UI_ONLY") == "1",
                      "cliLoginOnly": cli_login_only,
                      "sessionRefreshOnly": session_refresh_only,
                      "viewPrefOnly": view_pref_only,
                      "taskAttachmentsOnly": task_attachments_only,
                      "sourceContextOnly": source_context_only,
                      "projectTaskAssignOnly": project_task_assign_only,
                      "projectTaskAssignTeamOnly": project_task_assign_team_only,
                      "taskFilterOnly": task_filter_only,
                      "taskFilterNullOnly": task_filter_null_only,
                      "taskFilterDateRunningOnly": task_filter_date_running_only,
                      "taskFilterUpdatedEmptyOnly": task_filter_updated_empty_only,
                      "taskFilterDateRunningIds": task_filter_date_running_ids,
                      "taskCommentChildOnly": task_comment_child_only,
                      "assignmentTeamId": assignment_team_id,
                      "cliScriptPath": str(ROOT / "scripts" / "agentflow_cli.py"),
                      "cliConfigPath": str(root / "browser-cli.json"),
                      "cliCallbackHost": os.environ.get("CLI_CALLBACK_HOST", ""),
                      "python": sys.executable,
                      "feedbackOnly": feedback_only,
                      "feedbackCanary": feedback_canary,
                      "decisionOptInOnly": decision_opt_in_only,
                      "runtimeUsageOnly": runtime_usage_only,
                      "runtimeRenameOnly": runtime_rename_only,
                      "runtimeModelOnly": runtime_model_only,
                      "swarmOnly": swarm_only,
                      "webNavSmokeOnly": web_nav_smoke_only,
                      "usageRuntimeId": evaluation_domain_id["usage_runtime_id"],
                      "decisionDefaultCanary": decision_default_canary,
                      "decisionOverrideCanary": decision_override_canary,
                      "queueOnly": os.environ.get("QUEUE_UI_ONLY") == "1"}
            config["onboardingOnly"] = onboarding_only
            config["loginUser"] = "onboard" if onboarding_only else "admin" if web_nav_smoke_only else "alice"
            node_env = dict(os.environ, BROWSER_ACCEPTANCE_CONFIG=json.dumps(config))
            result = subprocess.run(["node", str(FLOW)], cwd=FRONTEND, env=node_env, check=False)
            return_code = result.returncode
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
            log.close()
    if return_code == 0 and feedback_only:
        with MySQLTestConnection() as connection:
            rows = connection.execute(
                "SELECT user_id, workspace_id, kind, `metadata` FROM feedback WHERE message = ?",
                (feedback_canary,),
            ).fetchall()
        if len(rows) != 1:
            raise AssertionError(f"feedback canary has {len(rows)} persisted rows, expected exactly one")
        user_id, workspace_id, kind, metadata = rows[0]
        if user_id != "alice" or not workspace_id or kind != "bug":
            raise AssertionError("feedback row lost its authenticated user, workspace, or category")
        if isinstance(metadata, bytes):
            metadata = metadata.decode("utf-8")
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        submitted_url = urlsplit(metadata.get("url", ""))
        if submitted_url.path != "/" or submitted_url.query or submitted_url.fragment:
            raise AssertionError(f"feedback metadata URL included more than the path: {metadata.get('url')!r}")
        print(json.dumps({"feedback_persisted": True, "mode": mode,
                          "user_id": user_id, "workspace_id": workspace_id,
                          "kind": kind, "url_path_only": True}))
    if return_code == 0 and decision_opt_in_only:
        with MySQLTestConnection() as connection:
            rows = connection.execute(
                "SELECT m.content, c.decision_model_enabled, r.decision_model_enabled "
                "FROM chat_runs r JOIN conversations c ON c.id=r.conversation_id "
                "JOIN messages m ON m.id=r.user_message_id "
                "WHERE m.content IN (?, ?) ORDER BY m.id",
                (decision_default_canary, decision_override_canary),
            ).fetchall()
        expected = (
            (decision_default_canary, 1, 1),
            (decision_override_canary, 1, 0),
        )
        if rows != expected:
            raise AssertionError(f"decision model choices were not persisted as expected: {rows!r}")
        print(json.dumps({"decision_model_choices_persisted": True, "mode": mode,
                          "session_default": True, "turn_overrides": [True, False]}))
    if (return_code != 0 or mode == "online" or os.environ.get("QUEUE_UI_ONLY") == "1"
            or cli_login_only or swarm_only
            or feedback_only or decision_opt_in_only or task_attachments_only or source_context_only
            or project_task_assign_only or project_task_assign_team_only or task_filter_only
            or task_filter_null_only
            or task_filter_date_running_only
            or task_filter_updated_empty_only
            or task_comment_child_only or a1_chat_isolation_only or a1_unassigned_ui_only
            or chat_agent_handoff_ui_only):
        return return_code
    # Keep queued/offline behavior and online completion in separate MySQL
    # schemas so neither path can change the other's runtime registry fixture.
    online_env = os.environ.copy()
    online_env["BROWSER_ACCEPTANCE_MODE"] = "online"
    online = subprocess.run(
        [sys.executable, str(Path(__file__).resolve())], cwd=ROOT,
        env=online_env, check=False,
    )
    return online.returncode


if __name__ == "__main__":
    sys.exit(main())
