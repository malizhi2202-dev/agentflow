# T02 实时分母、闭环与唯一 owner 冻结

> **恢复复核状态（MALI-63，2026-11-06）：BLOCKED。** 下方此前提交的本地证据记录来自 MALI-46 的任务工作树，本 checkout 没有 `evidence/T02/raw`，不得将其历史 PASS 当作当前复验结果。以本文末尾「MALI-63 恢复复核」为当前状态；T02 未通过，T03～T05 不得放行。

## 范围和判定口径

T02 在隔离 MySQL `agentflow_t01_local` 同批启动本地 API 与浏览器，冻结当前 I/B/C 分母和后续 task 的唯一 owner。这里 `PASS` 仅指数据库/API/浏览器同批探针可用、分母对齐和 owner/批次清单完整；不表示任何 I 接口、B 页面动作或 C 复杂项目验收通过。功能动作均留给 T03～T09 执行。登记远端：`remote_environment=NOT_VERIFIED`。

已查阅 `.specs/LESSONS.md` 中 L-002 与 L-014。L-002 经验是不要依赖已迁移数据库；本批使用仅为本任务自建、无既有项目的隔离 schema，并从实际本地服务链取证，不复用现成数据库。L-014 说明 SQLite 不能代替 MySQL；本次实际使用 MySQL 8.0.46，避免 SQLite 方言替代。

## 同批环境与探针

- 批次 `T02-local-mysql-denominator-20261106-01`；本地替代环境，MySQL 8.0.46、schema `agentflow_t01_local`、67 张表；只创建本任务合成数据。前端代理至本批 API；外部请求被拦截。无读取或写入远端服务、无生产数据。
- 本地 API `127.0.0.1:18738` 健康检查 HTTP 200，`/openapi.json` HTTP 200。实时 OpenAPI 有 222 paths、275 method+path（排除范围外的 finetune 方法/路径）。与附录 A 的 275 项逐项相等：缺失 0、新增 0。OpenAPI 原始副本仅留在受限 raw，公开/扫描件不包含 schema 或凭据字段。
- 五个本批合成身份（admin/guest/owner/participant/operator）均真实浏览器登录成功；导航可见页数分别为 27/25/25/25/25；各 profile 控件均可见；受保护匿名 API 返回 401。临时强制改密状态实际进入改密页面，4 个可见控件；已恢复身份状态。B 清单的所有深层交互和状态仍为 NOT_RUN，不能把导航可达计作功能通过。
- 结果层：I=275（流程 I=34、独立 I=241）；B=254；C=44；C 矩阵引用 34 个不同 I-ID，均属于 I 分母。与 REQUIREMENT 附录 A/B/C 的 ID 集逐一比较无漏、无重。
- 首次播种命令因系统 Python 缺 SQLAlchemy 退出 1；改用项目 Python 3.14 环境后相同隔离播种退出 0。浏览器首次冷启动等待超时、Vite 短暂重启期间一次连接拒绝；调整等待并重启本批本地 Vite 后成功复跑。失败尝试作为环境诊断，不计通过批次。无外部请求放行。

## 逐行唯一 owner、用例文件和批次

下表每个 I/B/C-ID 都逐项写入 `raw/batches.json` 的 assignment 与 ≤5 ID batch；下列 owner 固定且不重叠。表内“未测”是实际功能验收状态，不影响本阶段对冻结映射的 PASS。

I 行 handler 对账补充：校验器现在从 `backend.main.app` 的 FastAPI 注册 route table 递归读取 method+path→endpoint `__module__`，按 REQUIREMENT 附录 A 的每个 I-ID 逐一核对清单 `module`，并由该实际模块计算 T03/T04/T05 owner。当前代码基线内 route table 有 286 个 method/path 键，275/275 个批准 I 行均唯一命中，逐行清单模块差异 0、缺失/歧义 0；owner 仍为 T03=103、T04=61、T05=111。动态导入使用 `DATABASE_URL=sqlite:///:memory:` 仅构造应用路由，不连接或写入任何数据库。回归负例把 I-001 的声明模块替换为 `routes.definitely_wrong`，校验器返回非零；另一个针对性断言把 I-001 的路由 handler 改为 `routes.projects_api`，同时验证模块和 owner 均报错。实现和负例位于 `scripts/acceptance/check_evidence.py` 与 `scripts/acceptance/test_check_evidence.py`。

| 分母 | ID | 唯一 owner | 确切用例文件 | 关联/分组 | 功能验收 |
|---|---|---|---|---|---|
| I | I-001 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/knowledge-sources/{source_id}/tags/{tag_id}` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-002 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/knowledge/tags/{tag_id}` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-003 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/{agent_id}` · `routes.agents_api` | 未测，待 T03 |
| I | I-004 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/{agent_id}/channels/{channel_id}` · `routes.channel_api` | 未测，待 T03 |
| I | I-005 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/{agent_id}/knowledge-sources/{source_id}` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-006 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/{agent_id}/memory/{memory_id}` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-007 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/{agent_id}/scheduled-tasks/{task_id}` · `routes.agents_api` | 未测，待 T03 |
| I | I-008 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/agents/{agent_id}/tools/{tool_id}` · `routes.agents_api` | 未测，待 T03 |
| I | I-009 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/assembly/unbind/{binding_id}` · `routes.assembly_api` | 未测，待 T03 |
| I | I-010 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/auth/sessions/{session_id}` · `routes.auth_api` | 未测，待 T03 |
| I | I-011 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/auth/tokens/{token_id}` · `routes.auth_api` | 未测，待 T03 |
| I | I-012 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/auth/users/{user_id}` · `routes.auth_api` | 未测，待 T03 |
| I | I-013 | T05 | `backend/tests/test_acceptance_05.py` | `DELETE /api/automations/{auto_id}/triggers/{trigger_id}` · `routes.automations_api` | 未测，待 T05 |
| I | I-014 | T05 | `backend/tests/test_acceptance_05.py` | `DELETE /api/domains/{domain_id}` · `routes.domain_api` | 未测，待 T05 |
| I | I-015 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/orchestration/{instance_id}` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-016 | T04 | `backend/tests/test_acceptance_04.py` | `DELETE /api/projects/{project_id}` · `routes.projects_api` | 未测，待 T04 |
| I | I-017 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/roles/custom/{role_id}` · `routes.roles_custom_api` | 未测，待 T03 |
| I | I-018 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/roles/{role_id}` · `routes.roles_api` | 未测，待 T03 |
| I | I-019 | T05 | `backend/tests/test_acceptance_05.py` | `DELETE /api/rsi/surfaces/{surface_id}` · `routes.rsi_api` | 未测，待 T05 |
| I | I-020 | T05 | `backend/tests/test_acceptance_05.py` | `DELETE /api/squads/{ref}/members/{member_kind}/{member_id}` · `routes.teams_api` | 未测，待 T05 |
| I | I-021 | T05 | `backend/tests/test_acceptance_05.py` | `DELETE /api/teams/{ref}/members/{user_id}` · `routes.teams_api` | 未测，待 T05 |
| I | I-022 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/tools/{tool_id}` · `routes.tools_api` | 未测，待 T03 |
| I | I-023 | T03 | `backend/tests/test_acceptance_03.py` | `DELETE /api/workflows/{workflow_id}` · `routes.workflows_api` | 未测，待 T03 |
| I | I-024 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/a2a/agents/{agent_id}/card` · `routes.a2a_api` | 未测，待 T03 |
| I | I-025 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/admin/file-names` · `routes.admin_api` | 未测，待 T05 |
| I | I-026 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/admin/files` · `routes.admin_api` | 未测，待 T05 |
| I | I-027 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/admin/files/{path}` · `routes.admin_api` | 未测，待 T05 |
| I | I-028 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/admin/projects` · `routes.admin_api` | 未测，待 T05 |
| I | I-029 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/admin/security-config` · `routes.admin_api` | 未测，待 T05 |
| I | I-030 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/admin/workflow` · `routes.admin_api` | 未测，待 T05 |
| I | I-031 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents` · `routes.agents_api` | 未测，待 T03 |
| I | I-032 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/knowledge/tags` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-033 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}` · `routes.agents_api` | 未测，待 T03 |
| I | I-034 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}/channels` · `routes.channel_api` | 未测，待 T03 |
| I | I-035 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}/knowledge-sources` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-036 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}/knowledge-sources/{source_id}/status` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-037 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}/memory` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-038 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}/memory/channels` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-039 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}/scheduled-tasks` · `routes.agents_api` | 未测，待 T03 |
| I | I-040 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/agents/{agent_id}/tools` · `routes.agents_api` | 未测，待 T03 |
| I | I-041 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/alerts` · `routes.alerts_api` | 未测，待 T04 |
| I | I-042 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/alerts/count` · `routes.alerts_api` | 未测，待 T04 |
| I | I-043 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/approvals` · `routes.human_approval_api` | 未测，待 T05 |
| I | I-044 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/assembly/list` · `routes.assembly_api` | 未测，待 T03 |
| I | I-045 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/audit` · `routes.audit_api` | 未测，待 T04 |
| I | I-046 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/audit/actions` · `routes.audit_api` | 未测，待 T04 |
| I | I-047 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/audit/stats` · `routes.audit_api` | 未测，待 T04 |
| I | I-048 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/deploy-info` · `routes.auth_api` | 未测，待 T03 |
| I | I-049 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/list` · `routes.auth_api` | 未测，待 T03 |
| I | I-050 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/me` · `routes.auth_api` | 未测，待 T03 |
| I | I-051 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/permissions` · `routes.auth_api` | 未测，待 T03 |
| I | I-052 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/sessions` · `routes.auth_api` | 未测，待 T03 |
| I | I-053 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/tokens` · `routes.auth_api` | 未测，待 T03 |
| I | I-054 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/users` · `routes.auth_api` | 未测，待 T03 |
| I | I-055 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/users/{user_id}/permissions` · `routes.auth_api` | 未测，待 T03 |
| I | I-056 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/auth/users/{user_id}/projects` · `routes.auth_api` | 未测，待 T03 |
| I | I-057 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/automations` · `routes.automations_api` | 未测，待 T05 |
| I | I-058 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/automations/{auto_id}` · `routes.automations_api` | 未测，待 T05 |
| I | I-059 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/automations/{auto_id}/deliveries` · `routes.automations_api` | 未测，待 T05 |
| I | I-060 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/automations/{auto_id}/rule-versions` · `routes.automations_api` | 未测，待 T05 |
| I | I-061 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/automations/{auto_id}/runs` · `routes.automations_api` | 未测，待 T05 |
| I | I-062 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/automations/{auto_id}/triggers/preview` · `routes.automations_api` | 未测，待 T05 |
| I | I-063 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/changes` · `routes.changes` | 未测，待 T05 |
| I | I-064 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/changes/{change_id}` · `routes.change_detail` | 未测，待 T05 |
| I | I-065 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/changes/{change_id}/{artifact}` · `routes.artifact` | 未测，待 T05 |
| I | I-066 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/channels/{channel_type}/oauth/poll` · `routes.channel_api` | 未测，待 T03 |
| I | I-067 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/chat/conversations` · `routes.chat_api` | 未测，待 T03 |
| I | I-068 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/chat/{conversation_id}/messages` · `routes.chat_api` | 未测，待 T03 |
| I | I-069 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/control-plane/cluster` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-070 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/control-plane/probes` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-071 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/control-plane/queue` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-072 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/control-plane/reconcile` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-073 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/decision-models` · `routes.decision_api` | 未测，待 T05 |
| I | I-074 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/decision-models/advisor` · `routes.decision_api` | 未测，待 T05 |
| I | I-075 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/domains` · `routes.domain_api` | 未测，待 T05 |
| I | I-076 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/domains/{domain_id}/attribution-policy` · `routes.domain_api` | 未测，待 T05 |
| I | I-077 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/domains/{domain_id}/capabilities` · `routes.domain_api` | 未测，待 T05 |
| I | I-078 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/domains/{domain_id}/queue-count` · `routes.domain_api` | 未测，待 T05 |
| I | I-079 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/domains/{domain_id}/queue-monitor` · `routes.domain_api` | 未测，待 T05 |
| I | I-080 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/gateway/domains-capabilities` · `routes.gateway_api` | 未测，待 T05 |
| I | I-081 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/git/safety` · `routes.git_safety` | 未测，待 T05 |
| I | I-082 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/health` · `routes.health` | 未测，待 T05 |
| I | I-083 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/inbox` · `routes.inbox_api` | 未测，待 T04 |
| I | I-084 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/inbox/count` · `routes.inbox_api` | 未测，待 T04 |
| I | I-085 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/agent/{agent_id}` · `routes.metrics_api` | 未测，待 T04 |
| I | I-086 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/entity-breakdown` · `routes.metrics_api` | 未测，待 T04 |
| I | I-087 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/entity/{entity_type}/{entity_id}/breakdown` · `routes.metrics_api` | 未测，待 T04 |
| I | I-088 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/global` · `routes.metrics_api` | 未测，待 T04 |
| I | I-089 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/host` · `routes.metrics_api` | 未测，待 T04 |
| I | I-090 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/live` · `routes.metrics_api` | 未测，待 T04 |
| I | I-091 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/orchestration/queue/depth` · `routes.metrics_api` | 未测，待 T04 |
| I | I-092 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/orchestration/{instance_id}` · `routes.metrics_api` | 未测，待 T04 |
| I | I-093 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/orchestration/{instance_id}/trace` · `routes.metrics_api` | 未测，待 T04 |
| I | I-094 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/orchestration/{instance_id}/trace/{span_id}` · `routes.metrics_api` | 未测，待 T04 |
| I | I-095 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/project/{project_id}/breakdown` · `routes.metrics_api` | 未测，待 T04 |
| I | I-096 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/rankings` · `routes.metrics_api` | 未测，待 T04 |
| I | I-097 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/sessions` · `routes.metrics_api` | 未测，待 T04 |
| I | I-098 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/metrics/{entity_type}/{entity_id}` · `routes.metrics_api` | 未测，待 T04 |
| I | I-099 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/orchestration` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-100 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/orchestration/migrate-check` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-101 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/orchestration/queue/list` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-102 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/orchestration/templates` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-103 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/orchestration/{instance_id}` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-104 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/orchestration/{instance_id}/md` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-105 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/orchestration/{instance_id}/yaml` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-106 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/ping` · `main` | 未测，待 T05 |
| I | I-107 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/projects` · `routes.projects_api` | 未测，待 T04 |
| I | I-108 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/projects/{project_id}` · `routes.projects_api` | 未测，待 T04 |
| I | I-109 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/roles` · `routes.roles_api` | 未测，待 T03 |
| I | I-110 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/roles/custom` · `routes.roles_custom_api` | 未测，待 T03 |
| I | I-111 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/roles/templates` · `routes.roles_custom_api` | 未测，待 T03 |
| I | I-112 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/breakers` · `routes.rsi_api` | 未测，待 T05 |
| I | I-113 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/golden-sets` · `routes.rsi_api` | 未测，待 T05 |
| I | I-114 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/memories` · `routes.rsi_api` | 未测，待 T05 |
| I | I-115 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/memories/decay` · `routes.rsi_api` | 未测，待 T05 |
| I | I-116 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/proposals` · `routes.rsi_api` | 未测，待 T05 |
| I | I-117 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/reviews` · `routes.rsi_api` | 未测，待 T05 |
| I | I-118 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/surfaces` · `routes.rsi_api` | 未测，待 T05 |
| I | I-119 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/rsi/switches` · `routes.rsi_api` | 未测，待 T05 |
| I | I-120 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/runtime/execution-contract` · `routes.execution_api` | 未测，待 T04 |
| I | I-121 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/runtime/sessions` · `routes.runtime_api` | 未测，待 T04 |
| I | I-122 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/runtime/sessions/{session_id}` · `routes.runtime_api` | 未测，待 T04 |
| I | I-123 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/runtime/stats` · `routes.runtime_api` | 未测，待 T04 |
| I | I-124 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/runtime/stream` · `routes.runtime_api` | 未测，待 T04 |
| I | I-125 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/runtime/summary` · `routes.runtime_api` | 未测，待 T04 |
| I | I-126 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/runtimes` · `routes.runtimes_api` | 未测，待 T04 |
| I | I-127 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/search` · `routes.search` | 未测，待 T05 |
| I | I-128 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/squads` · `routes.teams_api` | 未测，待 T05 |
| I | I-129 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/squads/{ref}` · `routes.teams_api` | 未测，待 T05 |
| I | I-130 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/tasks` · `routes.tasks_api` | 未测，待 T04 |
| I | I-131 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/tasks/{task_id}` · `routes.tasks_api` | 未测，待 T04 |
| I | I-132 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/tasks/{task_id}/runs` · `routes.tasks_api` | 未测，待 T04 |
| I | I-133 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/teams` · `routes.teams_api` | 未测，待 T05 |
| I | I-134 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/teams/{ref}` · `routes.teams_api` | 未测，待 T05 |
| I | I-135 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/teams/{ref}/assets` · `routes.teams_api` | 未测，待 T05 |
| I | I-136 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/token-usage` · `routes.token_usage` | 未测，待 T04 |
| I | I-137 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/tools` · `routes.tools_api` | 未测，待 T03 |
| I | I-138 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/tools/{tool_id}` · `routes.tools_api` | 未测，待 T03 |
| I | I-139 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/tools/{tool_id}/demo` · `routes.tools_api` | 未测，待 T03 |
| I | I-140 | T04 | `backend/tests/test_acceptance_04.py` | `GET /api/watch` · `routes.watch_api` | 未测，待 T04 |
| I | I-141 | T05 | `backend/tests/test_acceptance_05.py` | `GET /api/webhooks/automations/{token}` · `routes.automations_api` | 未测，待 T05 |
| I | I-142 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/workflows` · `routes.workflows_api` | 未测，待 T03 |
| I | I-143 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/workflows/{workflow_id}` · `routes.workflows_api` | 未测，待 T03 |
| I | I-144 | T03 | `backend/tests/test_acceptance_03.py` | `GET /api/workflows/{workflow_id}/agents` · `routes.workflows_api` | 未测，待 T03 |
| I | I-145 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/admin/projects/switch` · `routes.admin_api` | 未测，待 T05 |
| I | I-146 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents` · `routes.agents_api` | 未测，待 T03 |
| I | I-147 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/knowledge-sources/{source_id}/tags` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-148 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/knowledge/tags` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-149 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/agents/{agent_id}/approval-request` · `routes.human_approval_api` | 未测，待 T05 |
| I | I-150 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/channels` · `routes.channel_api` | 未测，待 T03 |
| I | I-151 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/channels/{channel_id}/test` · `routes.channel_api` | 未测，待 T03 |
| I | I-152 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/chat` · `routes.chat_api` | 未测，待 T03 |
| I | I-153 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/knowledge-sources` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-154 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/knowledge-sources/upload` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-155 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/knowledge-sources/{source_id}/test` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-156 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/load-memory` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-157 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/memory` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-158 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/memory/search` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-159 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/run` · `routes.agents_api` | 未测，待 T03 |
| I | I-160 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/scheduled-tasks` · `routes.agents_api` | 未测，待 T03 |
| I | I-161 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/stop` · `routes.agents_api` | 未测，待 T03 |
| I | I-162 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/agents/{agent_id}/tools` · `routes.agents_api` | 未测，待 T03 |
| I | I-163 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/alerts/acknowledge-all` · `routes.alerts_api` | 未测，待 T04 |
| I | I-164 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/alerts/{alert_id}/acknowledge` · `routes.alerts_api` | 未测，待 T04 |
| I | I-165 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/approvals/{approval_id}/respond` · `routes.human_approval_api` | 未测，待 T05 |
| I | I-166 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/assembly/bind` · `routes.assembly_api` | 未测，待 T03 |
| I | I-167 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/auth/login` · `routes.auth_api` | 未测，待 T03 |
| I | I-168 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/auth/logout` · `routes.auth_api` | 未测，待 T03 |
| I | I-169 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/auth/password` · `routes.auth_api` | 未测，待 T03 |
| I | I-170 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/auth/tokens` · `routes.auth_api` | 未测，待 T03 |
| I | I-171 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/auth/users` · `routes.auth_api` | 未测，待 T03 |
| I | I-172 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations` · `routes.automations_api` | 未测，待 T05 |
| I | I-173 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/archive` · `routes.automations_api` | 未测，待 T05 |
| I | I-174 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/breaker` · `routes.automations_api` | 未测，待 T05 |
| I | I-175 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/pause` · `routes.automations_api` | 未测，待 T05 |
| I | I-176 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/resume` · `routes.automations_api` | 未测，待 T05 |
| I | I-177 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/triggers` · `routes.automations_api` | 未测，待 T05 |
| I | I-178 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/triggers/{trigger_id}/invoke` · `routes.automations_api` | 未测，待 T05 |
| I | I-179 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/triggers/{trigger_id}/rotate` · `routes.automations_api` | 未测，待 T05 |
| I | I-180 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/automations/{auto_id}/triggers/{trigger_id}/toggle` · `routes.automations_api` | 未测，待 T05 |
| I | I-181 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/channels/{channel_type}/callback/{webhook_uuid}` · `routes.channel_api` | 未测，待 T03 |
| I | I-182 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/channels/{channel_type}/oauth/start` · `routes.channel_api` | 未测，待 T03 |
| I | I-183 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/chat/conversations` · `routes.chat_api` | 未测，待 T03 |
| I | I-184 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/control-plane/agent/{agent_id}/pause` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-185 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/control-plane/agent/{agent_id}/reschedule` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-186 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/control-plane/agent/{agent_id}/restart` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-187 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/daemon/report` · `routes.daemon_api` | 未测，待 T05 |
| I | I-188 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/decision-models` · `routes.decision_api` | 未测，待 T05 |
| I | I-189 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/decision-models/{model_id}/bindings` · `routes.decision_api` | 未测，待 T05 |
| I | I-190 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/decision-models/{model_id}/reprobe` · `routes.decision_api` | 未测，待 T05 |
| I | I-191 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/decision-models/{model_id}/toggle` · `routes.decision_api` | 未测，待 T05 |
| I | I-192 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/domains` · `routes.domain_api` | 未测，待 T05 |
| I | I-193 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/domains/{domain_id}/route` · `routes.domain_api` | 未测，待 T05 |
| I | I-194 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/domains/{domain_id}/scale` · `routes.domain_api` | 未测，待 T05 |
| I | I-195 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/gateway/route` · `routes.gateway_api` | 未测，待 T05 |
| I | I-196 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/inbox/archive-read` · `routes.inbox_api` | 未测，待 T04 |
| I | I-197 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/inbox/read-all` · `routes.inbox_api` | 未测，待 T04 |
| I | I-198 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/inbox/{inbox_id}/archive` · `routes.inbox_api` | 未测，待 T04 |
| I | I-199 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/inbox/{inbox_id}/read` · `routes.inbox_api` | 未测，待 T04 |
| I | I-200 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/metrics/record` · `routes.metrics_api` | 未测，待 T04 |
| I | I-201 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/orchestration/apply` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-202 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/orchestration/templates` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-203 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/orchestration/templates/{template_id}/deploy` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-204 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/orchestration/validate` · `routes.orchestration_api` | 未测，待 T03 |
| I | I-205 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/projects` · `routes.projects_api` | 未测，待 T04 |
| I | I-206 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/projects/upload-legacy` · `routes.projects_api` | 未测，待 T04 |
| I | I-207 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/projects/{project_id}/execute` · `routes.projects_api` | 未测，待 T04 |
| I | I-208 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/projects/{project_id}/parse` · `routes.projects_api` | 未测，待 T04 |
| I | I-209 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/projects/{project_id}/stop` · `routes.projects_api` | 未测，待 T04 |
| I | I-210 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/roles` · `routes.roles_api` | 未测，待 T03 |
| I | I-211 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/roles/custom` · `routes.roles_custom_api` | 未测，待 T03 |
| I | I-212 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/breakers/{name}/reset` · `routes.rsi_api` | 未测，待 T05 |
| I | I-213 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/breakers/{name}/trip` · `routes.rsi_api` | 未测，待 T05 |
| I | I-214 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/golden-sets` · `routes.rsi_api` | 未测，待 T05 |
| I | I-215 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/golden-sets/{golden_set_id}/freeze` · `routes.rsi_api` | 未测，待 T05 |
| I | I-216 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/l0/extract` · `routes.rsi_api` | 未测，待 T05 |
| I | I-217 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/memories` · `routes.rsi_api` | 未测，待 T05 |
| I | I-218 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/memories/quarantine` · `routes.rsi_api` | 未测，待 T05 |
| I | I-219 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/proposals` · `routes.rsi_api` | 未测，待 T05 |
| I | I-220 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/proposals/{proposal_id}/probe` · `routes.rsi_api` | 未测，待 T05 |
| I | I-221 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/proposals/{proposal_id}/publish` · `routes.rsi_api` | 未测，待 T05 |
| I | I-222 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/proposals/{proposal_id}/shadow` · `routes.rsi_api` | 未测，待 T05 |
| I | I-223 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/proposals/{proposal_id}/shadow/run` · `routes.rsi_api` | 未测，待 T05 |
| I | I-224 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/proposals/{proposal_id}/signoff` · `routes.rsi_api` | 未测，待 T05 |
| I | I-225 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/surfaces` · `routes.rsi_api` | 未测，待 T05 |
| I | I-226 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/rsi/switches/{category}` · `routes.rsi_api` | 未测，待 T05 |
| I | I-227 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/runtime/execution-contract/validate` · `routes.execution_api` | 未测，待 T04 |
| I | I-228 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/runtime/sessions/{session_id}/retry` · `routes.runtime_api` | 未测，待 T04 |
| I | I-229 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/squads` · `routes.teams_api` | 未测，待 T05 |
| I | I-230 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/squads/{ref}/archive` · `routes.teams_api` | 未测，待 T05 |
| I | I-231 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/squads/{ref}/assign` · `routes.teams_api` | 未测，待 T05 |
| I | I-232 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/squads/{ref}/members` · `routes.teams_api` | 未测，待 T05 |
| I | I-233 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks` · `routes.tasks_api` | 未测，待 T04 |
| I | I-234 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks/{task_id}/assign` · `routes.tasks_api` | 未测，待 T04 |
| I | I-235 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks/{task_id}/comment` · `routes.tasks_api` | 未测，待 T04 |
| I | I-236 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks/{task_id}/runs` · `routes.tasks_api` | 未测，待 T04 |
| I | I-237 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks/{task_id}/status` · `routes.tasks_api` | 未测，待 T04 |
| I | I-238 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks/{task_id}/subscribe` · `routes.tasks_api` | 未测，待 T04 |
| I | I-239 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks/{task_id}/triage` · `routes.tasks_api` | 未测，待 T04 |
| I | I-240 | T04 | `backend/tests/test_acceptance_04.py` | `POST /api/tasks/{task_id}/unsubscribe` · `routes.tasks_api` | 未测，待 T04 |
| I | I-241 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/teams` · `routes.teams_api` | 未测，待 T05 |
| I | I-242 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/teams/{ref}/assets/{kind}/{asset_id}/claim` · `routes.teams_api` | 未测，待 T05 |
| I | I-243 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/teams/{ref}/assets/{kind}/{asset_id}/release` · `routes.teams_api` | 未测，待 T05 |
| I | I-244 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/teams/{ref}/members` · `routes.teams_api` | 未测，待 T05 |
| I | I-245 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/teams/{ref}/status` · `routes.teams_api` | 未测，待 T05 |
| I | I-246 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/teams/{ref}/transfer-owner` · `routes.teams_api` | 未测，待 T05 |
| I | I-247 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/tools` · `routes.tools_api` | 未测，待 T03 |
| I | I-248 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/tools/{tool_id}/disable` · `routes.tools_api` | 未测，待 T03 |
| I | I-249 | T05 | `backend/tests/test_acceptance_05.py` | `POST /api/webhooks/automations/{token}` · `routes.automations_api` | 未测，待 T05 |
| I | I-250 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/workflows` · `routes.workflows_api` | 未测，待 T03 |
| I | I-251 | T03 | `backend/tests/test_acceptance_03.py` | `POST /api/workflows/{workflow_id}/publish` · `routes.workflows_api` | 未测，待 T03 |
| I | I-252 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/admin/file-names` · `routes.admin_api` | 未测，待 T05 |
| I | I-253 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/admin/files/{path}` · `routes.admin_api` | 未测，待 T05 |
| I | I-254 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/admin/security-config` · `routes.admin_api` | 未测，待 T05 |
| I | I-255 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/admin/workflow` · `routes.admin_api` | 未测，待 T05 |
| I | I-256 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/agents/knowledge/tags/{tag_id}` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-257 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/agents/{agent_id}` · `routes.agents_api` | 未测，待 T03 |
| I | I-258 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/agents/{agent_id}/channels/{channel_id}` · `routes.channel_api` | 未测，待 T03 |
| I | I-259 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/agents/{agent_id}/knowledge-sources/{source_id}` · `routes.agent_knowledge_api` | 未测，待 T03 |
| I | I-260 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/agents/{agent_id}/scheduled-tasks/{task_id}` · `routes.agents_api` | 未测，待 T03 |
| I | I-261 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/auth/users/{user_id}` · `routes.auth_api` | 未测，待 T03 |
| I | I-262 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/automations/{auto_id}` · `routes.automations_api` | 未测，待 T05 |
| I | I-263 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/changes/{change_id}/{artifact}` · `routes.artifact` | 未测，待 T05 |
| I | I-264 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/control-plane/schedule` · `routes.control_plane_api` | 未测，待 T05 |
| I | I-265 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/domains/{domain_id}` · `routes.domain_api` | 未测，待 T05 |
| I | I-266 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/domains/{domain_id}/attribution-policy` · `routes.domain_api` | 未测，待 T05 |
| I | I-267 | T04 | `backend/tests/test_acceptance_04.py` | `PUT /api/projects/{project_id}` · `routes.projects_api` | 未测，待 T04 |
| I | I-268 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/roles/custom/{role_id}` · `routes.roles_custom_api` | 未测，待 T03 |
| I | I-269 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/roles/{role_id}` · `routes.roles_api` | 未测，待 T03 |
| I | I-270 | T05 | `backend/tests/test_acceptance_05.py` | `PUT /api/rsi/surfaces/{surface_id}` · `routes.rsi_api` | 未测，待 T05 |
| I | I-271 | T04 | `backend/tests/test_acceptance_04.py` | `PUT /api/runtimes/{runtime_id}/visibility` · `routes.runtimes_api` | 未测，待 T04 |
| I | I-272 | T04 | `backend/tests/test_acceptance_04.py` | `PUT /api/tasks/{task_id}` · `routes.tasks_api` | 未测，待 T04 |
| I | I-273 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/tools/{tool_id}` · `routes.tools_api` | 未测，待 T03 |
| I | I-274 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/tools/{tool_id}/content` · `routes.tools_api` | 未测，待 T03 |
| I | I-275 | T03 | `backend/tests/test_acceptance_03.py` | `PUT /api/workflows/{workflow_id}` · `routes.workflows_api` | 未测，待 T03 |
| B | B-001 | T06 | `scripts/e2e/cases/06-run.mjs` | P-01 · 选择登录账号 · 前置 I: I-049 | 未测，待 T06 |
| B | B-002 | T06 | `scripts/e2e/cases/06-run.mjs` | P-01 · 点击登录 · 前置 I: I-167 | 未测，待 T06 |
| B | B-003 | T06 | `scripts/e2e/cases/06-run.mjs` | P-01 · 返回账号选择 · 前置 I: 无 | 未测，待 T06 |
| B | B-004 | T06 | `scripts/e2e/cases/06-run.mjs` | P-02 · 提交新密码 · 前置 I: I-169 | 未测，待 T06 |
| B | B-005 | T06 | `scripts/e2e/cases/06-run.mjs` | P-03 · 查看个人资料 · 前置 I: I-050 | 未测，待 T06 |
| B | B-006 | T06 | `scripts/e2e/cases/06-run.mjs` | P-03 · 点击返回 · 前置 I: 无 | 未测，待 T06 |
| B | B-007 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 打开个人入口 · 前置 I: 无 | 未测，待 T06 |
| B | B-008 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「项目」 · 前置 I: I-107,I-031,I-142,I-099 | 未测，待 T06 |
| B | B-009 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击受限入口 · 前置 I: I-051 | 未测，待 T06 |
| B | B-010 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击退出登录 · 前置 I: I-168 | 未测，待 T06 |
| B | B-011 | T06 | `scripts/e2e/cases/06-run.mjs` | P-05 · 点击创建工具 · 前置 I: 无 | 未测，待 T06 |
| B | B-012 | T06 | `scripts/e2e/cases/06-run.mjs` | P-05 · 点击工具卡片 · 前置 I: I-138 | 未测，待 T06 |
| B | B-013 | T06 | `scripts/e2e/cases/06-run.mjs` | P-05 · 选择类型筛选 · 前置 I: 无 | 未测，待 T06 |
| B | B-014 | T06 | `scripts/e2e/cases/06-run.mjs` | P-05 · 点击监控 · 前置 I: I-098 | 未测，待 T06 |
| B | B-015 | T06 | `scripts/e2e/cases/06-run.mjs` | P-05 · 点击 Demo · 前置 I: I-139 | 未测，待 T06 |
| B | B-016 | T06 | `scripts/e2e/cases/06-run.mjs` | P-05 · 点击删除并确认 · 前置 I: I-022 | 未测，待 T06 |
| B | B-017 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 编辑基本字段 · 前置 I: 无 | 未测，待 T06 |
| B | B-018 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 点击保存工具 · 前置 I: I-247 | 未测，待 T06 |
| B | B-019 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 添加权限 · 前置 I: 无 | 未测，待 T06 |
| B | B-020 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 添加文件 · 前置 I: 无 | 未测，待 T06 |
| B | B-021 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 移除文件 · 前置 I: 无 | 未测，待 T06 |
| B | B-022 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 切换预览 · 前置 I: 无 | 未测，待 T06 |
| B | B-023 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 点击删除并确认 · 前置 I: I-022 | 未测，待 T06 |
| B | B-024 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 点击返回 · 前置 I: 无 | 未测，待 T06 |
| B | B-025 | T06 | `scripts/e2e/cases/06-run.mjs` | P-07 · 点击创建工作流 · 前置 I: I-137 | 未测，待 T06 |
| B | B-026 | T06 | `scripts/e2e/cases/06-run.mjs` | P-07 · 点击工作流卡片 · 前置 I: I-143 | 未测，待 T06 |
| B | B-027 | T06 | `scripts/e2e/cases/06-run.mjs` | P-07 · 点击发布 · 前置 I: I-251 | 未测，待 T06 |
| B | B-028 | T06 | `scripts/e2e/cases/06-run.mjs` | P-07 · 点击删除并确认 · 前置 I: I-023 | 未测，待 T06 |
| B | B-029 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 切换至可视化创建模式 · 前置 I: 无 | 未测，待 T06 |
| B | B-030 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 下载 Demo · 前置 I: 无 | 未测，待 T06 |
| B | B-031 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 点击解析 Markdown · 前置 I: 无 | 未测，待 T06 |
| B | B-032 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 点击添加工具节点 · 前置 I: 无 | 未测，待 T06 |
| B | B-033 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 删除节点 · 前置 I: 无 | 未测，待 T06 |
| B | B-034 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 点击添加连线 · 前置 I: 无 | 未测，待 T06 |
| B | B-035 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 删除连线 · 前置 I: 无 | 未测，待 T06 |
| B | B-036 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 展开安全配置 · 前置 I: 无 | 未测，待 T06 |
| B | B-037 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 点击保存工作流 · 前置 I: I-250 | 未测，待 T06 |
| B | B-038 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 点击取消 · 前置 I: 无 | 未测，待 T06 |
| B | B-039 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 切换详情标签 · 前置 I: 无 | 未测，待 T06 |
| B | B-040 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 打开节点详情 · 前置 I: 无 | 未测，待 T06 |
| B | B-041 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 保存节点 · 前置 I: I-275 | 未测，待 T06 |
| B | B-042 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 上移节点 · 前置 I: I-275 | 未测，待 T06 |
| B | B-043 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 下移节点 · 前置 I: I-275 | 未测，待 T06 |
| B | B-044 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 新增节点 · 前置 I: I-275 | 未测，待 T06 |
| B | B-045 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 删除节点 · 前置 I: I-275 | 未测，待 T06 |
| B | B-046 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 新增连线 · 前置 I: I-275 | 未测，待 T06 |
| B | B-047 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 删除连线 · 前置 I: I-275 | 未测，待 T06 |
| B | B-048 | T06 | `scripts/e2e/cases/06-run.mjs` | P-09 · 点击返回 · 前置 I: 无 | 未测，待 T06 |
| B | B-049 | T06 | `scripts/e2e/cases/06-run.mjs` | P-10 · 点击创建角色 · 前置 I: 无 | 未测，待 T06 |
| B | B-050 | T06 | `scripts/e2e/cases/06-run.mjs` | P-10 · 点击查看模板 · 前置 I: I-111 | 未测，待 T06 |
| B | B-051 | T06 | `scripts/e2e/cases/06-run.mjs` | P-10 · 点击基于模板创建 · 前置 I: 无 | 未测，待 T06 |
| B | B-052 | T06 | `scripts/e2e/cases/06-run.mjs` | P-10 · 点击查看 · 前置 I: I-110 | 未测，待 T06 |
| B | B-053 | T06 | `scripts/e2e/cases/06-run.mjs` | P-10 · 点击删除并确认 · 前置 I: I-017 | 未测，待 T06 |
| B | B-054 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 添加职责 · 前置 I: 无 | 未测，待 T06 |
| B | B-055 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 添加触发条件 · 前置 I: 无 | 未测，待 T06 |
| B | B-056 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 添加可做边界 · 前置 I: 无 | 未测，待 T06 |
| B | B-057 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 添加不可做边界 · 前置 I: 无 | 未测，待 T06 |
| B | B-058 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 添加评价步骤 · 前置 I: 无 | 未测，待 T06 |
| B | B-059 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 添加输入项 · 前置 I: 无 | 未测，待 T06 |
| B | B-060 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 添加输出项 · 前置 I: 无 | 未测，待 T06 |
| B | B-061 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 删除该列表项 · 前置 I: 无 | 未测，待 T06 |
| B | B-062 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 点击保存角色 · 前置 I: I-210,I-211,I-268 | 未测，待 T06 |
| B | B-063 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 点击删除角色 · 前置 I: I-017 | 未测，待 T06 |
| B | B-064 | T06 | `scripts/e2e/cases/06-run.mjs` | P-11 · 点击返回 · 前置 I: 无 | 未测，待 T06 |
| B | B-065 | T06 | `scripts/e2e/cases/06-run.mjs` | P-12 · 点击创建 Agent · 前置 I: I-142,I-126 | 未测，待 T06 |
| B | B-066 | T06 | `scripts/e2e/cases/06-run.mjs` | P-12 · 点击 Agent 卡片 · 前置 I: I-033 | 未测，待 T06 |
| B | B-067 | T06 | `scripts/e2e/cases/06-run.mjs` | P-12 · 点击加载记忆 · 前置 I: I-037 | 未测，待 T06 |
| B | B-068 | T06 | `scripts/e2e/cases/06-run.mjs` | P-12 · 点击运行 · 前置 I: I-159 | 未测，待 T06 |
| B | B-069 | T06 | `scripts/e2e/cases/06-run.mjs` | P-12 · 点击停止 · 前置 I: I-161 | 未测，待 T06 |
| B | B-070 | T06 | `scripts/e2e/cases/06-run.mjs` | P-12 · 点击删除并确认 · 前置 I: I-003 | 未测，待 T06 |
| B | B-071 | T06 | `scripts/e2e/cases/06-run.mjs` | P-13 · 切换 Agent 标签 · 前置 I: 无 | 未测，待 T06 |
| B | B-072 | T06 | `scripts/e2e/cases/06-run.mjs` | P-13 · 点击返回 · 前置 I: 无 | 未测，待 T06 |
| B | B-073 | T06 | `scripts/e2e/cases/06-run.mjs` | P-13 · 保存 Agent 配置 · 前置 I: I-146 | 未测，待 T06 |
| B | B-074 | T07 | `scripts/e2e/cases/07-run.mjs` | P-14 · 刷新配置 · 前置 I: I-030 | 未测，待 T07 |
| B | B-075 | T07 | `scripts/e2e/cases/07-run.mjs` | P-14 · 保存配置 · 前置 I: I-255 | 未测，待 T07 |
| B | B-076 | T07 | `scripts/e2e/cases/07-run.mjs` | P-15 · 刷新模型目录 · 前置 I: I-073 | 未测，待 T07 |
| B | B-077 | T07 | `scripts/e2e/cases/07-run.mjs` | P-15 · 登记模型 · 前置 I: I-188 | 未测，待 T07 |
| B | B-078 | T07 | `scripts/e2e/cases/07-run.mjs` | P-15 · 点击重探 · 前置 I: I-190 | 未测，待 T07 |
| B | B-079 | T07 | `scripts/e2e/cases/07-run.mjs` | P-16 · 点击实例监控 · 前置 I: I-092 | 未测，待 T07 |
| B | B-080 | T07 | `scripts/e2e/cases/07-run.mjs` | P-16 · 点击删除并确认 · 前置 I: I-015 | 未测，待 T07 |
| B | B-081 | T07 | `scripts/e2e/cases/07-run.mjs` | P-17 · 切换编辑模式 · 前置 I: 无 | 未测，待 T07 |
| B | B-082 | T07 | `scripts/e2e/cases/07-run.mjs` | P-17 · 展开 YAML · 前置 I: I-105 | 未测，待 T07 |
| B | B-083 | T07 | `scripts/e2e/cases/07-run.mjs` | P-17 · 同步 YAML · 前置 I: 无 | 未测，待 T07 |
| B | B-084 | T07 | `scripts/e2e/cases/07-run.mjs` | P-17 · 验证编排 · 前置 I: I-204 | 未测，待 T07 |
| B | B-085 | T07 | `scripts/e2e/cases/07-run.mjs` | P-17 · 应用编排 · 前置 I: I-201 | 未测，待 T07 |
| B | B-086 | T07 | `scripts/e2e/cases/07-run.mjs` | P-18 · 保存文档 · 前置 I: I-263 | 未测，待 T07 |
| B | B-087 | T07 | `scripts/e2e/cases/07-run.mjs` | P-19 · 切换管控标签 · 前置 I: 无 | 未测，待 T07 |
| B | B-088 | T07 | `scripts/e2e/cases/07-run.mjs` | P-19 · 刷新数据 · 前置 I: I-069,I-070,I-071 | 未测，待 T07 |
| B | B-089 | T07 | `scripts/e2e/cases/07-run.mjs` | P-19 · 点击重调度 · 前置 I: I-185 | 未测，待 T07 |
| B | B-090 | T07 | `scripts/e2e/cases/07-run.mjs` | P-19 · 点击重启 · 前置 I: I-186 | 未测，待 T07 |
| B | B-091 | T07 | `scripts/e2e/cases/07-run.mjs` | P-19 · 点击暂停 · 前置 I: I-184 | 未测，待 T07 |
| B | B-092 | T07 | `scripts/e2e/cases/07-run.mjs` | P-19 · 创建管控资源 · 前置 I: I-192 | 未测，待 T07 |
| B | B-093 | T07 | `scripts/e2e/cases/07-run.mjs` | P-19 · 删除管控资源并确认 · 前置 I: I-014 | 未测，待 T07 |
| B | B-094 | T07 | `scripts/e2e/cases/07-run.mjs` | P-20 · 刷新会话 · 前置 I: I-121 | 未测，待 T07 |
| B | B-095 | T07 | `scripts/e2e/cases/07-run.mjs` | P-20 · 重新读取注册表 · 前置 I: I-126 | 未测，待 T07 |
| B | B-096 | T07 | `scripts/e2e/cases/07-run.mjs` | P-20 · 点击重试会话 · 前置 I: I-228 | 未测，待 T07 |
| B | B-097 | T07 | `scripts/e2e/cases/07-run.mjs` | P-20 · 切换可见性 · 前置 I: I-271 | 未测，待 T07 |
| B | B-098 | T07 | `scripts/e2e/cases/07-run.mjs` | P-21 · 刷新任务 · 前置 I: I-130 | 未测，待 T07 |
| B | B-099 | T07 | `scripts/e2e/cases/07-run.mjs` | P-21 · 打开任务回放 · 前置 I: I-132 | 未测，待 T07 |
| B | B-100 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 切换自动化标签 · 前置 I: 无 | 未测，待 T07 |
| B | B-101 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 刷新列表 · 前置 I: I-057 | 未测，待 T07 |
| B | B-102 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 打开创建表单 · 前置 I: 无 | 未测，待 T07 |
| B | B-103 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 保存新自动化 · 前置 I: I-172 | 未测，待 T07 |
| B | B-104 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 选择自动化 · 前置 I: I-058,I-059,I-060,I-061 | 未测，待 T07 |
| B | B-105 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 点击暂停 · 前置 I: I-175 | 未测，待 T07 |
| B | B-106 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 点击恢复 · 前置 I: I-176 | 未测，待 T07 |
| B | B-107 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 保存 Runbook · 前置 I: I-262 | 未测，待 T07 |
| B | B-108 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 保存负责人 · 前置 I: I-262 | 未测，待 T07 |
| B | B-109 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 预览 Next runs · 前置 I: I-062 | 未测，待 T07 |
| B | B-110 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 添加 schedule · 前置 I: I-177 | 未测，待 T07 |
| B | B-111 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 切换 schedule 启用 · 前置 I: I-180 | 未测，待 T07 |
| B | B-112 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 删除 schedule · 前置 I: I-013 | 未测，待 T07 |
| B | B-113 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 添加 webhook · 前置 I: I-177 | 未测，待 T07 |
| B | B-114 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 切换 webhook 启用 · 前置 I: I-180 | 未测，待 T07 |
| B | B-115 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 轮换 webhook · 前置 I: I-179 | 未测，待 T07 |
| B | B-116 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 删除 webhook · 前置 I: I-013 | 未测，待 T07 |
| B | B-117 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 保存执行模式 · 前置 I: I-262 | 未测，待 T07 |
| B | B-118 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 点击回放 · 前置 I: I-061 | 未测，待 T07 |
| B | B-119 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 打开熔断 · 前置 I: I-174 | 未测，待 T07 |
| B | B-120 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 复位熔断 · 前置 I: I-174 | 未测，待 T07 |
| B | B-121 | T07 | `scripts/e2e/cases/07-run.mjs` | P-22 · 确认归档 · 前置 I: I-173 | 未测，待 T07 |
| B | B-122 | T07 | `scripts/e2e/cases/07-run.mjs` | P-23 · 刷新隔离状态 · 前置 I: I-120 | 未测，待 T07 |
| B | B-123 | T07 | `scripts/e2e/cases/07-run.mjs` | P-23 · 点击验证隔离 · 前置 I: I-227 | 未测，待 T07 |
| B | B-124 | T07 | `scripts/e2e/cases/07-run.mjs` | P-24 · 刷新集成状态 · 前置 I: I-034 | 未测，待 T07 |
| B | B-125 | T07 | `scripts/e2e/cases/07-run.mjs` | P-25 · 重新画像 · 前置 I: I-074 | 未测，待 T07 |
| B | B-126 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 打开创建项目 · 前置 I: 无 | 未测，待 T07 |
| B | B-127 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 填写项目名称 · 前置 I: 无 | 未测，待 T07 |
| B | B-128 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 填写需求描述 · 前置 I: 无 | 未测，待 T07 |
| B | B-129 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 选择 Agent 卡片 · 前置 I: 无 | 未测，待 T07 |
| B | B-130 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 选择编排卡片 · 前置 I: 无 | 未测，待 T07 |
| B | B-131 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 提交创建项目 · 前置 I: I-205 | 未测，待 T07 |
| B | B-132 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 取消创建 · 前置 I: 无 | 未测，待 T07 |
| B | B-133 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 打开项目卡片 · 前置 I: I-107,I-031,I-142 | 未测，待 T07 |
| B | B-134 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 点击执行 · 前置 I: I-207 | 未测，待 T07 |
| B | B-135 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 点击停止 · 前置 I: I-209 | 未测，待 T07 |
| B | B-136 | T07 | `scripts/e2e/cases/07-run.mjs` | P-26 · 点击删除并确认 · 前置 I: I-016 | 未测，待 T07 |
| B | B-137 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 切换项目标签 · 前置 I: 无 | 未测，待 T07 |
| B | B-138 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 点击执行 · 前置 I: I-207 | 未测，待 T07 |
| B | B-139 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 点击停止 · 前置 I: I-209 | 未测，待 T07 |
| B | B-140 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 点击 Agent 链接 · 前置 I: I-033 | 未测，待 T07 |
| B | B-141 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 展开 Agent 行 · 前置 I: 无 | 未测，待 T07 |
| B | B-142 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 展开工作流行 · 前置 I: 无 | 未测，待 T07 |
| B | B-143 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 展开子 Agent 行 · 前置 I: 无 | 未测，待 T07 |
| B | B-144 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 点击下一页 · 前置 I: I-121 | 未测，待 T07 |
| B | B-145 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 点击返回 · 前置 I: 无 | 未测，待 T07 |
| B | B-146 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 刷新看板 · 前置 I: I-130 | 未测，待 T08 |
| B | B-147 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 打开新建任务 · 前置 I: 无 | 未测，待 T08 |
| B | B-148 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 填写标题 · 前置 I: 无 | 未测，待 T08 |
| B | B-149 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 提交创建任务 · 前置 I: I-233 | 未测，待 T08 |
| B | B-150 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 开启需我处理过滤 · 前置 I: I-130 | 未测，待 T08 |
| B | B-151 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 开启 Agent 负责人过滤 · 前置 I: I-130 | 未测，待 T08 |
| B | B-152 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 清除过滤 · 前置 I: I-130 | 未测，待 T08 |
| B | B-153 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 打开任务卡 · 前置 I: I-131 | 未测，待 T08 |
| B | B-154 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 指派任务 · 前置 I: I-234 | 未测，待 T08 |
| B | B-155 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 提交评论 · 前置 I: I-235 | 未测，待 T08 |
| B | B-156 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 更新状态 · 前置 I: I-237 | 未测，待 T08 |
| B | B-157 | T08 | `scripts/e2e/cases/08-run.mjs` | P-29 · 刷新收件箱 · 前置 I: I-083 | 未测，待 T08 |
| B | B-158 | T08 | `scripts/e2e/cases/08-run.mjs` | P-29 · 标记单条已读 · 前置 I: I-199 | 未测，待 T08 |
| B | B-159 | T08 | `scripts/e2e/cases/08-run.mjs` | P-29 · 归档单条 · 前置 I: I-198 | 未测，待 T08 |
| B | B-160 | T08 | `scripts/e2e/cases/08-run.mjs` | P-29 · 全部标读 · 前置 I: I-197 | 未测，待 T08 |
| B | B-161 | T08 | `scripts/e2e/cases/08-run.mjs` | P-29 · 归档已读 · 前置 I: I-196 | 未测，待 T08 |
| B | B-162 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 切换团队/小队标签 · 前置 I: I-133,I-128 | 未测，待 T08 |
| B | B-163 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 刷新团队/小队 · 前置 I: I-133,I-128 | 未测，待 T08 |
| B | B-164 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 创建团队 · 前置 I: I-241 | 未测，待 T08 |
| B | B-165 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 打开团队详情 · 前置 I: I-134,I-135 | 未测，待 T08 |
| B | B-166 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 添加团队成员 · 前置 I: I-244 | 未测，待 T08 |
| B | B-167 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 移除团队成员 · 前置 I: I-021 | 未测，待 T08 |
| B | B-168 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 认领团队资产 · 前置 I: I-242 | 未测，待 T08 |
| B | B-169 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 释放团队资产 · 前置 I: I-243 | 未测，待 T08 |
| B | B-170 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 转移团队负责人 · 前置 I: I-246 | 未测，待 T08 |
| B | B-171 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 创建小队 · 前置 I: I-229 | 未测，待 T08 |
| B | B-172 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 添加小队成员 · 前置 I: I-232 | 未测，待 T08 |
| B | B-173 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 移除小队成员 · 前置 I: I-020 | 未测，待 T08 |
| B | B-174 | T08 | `scripts/e2e/cases/08-run.mjs` | P-30 · 变更小队状态 · 前置 I: I-230 | 未测，待 T08 |
| B | B-175 | T08 | `scripts/e2e/cases/08-run.mjs` | P-31 · 打开 Agent 选择 · 前置 I: I-031 | 未测，待 T08 |
| B | B-176 | T08 | `scripts/e2e/cases/08-run.mjs` | P-31 · 选择 Agent · 前置 I: 无 | 未测，待 T08 |
| B | B-177 | T08 | `scripts/e2e/cases/08-run.mjs` | P-31 · 发送消息 · 前置 I: I-152 | 未测，待 T08 |
| B | B-178 | T08 | `scripts/e2e/cases/08-run.mjs` | P-32 · 打开添加来源 · 前置 I: 无 | 未测，待 T08 |
| B | B-179 | T08 | `scripts/e2e/cases/08-run.mjs` | P-32 · 添加知识来源 · 前置 I: I-153 | 未测，待 T08 |
| B | B-180 | T08 | `scripts/e2e/cases/08-run.mjs` | P-32 · 打开标签表单 · 前置 I: 无 | 未测，待 T08 |
| B | B-181 | T08 | `scripts/e2e/cases/08-run.mjs` | P-32 · 创建标签 · 前置 I: I-148 | 未测，待 T08 |
| B | B-182 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 切换记忆标签 · 前置 I: 无 | 未测，待 T08 |
| B | B-183 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 刷新记忆/提案 · 前置 I: I-114,I-116 | 未测，待 T08 |
| B | B-184 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 写入记忆 · 前置 I: I-217 | 未测，待 T08 |
| B | B-185 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 查看评审 · 前置 I: I-117 | 未测，待 T08 |
| B | B-186 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 检疫来源 · 前置 I: I-218 | 未测，待 T08 |
| B | B-187 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 记录探针 · 前置 I: I-220 | 未测，待 T08 |
| B | B-188 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 记录影子结果 · 前置 I: I-222 | 未测，待 T08 |
| B | B-189 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 签署提案 · 前置 I: I-224 | 未测，待 T08 |
| B | B-190 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 创建可改面 · 前置 I: I-225 | 未测，待 T08 |
| B | B-191 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 编辑可改面 · 前置 I: I-270 | 未测，待 T08 |
| B | B-192 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 删除可改面 · 前置 I: I-019 | 未测，待 T08 |
| B | B-193 | T08 | `scripts/e2e/cases/08-run.mjs` | P-33 · 创建提案 · 前置 I: I-219 | 未测，待 T08 |
| B | B-194 | T08 | `scripts/e2e/cases/08-run.mjs` | P-34 · 刷新监控 · 前置 I: I-088 | 未测，待 T08 |
| B | B-195 | T08 | `scripts/e2e/cases/08-run.mjs` | P-34 · 切换排行维度 · 前置 I: I-096 | 未测，待 T08 |
| B | B-196 | T08 | `scripts/e2e/cases/08-run.mjs` | P-35 · 刷新告警 · 前置 I: I-041 | 未测，待 T08 |
| B | B-197 | T08 | `scripts/e2e/cases/08-run.mjs` | P-35 · 确认单条告警 · 前置 I: I-164 | 未测，待 T08 |
| B | B-198 | T08 | `scripts/e2e/cases/08-run.mjs` | P-35 · 确认全部告警 · 前置 I: I-163 | 未测，待 T08 |
| B | B-199 | T08 | `scripts/e2e/cases/08-run.mjs` | P-36 · 打开创建用户 · 前置 I: 无 | 未测，待 T08 |
| B | B-200 | T08 | `scripts/e2e/cases/08-run.mjs` | P-36 · 选择项目范围 · 前置 I: 无 | 未测，待 T08 |
| B | B-201 | T08 | `scripts/e2e/cases/08-run.mjs` | P-36 · 点击创建用户 · 前置 I: I-171 | 未测，待 T08 |
| B | B-202 | T08 | `scripts/e2e/cases/08-run.mjs` | P-36 · 打开编辑 · 前置 I: 无 | 未测，待 T08 |
| B | B-203 | T08 | `scripts/e2e/cases/08-run.mjs` | P-36 · 保存用户 · 前置 I: I-261 | 未测，待 T08 |
| B | B-204 | T08 | `scripts/e2e/cases/08-run.mjs` | P-36 · 取消编辑 · 前置 I: 无 | 未测，待 T08 |
| B | B-205 | T08 | `scripts/e2e/cases/08-run.mjs` | P-36 · 点击删除并确认 · 前置 I: I-012 | 未测，待 T08 |
| B | B-206 | T08 | `scripts/e2e/cases/08-run.mjs` | P-37 · 刷新审计 · 前置 I: I-045 | 未测，待 T08 |
| B | B-207 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「工具库」 · 前置 I: I-137,I-096 | 未测，待 T06 |
| B | B-208 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「工作流」 · 前置 I: I-142,I-137 | 未测，待 T06 |
| B | B-209 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「角色」 · 前置 I: I-110 | 未测，待 T06 |
| B | B-210 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「Agent」 · 前置 I: I-031 | 未测，待 T06 |
| B | B-211 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「阶段模型配置」 · 前置 I: I-030 | 未测，待 T06 |
| B | B-212 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「决策模型目录」 · 前置 I: I-073 | 未测，待 T06 |
| B | B-213 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「编排」 · 前置 I: I-099 | 未测，待 T06 |
| B | B-214 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「Agent 管控」 · 前置 I: I-070,I-071,I-072,I-069,I-119,I-118,I-113 | 未测，待 T06 |
| B | B-215 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「运行时」 · 前置 I: I-125,I-123,I-121,I-126 | 未测，待 T06 |
| B | B-216 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「回放」 · 前置 I: I-130 | 未测，待 T06 |
| B | B-217 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「自动化」 · 前置 I: I-057 | 未测，待 T06 |
| B | B-218 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「执行隔离」 · 前置 I: I-120 | 未测，待 T06 |
| B | B-219 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「对外集成」 · 前置 I: I-031 | 未测，待 T06 |
| B | B-220 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「环境参谋」 · 前置 I: I-074 | 未测，待 T06 |
| B | B-221 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「任务」 · 前置 I: I-130 | 未测，待 T06 |
| B | B-222 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「收件箱」 · 前置 I: I-083 | 未测，待 T06 |
| B | B-223 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「团队与小队」 · 前置 I: I-133,I-128,I-130 | 未测，待 T06 |
| B | B-224 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「💬 对话中心」 · 前置 I: I-067,I-031,I-126,I-107,I-068 | 未测，待 T06 |
| B | B-225 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「知识库」 · 前置 I: I-031,I-107,I-032 | 未测，待 T06 |
| B | B-226 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「记忆中心」 · 前置 I: I-114,I-115,I-119,I-112 | 未测，待 T06 |
| B | B-227 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「监控」 · 前置 I: I-086,I-097,I-090,I-096,I-123 | 未测，待 T06 |
| B | B-228 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「告警中心」 · 前置 I: I-041 | 未测，待 T06 |
| B | B-229 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「审批」 · 前置 I: I-043 | 未测，待 T06 |
| B | B-230 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「用户管理」 · 前置 I: I-054,I-028 | 未测，待 T06 |
| B | B-231 | T06 | `scripts/e2e/cases/06-run.mjs` | P-04 · 点击「审计日志」 · 前置 I: I-045,I-047 | 未测，待 T06 |
| B | B-232 | T08 | `scripts/e2e/cases/08-run.mjs` | P-38 · 刷新审批 · 前置 I: I-043 | 未测，待 T08 |
| B | B-233 | T08 | `scripts/e2e/cases/08-run.mjs` | P-38 · 打开审批详情 · 前置 I: 无 | 未测，待 T08 |
| B | B-234 | T08 | `scripts/e2e/cases/08-run.mjs` | P-38 · 选择通过 · 前置 I: 无 | 未测，待 T08 |
| B | B-235 | T08 | `scripts/e2e/cases/08-run.mjs` | P-38 · 选择拒绝 · 前置 I: 无 | 未测，待 T08 |
| B | B-236 | T08 | `scripts/e2e/cases/08-run.mjs` | P-38 · 提交审批响应 · 前置 I: I-165 | 未测，待 T08 |
| B | B-237 | T08 | `scripts/e2e/cases/08-run.mjs` | P-38 · 取消响应 · 前置 I: 无 | 未测，待 T08 |
| B | B-238 | T08 | `scripts/e2e/cases/08-run.mjs` | P-38 · 打开另一审批项 · 前置 I: 无 | 未测，待 T08 |
| B | B-239 | T06 | `scripts/e2e/cases/06-run.mjs` | P-01 · 输入密码 · 前置 I: 无 | 未测，待 T06 |
| B | B-240 | T06 | `scripts/e2e/cases/06-run.mjs` | P-02 · 输入旧密码 · 前置 I: 无 | 未测，待 T06 |
| B | B-241 | T06 | `scripts/e2e/cases/06-run.mjs` | P-02 · 输入新密码 · 前置 I: 无 | 未测，待 T06 |
| B | B-242 | T08 | `scripts/e2e/cases/08-run.mjs` | P-28 · 填写描述 · 前置 I: 无 | 未测，待 T08 |
| B | B-243 | T06 | `scripts/e2e/cases/06-run.mjs` | P-06 · 点击保存工具 · 前置 I: I-273 | 未测，待 T06 |
| B | B-244 | T06 | `scripts/e2e/cases/06-run.mjs` | P-13 · 保存 Agent 配置 · 前置 I: I-257 | 未测，待 T06 |
| B | B-245 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 填写工作流名称 · 前置 I: 无 | 未测，待 T06 |
| B | B-246 | T06 | `scripts/e2e/cases/06-run.mjs` | P-08 · 填写工作流描述 · 前置 I: 无 | 未测，待 T06 |
| B | B-247 | T06 | `scripts/e2e/cases/06-run.mjs` | P-13 · 填写 Agent 名称 · 前置 I: 无 | 未测，待 T06 |
| B | B-248 | T06 | `scripts/e2e/cases/06-run.mjs` | P-13 · 选择在线运行时 · 前置 I: 无 | 未测，待 T06 |
| B | B-249 | T06 | `scripts/e2e/cases/06-run.mjs` | P-13 · 选择可用模型 · 前置 I: 无 | 未测，待 T06 |
| B | B-250 | T07 | `scripts/e2e/cases/07-run.mjs` | P-17 · 填写编排名称 · 前置 I: 无 | 未测，待 T07 |
| B | B-251 | T07 | `scripts/e2e/cases/07-run.mjs` | P-17 · 填写包含该 Agent 的 YAML · 前置 I: 无 | 未测，待 T07 |
| B | B-252 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 切换至项目 Agent 标签 · 前置 I: I-095,I-099,I-097 | 未测，待 T07 |
| B | B-253 | T07 | `scripts/e2e/cases/07-run.mjs` | P-27 · 切换至项目监控标签 · 前置 I: I-087 | 未测，待 T07 |
| B | B-254 | T07 | `scripts/e2e/cases/07-run.mjs` | P-16 · 点击「新建编排」 · 前置 I: 无 | 未测，待 T07 |
| C | C3.1 | T09 | `scripts/e2e/cases/09-run.mjs` | B-207 · 点击「工具库」 P-04 · 完整 I 链: I-137,I-096 | 未测，待 T09 |
| C | C3.2 | T09 | `scripts/e2e/cases/09-run.mjs` | B-018 · 点击保存工具 P-06 · 完整 I 链: I-247 | 未测，待 T09 |
| C | C3.3 | T09 | `scripts/e2e/cases/09-run.mjs` | B-208 · 点击「工作流」 P-04 · 完整 I 链: I-142,I-137 | 未测，待 T09 |
| C | C3.11 | T09 | `scripts/e2e/cases/09-run.mjs` | B-245 · 填写工作流名称 P-08 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.12 | T09 | `scripts/e2e/cases/09-run.mjs` | B-246 · 填写工作流描述 P-08 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.18 | T09 | `scripts/e2e/cases/09-run.mjs` | B-032 · 点击添加工具节点 P-08 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.4 | T09 | `scripts/e2e/cases/09-run.mjs` | B-037 · 点击保存工作流 P-08 · 完整 I 链: I-250 | 未测，待 T09 |
| C | C3.5 | T09 | `scripts/e2e/cases/09-run.mjs` | B-027 · 点击发布 P-07 · 完整 I 链: I-251 | 未测，待 T09 |
| C | C3.13 | T09 | `scripts/e2e/cases/09-run.mjs` | B-247 · 填写 Agent 名称 P-13 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.14 | T09 | `scripts/e2e/cases/09-run.mjs` | B-248 · 选择在线运行时 P-13 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.15 | T09 | `scripts/e2e/cases/09-run.mjs` | B-249 · 选择可用模型 P-13 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.6 | T09 | `scripts/e2e/cases/09-run.mjs` | B-073 · 保存 Agent 配置 P-13 · 完整 I 链: I-146 | 未测，待 T09 |
| C | C3.19 | T09 | `scripts/e2e/cases/09-run.mjs` | B-213 · 点击「编排」 P-04 · 完整 I 链: I-099 | 未测，待 T09 |
| C | C3.20 | T09 | `scripts/e2e/cases/09-run.mjs` | B-254 · 点击「新建编排」 P-16 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.16 | T09 | `scripts/e2e/cases/09-run.mjs` | B-250 · 填写编排名称 P-17 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.17 | T09 | `scripts/e2e/cases/09-run.mjs` | B-251 · 填写包含该 Agent 的 YAML P-17 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.7 | T09 | `scripts/e2e/cases/09-run.mjs` | B-084 · 验证编排 P-17 · 完整 I 链: I-204 | 未测，待 T09 |
| C | C3.8 | T09 | `scripts/e2e/cases/09-run.mjs` | B-085 · 应用编排 P-17 · 完整 I 链: I-201 | 未测，待 T09 |
| C | C1.1 | T09 | `scripts/e2e/cases/09-run.mjs` | B-008 · 点击「项目」 P-04 · 完整 I 链: I-107,I-031,I-142,I-099 | 未测，待 T09 |
| C | C3.9 | T09 | `scripts/e2e/cases/09-run.mjs` | B-129 · 选择 Agent 卡片 P-26 · 完整 I 链: 无 | 未测，待 T09 |
| C | C3.10 | T09 | `scripts/e2e/cases/09-run.mjs` | B-130 · 选择编排卡片 P-26 · 完整 I 链: 无 | 未测，待 T09 |
| C | C1.2 | T09 | `scripts/e2e/cases/09-run.mjs` | B-131 · 提交创建项目 P-26 · 完整 I 链: I-205 | 未测，待 T09 |
| C | C1.3 | T09 | `scripts/e2e/cases/09-run.mjs` | B-133 · 打开项目卡片 P-26 · 完整 I 链: I-107,I-031,I-142 | 未测，待 T09 |
| C | C2.1 | T09 | `scripts/e2e/cases/09-run.mjs` | B-230 · 点击「用户管理」 P-04 · 完整 I 链: I-054,I-028 | 未测，待 T09 |
| C | C2.2 | T09 | `scripts/e2e/cases/09-run.mjs` | B-201 · 点击创建用户 P-36 · 完整 I 链: I-171 | 未测，待 T09 |
| C | C2.3 | T09 | `scripts/e2e/cases/09-run.mjs` | B-203 · 保存用户 P-36 · 完整 I 链: I-261 | 未测，待 T09 |
| C | C2.4 | T09 | `scripts/e2e/cases/09-run.mjs` | B-164 · 创建团队 P-30 · 完整 I 链: I-241 | 未测，待 T09 |
| C | C2.5 | T09 | `scripts/e2e/cases/09-run.mjs` | B-166 · 添加团队成员 P-30 · 完整 I 链: I-244 | 未测，待 T09 |
| C | C2.6 | T09 | `scripts/e2e/cases/09-run.mjs` | B-133 · 打开项目卡片 P-26 · 完整 I 链: I-107,I-031,I-142 | 未测，待 T09 |
| C | C4.1 | T09 | `scripts/e2e/cases/09-run.mjs` | B-146 · 刷新看板 P-28 · 完整 I 链: I-130 | 未测，待 T09 |
| C | C4.2 | T09 | `scripts/e2e/cases/09-run.mjs` | B-149 · 提交创建任务 P-28 · 完整 I 链: I-233 | 未测，待 T09 |
| C | C4.3 | T09 | `scripts/e2e/cases/09-run.mjs` | B-154 · 指派任务 P-28 · 完整 I 链: I-234 | 未测，待 T09 |
| C | C4.4 | T09 | `scripts/e2e/cases/09-run.mjs` | B-157 · 刷新收件箱 P-29 · 完整 I 链: I-083 | 未测，待 T09 |
| C | C4.5 | T09 | `scripts/e2e/cases/09-run.mjs` | B-158 · 标记单条已读 P-29 · 完整 I 链: I-199 | 未测，待 T09 |
| C | C4.6 | T09 | `scripts/e2e/cases/09-run.mjs` | B-155 · 提交评论 P-28 · 完整 I 链: I-235 | 未测，待 T09 |
| C | C5.1 | T09 | `scripts/e2e/cases/09-run.mjs` | B-134 · 点击执行 P-26 · 完整 I 链: I-207 | 未测，待 T09 |
| C | C5.2 | T09 | `scripts/e2e/cases/09-run.mjs` | B-068 · 点击运行 P-12 · 完整 I 链: I-159 | 未测，待 T09 |
| C | C5.3 | T09 | `scripts/e2e/cases/09-run.mjs` | B-252 · 切换至项目 Agent 标签 P-27 · 完整 I 链: I-095,I-099,I-097 | 未测，待 T09 |
| C | C5.4 | T09 | `scripts/e2e/cases/09-run.mjs` | B-099 · 打开任务回放 P-21 · 完整 I 链: I-132 | 未测，待 T09 |
| C | C5.6 | T09 | `scripts/e2e/cases/09-run.mjs` | B-135 · 点击停止 P-26 · 完整 I 链: I-209 | 未测，待 T09 |
| C | C6.1 | T09 | `scripts/e2e/cases/09-run.mjs` | B-133 · 打开项目卡片 P-26 · 完整 I 链: I-107,I-031,I-142 | 未测，待 T09 |
| C | C6.2 | T09 | `scripts/e2e/cases/09-run.mjs` | B-253 · 切换至项目监控标签 P-27 · 完整 I 链: I-087 | 未测，待 T09 |
| C | C6.3 | T09 | `scripts/e2e/cases/09-run.mjs` | B-196 · 刷新告警 P-35 · 完整 I 链: I-041 | 未测，待 T09 |
| C | C6.4 | T09 | `scripts/e2e/cases/09-run.mjs` | B-206 · 刷新审计 P-37 · 完整 I 链: I-045 | 未测，待 T09 |

## 资源隔离与证据索引

- T02 使用唯一前缀 `t02-20261106-r1-*`、独立本地 schema 及五个各自浏览器 profile；各未来执行批次须继续用 manifest 中的唯一 batch 前缀、身份与 profile。T06/T07/T08 分别独占 `06-run.mjs`/`07-run.mjs`/`08-run.mjs`；T09 独占复杂项目资源链和 `09-run.mjs`。`prerequisite_i` 在批次清单中按对应 B/C 行逐条冻结。共享项目/记录空间不得交叉复用。
- `raw/batches.json` 是 ID、owner、batch、确切文件、前置和输出映射的机器可读清单；`raw/probes/` 每份输出有 batch ID、分母、owner、ID 集和退出码。mysql/API/browser 三类 closure 输出共同指向同一 umbrella batch。
- `raw/network/` 保存脱敏 HAR 与 OpenAPI method/path；`raw/responses/` 保存状态摘要；`raw/request_logs/` 保存逐身份浏览器可见项和状态。`raw/screenshots/admin-projects.png` 是本地真实浏览器页面；OCR 输出在受限 raw。没有保存 header/cookie/body、口令或 token。四类 raw 证据均 0700 目录/0600 文件、gitignore 排除。
- `raw/runtime/credentials.json` 仅供隔离播种时临时使用，已在本轮结束前删除；其余全量原始 OpenAPI 与浏览器材料在受限目录，不作为公开文档。

## 操作与退出摘要

| 探针 | 实际命令/操作 | 结果 | 退出码 | 输出索引 |
|---|---|---|---:|---|
| MySQL | `mysql --no-defaults --protocol TCP -h 127.0.0.1 -P 3307 -u root -N -e 'SELECT VERSION()'`；本任务隔离播种脚本 | MySQL 8.0.46；67 表；5 合成身份；失败的系统 Python 播种已用项目 Python 重跑成功 | 0（最终） | `raw/probes/mysql-summary.txt` |
| API | `GET http://127.0.0.1:18738/health`；`GET /openapi.json` | HTTP 200；275 method/path 与附录 A 完全相同 | 0 | `raw/probes/api-summary.txt`; `raw/network/live-openapi-methods.json` |
| 浏览器 | Playwright 1.65.0 本地真实 UI 五身份登录、导航与控件盘点；强制改密/恢复 | 5/5 登录成功；P-02 改密态进入；全部业务动作未测 | 0（最终） | `raw/probes/browser-summary.txt`; `raw/runtime/browser-inventory.json`; `raw/runtime/forced-password-controls.json` |
| 敏感扫描与 OCR | `python3 scripts/acceptance/check_evidence.py --task T02`（最终 verify）及 PATH 内受限 tesseract | 真实退出码见本轮 verify；OCR 命令退出 0 | — | raw 原件 |

## MALI-46 先前工作树 verify（历史记录，不代表当前 checkout）

按 T02 的精确顺序执行：`python3 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'`（7 tests，退出码 0）；`python3 scripts/acceptance/check_evidence.py --task T02`（输出 `T02 evidence check passed: raw evidence scanned; public index contains no detected sensitive data.`，退出码 0）；`git diff --check`（无输出，退出码 0）。两条 Python 命令的进程 PATH 前置了本任务私有 `local-runtime/portable-tools/bin`，以便校验器调用隔离 OCR 工具；命令参数与任务 verify 相同。

## 最终边界

本任务只冻结运行分母、owner 与执行资源，不验收产品功能。远端环境、远端数据库身份/角色实权保持 `NOT_VERIFIED`，不得折算成本地结果。AC-1/4/8 的验收仍须后续逐行实跑；任何依赖链、登录、页面动作或持久状态未实际执行的项目继续是 `NOT_RUN`。

## MALI-63 恢复复核（当前 checkout，2026-11-06 23:57 +0800）

### 基线与旧产物核对

- 当前分支 `agent/agent/mali-63`，HEAD `275c5ffa09593f58fb72084b5f5d06ad9baa215b`。当前 HEAD 包含 `8d452237` 和 handler 修复 `b8853641`；`b8853641` 是祖先，路由归属代码保留。当前 HEAD 不包含 `ba11a640` 或 `a8056ce8`；它们仍在分支 `agent/agent/mali-46-edf44d9dbfd0` 上。没有 reset、cherry-pick 或覆盖这些分支/提交。
- `ba11a640` 含此前工作树提交的 T02 raw，`a8056ce8` 是随后补记的阻塞说明。该 raw 未由受控、独立且带完整性来源的存储交付到本 checkout；不从已提交 raw blob 复用或宣称可恢复。`git status --short --branch` 在本轮开始时仅见运行时元数据 `?? .multica/`、`?? AGENTS.md`，无 T02 raw。
- `.specs/LESSONS.md` 检索命中 L-014（第 355–366 行）：MySQL 语义不可由 SQLite 替代。本次与其差异是 T02 不做 schema 迁移；仍按 MySQL 作为唯一目标方言，不以 SQLite 结果抵扣。没有再次尝试 SQLite。
- 当前代码静态路由映射复核命令：`python3 -c 'from scripts.acceptance import check_evidence as c; ids=c.t02_expected_ids(); routes=c.t02_runtime_route_modules(); ops=c.t02_expected_operation_by_id(); owners={"T03":0,"T04":0,"T05":0}; missing=[]
for item,op in ops.items():
 modules=routes.get(op,set())
 if len(modules)!=1: missing.append(item); continue
 module=next(iter(modules)); owner="T03" if module in c.T02_I_T03_MODULES else "T04" if module in c.T02_I_T04_MODULES else "T05"; owners[owner]+=1
print({"counts":{k:len(v) for k,v in ids.items()},"flow":len(c.t02_expected_flow_ids()),"owners":owners,"runtime_routes_matched":sum(len(routes.get(op,set()))==1 for op in ops.values()),"route_gaps":len(missing)})'` → exit 0，输出 `I/B/C=275/254/44`、流程 I=34、handler 映射 `T03/T04/T05=103/61/111`、275/275 路由各唯一命中、缺口 0。**这是当前代码的静态映射检查，不是本任务所需的实时 OpenAPI/浏览器探针，不能冻结分母或解锁下游。**

### 本轮探针和环境缺口

以下实际服务探针于 2026-11-06 23:57 +0800 执行。当前 8000/5173 服务属于其他 checkout，不能作为 MALI-63 的本地替代环境证据：

| 命令 | 真实结果 | 退出码 | 判定 |
|---|---|---:|---|
| `curl -sS -o /dev/null -w 'health_http=%{http_code}\n' http://127.0.0.1:8000/api/health` | `health_http=200` | 0 | 其他 checkout；不计本任务探针 |
| `curl -sS -o /dev/null -w 'openapi_http=%{http_code}\n' http://127.0.0.1:8000/openapi.json` | `openapi_http=401` | 0 | 未取得实时 OpenAPI，不计通过 |
| `curl -sS -o /dev/null -w 'frontend_http=%{http_code}\n' http://127.0.0.1:5173/` | `frontend_http=200` | 0 | 其他 checkout；不计本任务探针 |
| `mysql --no-defaults --protocol=tcp -h 127.0.0.1 -P 3307 -u malizhi -e 'SELECT VERSION()'` | MySQL `1045` account access denied；没有读写数据库 | 1 | 无本任务隔离 schema/身份证据 |
| `node -e 'for (const name of ["playwright", "@playwright/test", "puppeteer"]) { try { console.log(name + "=" + require.resolve(name)) } catch { console.log(name + "=missing") } }'` | 三个浏览器自动化模块均为 `missing` | 0 | 无浏览器采集依赖 |
| `command -v chromium chromium-browser google-chrome tesseract` | 无输出 | 0 | 无可执行浏览器或 OCR 引擎 |
| `python3 -m venv .worktrees/mali63-t02/.venv && .worktrees/mali63-t02/.venv/bin/python -m pip install --disable-pip-version-check -r backend/requirements.txt playwright` | pip 输出 DNS retry：`Temporary failure in name resolution`；安装仍在重试时对该次安装进程发送 SIGTERM，最终 pip 退出码未观测 | 未观测 | 不将缺失包伪报为已安装 |

私有目录 `.worktrees/mali63-t02/` 和空目录 `.worktrees/mali63-t02/raw/` 已设为 `0700`；`.worktrees/` 命中仓库忽略规则。该位置是本任务本地受控暂存位置，但当前没有任何 raw 文件或可校验的 raw 哈希。校验器要求的 `.specs/web-delivery-acceptance/evidence/T02/raw/` 目前不存在，且此路径未被 `.gitignore` 忽略；本轮未把任何敏感原件放入该路径、未修改 `.gitignore`，也未复制其他 worktree/分支中的材料。

### 复验与结论

- `python3 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py'` → `Ran 11 tests ... OK`，退出码 0。stderr 摘要：无；stdout 有 `backend/config.py:190` 的未关闭文件 `ResourceWarning`。路由模块错配、owner 错配、重复路由等负例由测试覆盖。
- `python3 scripts/acceptance/check_evidence.py --task T02` → 退出码 1，stdout 仅报 5 个类别：T02 raw 目录、Network/HAR、截图、响应、请求日志缺失；未输出值。stderr 摘要：无。该失败是 fail-closed 的预期结果，不是 T02 通过。
- `git diff --check` → 无输出，退出码 0。
- TASK 指定的精确复合命令 `python3 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py' && python3 scripts/acceptance/check_evidence.py --task T02 && git diff --check` 已原样重跑，退出码 1；单测通过，第二项报告上述 5 类缺件，第三项因 `&&` 短路未执行。随后单独执行 `git diff --check`，退出码 0。复合命令 stdout 为 11 tests OK 与 5 条 BLOCKED；stderr 摘要为 `backend/config.py:190` `ResourceWarning`，没有密钥值。
- 本地代替采集中的 MySQL 探针因账号授权失败；实时 OpenAPI 来自其他 checkout 且返回 401；浏览器及 OCR 工具缺失且 pip 无法解析包源。因此未生成新的 Network/HAR、截图、响应或请求日志；五类身份未重采；I/B/C 的实时批次与唯一 owner 尚未冻结。登记远端为 `NOT_VERIFIED`，本轮未执行的 B/C 动作保持 `NOT_RUN`。
- 当前分母/owner 仅是代码静态候选映射。T02 判定 **BLOCKED**，未满足 done，T03～T05 禁止放行；未声称 T02 或父 issue 通过。

### 受控 raw 恢复/重采步骤（尚未完成）

1. 在任务 checkout 下使用 `.worktrees/mali63-t02/raw/` 保存本任务新采的原始件；先确认目录与文件权限分别为 `0700`/`0600`，确认路径仍命中 `.worktrees/` 忽略规则。不要把原件复制进 Git 跟踪或公开附件。
2. 每批不超过 5 个 ID，记录原始命令、批次、时间、身份、退出码和脱敏输出索引。采集后为目录内每个文件生成相对路径、字节数、SHA-256 清单；恢复前后重新计算并逐项比对，差异即停止，不使用未校验副本。
3. 为精确运行既有校验器，将经哈希比对的原件恢复到 `evidence/T02/raw/`；仅在确认该 checkout 的本地排除规则覆盖此路径且 `git check-ignore` 返回 0 后执行校验。干净 checkout 若没有原件，则按同一批次方案重新采集；不得依赖其它任务 worktree 或 Git blob。
4. 对 Network/HAR、截图（含 OCR）、响应和逐请求日志完成敏感项扫描，只在公开索引写文件位置/类别与 SHA-256，不写口令、token、个人数据或原始响应内容。重跑精确 verify；任一原件缺失、哈希不一致、不可扫描或扫描失败均保持阻塞。

下一步需在可访问的本地 MySQL 隔离实例上完成五类合成身份和服务关联，并为当前 checkout 提供可用浏览器/OCR 运行时（或能够安装这些依赖的包源）；之后从该 checkout 启动本地服务、逐批重采，并在同一 SHA 的干净 checkout 按上述恢复/重采步骤复验。不得以其他 checkout 的服务或旧 raw 抵扣。


## MALI-63 本轮恢复重采与干净检出复验（2026-11-07 01:42 +0800）

**当前裁决：BLOCKED；T02 未通过，T03～T05 不放行。** 本节优先于本文较早的历史 PASS/分母冻结记载：那些结论依赖未能受控恢复到本 checkout 的旧 raw，本轮不以旧 raw 或旧 branch blob 抵扣。当前执行分支 `agent/agent/mali-63`，代码 HEAD `cf475fef4646b6e1782043351856507e04f8f1e4`；未 reset、覆盖或 cherry-pick 旧提交。

### 执行前检查与方案差异

- 已查阅 `.specs/LESSONS.md` L-014（第 355–366 行）。MySQL 是本次目标方言；API 路由表生成不读数据库行，不能用 SQLite 结果替代 MySQL 探针。实际数据库探针与本地 API 启动均使用登记的 MySQL `127.0.0.1:3307`。
- 当前复核沿用本 change 已批准的隔离 schema `agentflow_t01_local`，没有读取旧 raw、其他 checkout 的服务或凭据。现有 T01 五类合成身份记录可见，但本轮未生成新身份，也未取得可用登录方式。

### 本轮探针结果

- MySQL 本地探针退出码 0：MySQL `8.0.46-0ubuntu0.22.04.4`，`127.0.0.1:3307`，schema `agentflow_t01_local` 存在、67 张表。只读取版本、监听地址、当前本地连接主体和 schema/table 元数据；未用 SQL 读取应用表行或写入数据。
- 在当前 checkout 使用该 MySQL schema 启动本地 API（8001）和 Vite 页面（5174）；API `/api/health` 返回 200，`/api/auth/list` 返回 200。HTTP `/openapi.json` 返回 401（响应 22 bytes），因此不把受保护的 HTTP OpenAPI 请求写成成功。
- 同一 checkout 的 FastAPI `app.openapi()` 与当前 route table 在配置 MySQL `DATABASE_URL` 时得到 277 个 method/path；排除两项微调后为 275。与需求附录 A 的 275 项差异为新增 0、缺失 0；275/275 每项唯一命中 handler module，当前 I owner 候选为 T03/T04/T05 = 103/61/111。该数据是当前代码的 in-process 路由清单，不代替 HTTP OpenAPI 响应，也不单独解锁 T02。
- Playwright `1.65.0` / Chromium `156.0.8078.4` 在真实浏览器打开当前 checkout 登录页；本地 API 请求明确转到 8001，外部源请求被拦截。五个已有合成身份候选（guest/admin/owner/participant/operator）均到达密码输入页；单次 admin 合成账户登录尝试返回 401，没有建立会话。截图与 HAR 不含密码或 session；HAR 内容采用 omit。登录后页面控件未取证，B 分母未测；C 项目链未执行，C 分母未测。B=254、C=44 仍仅是静态候选数，非本轮实测冻结值。远端保持 `NOT_VERIFIED`，未执行动作保持 `NOT_RUN`。
- 浏览器采集生成 5 张身份选择截图、HAR、浏览器请求日志、API 状态摘要和后端 access-log 摘要。外部请求没有放行。OCR 使用任务自建 `.worktrees/mali63-t02/ocr-root` 内的 Tesseract `4.1.1`；扫描 70 个 raw 文件无敏感命中。任务依赖版本：Node `v22.23.1`、npm `10.9.8`、Vite `5.4.21`。

### Raw 保管、哈希与干净检出恢复

- 当前 raw 唯一持久副本位于本地忽略路径 `.worktrees/mali63-t02/raw/`，目录权限 `0700`、文件权限 `0600`；`.worktrees/` 命中 `.gitignore:23`。目录包含 `batches.json`、`runtime-openapi-summary.json`、`mysql-probe-summary.json`、浏览器截图、HAR、请求日志及 57 个 I route inventory 批次输出。`integrity.json` 列出其余 70 个文件的相对路径、字节数与 SHA-256；清单 SHA-256 为 `dfe7b0992c801655f0421c818ade216d98bf6703dcfcc4e84f2036000b297817`。
- 在干净 detached worktree `cf475fef4646b6e1782043351856507e04f8f1e4` 将受控 raw 恢复到校验器要求的 `evidence/T02/raw/`，恢复 70 个清单文件并逐个重算 SHA-256，差异 0。该 checkout 的原生 `.gitignore` 不忽略 `evidence/T02/raw/`；此次仅对验收命令设置位于 `.worktrees/mali63-t02/git-exclude` 的临时 `core.excludesFile`，`git check-ignore` 返回命中，未改 `.gitignore`，raw 未进入 Git 跟踪。原件仍只保留在 `.worktrees/mali63-t02/raw/`。
- 机器清单只包含实测到的 275 个 I handler/owner；API probe 与 browser probe 明确为 `BLOCKED`，没有 B/C assignment 或 batch，也没有把静态候选数写作实测分母。故 checker 应保持 fail-closed。

### 精确 verify

系统默认 `python3` 首次运行单测 11 项中 2 项失败：该解释器无法加载当前后端 route runtime，测试 fixture 得到 `missing.handler`。按 issue 授权在 `.worktrees/mali63-t02/.venv` 建私有 venv 并安装 `backend/requirements.txt`（pip 退出码 0）；Python `3.14.0`、FastAPI `0.162.0`、SQLAlchemy `2.1.8`、Pydantic `2.14.3`、Uvicorn `0.54.0`。在干净 checkout 中将该 venv 的 `bin` 放在 PATH 前端后，按原参数执行：

`python3 -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py' && python3 scripts/acceptance/check_evidence.py --task T02 && git diff --check`

单测：`Ran 11 tests in 5.494s — OK`，退出码 0。checker 退出码 1，输出 8 项阻断：`t02_api_probe_not_passed`、`t02_browser_probe_not_passed`、`t02_b_denominator_set_mismatch`、`t02_c_denominator_set_mismatch`、`t02_denominator_count_reconciliation_mismatch`、`t02_assignment_id_set_mismatch`、`t02_b_batch_set_mismatch`、`t02_c_batch_set_mismatch`；输出未含数据值。`&&` 因 checker 退出 1 短路，故 `git diff --check` 未在复合链执行；随后单独运行于同一干净 checkout，退出码 0、无输出。stderr 仅有既有 `backend/config.py:190` 未关闭 `project_state.json` 的 `ResourceWarning`，没有凭据值。

**下一步所需条件：**提供可安全创建/登录本轮五类合成身份的受控 bootstrap 方式，并使当前 checkout 的 HTTP OpenAPI 可由本地验收主体访问；随后重采登录后 B 控件及 C 项目链、补齐 B/C ≤5 ID 批次与原件，在干净 checkout 按同一哈希恢复/重采流程再跑精确 verify。当前没有 T02 PASS，也没有放行下游任务。


**本轮最终复核补记：** 当前 checkout 复跑时先因未将本地 Tesseract 的 `TESSDATA_PREFIX` 指向 `.../tessdata`，产生 5 条 `ocr_failed`；修正运行环境后再次运行 checker，截图 OCR 项通过，输出与干净 checkout 一致的 8 项 T02 阻断（退出码 1）。单测 11/11 通过；`git diff --check` 退出码 0。此次不更改 checker，也不将环境误配造成的临时 13 项输出作为最终结论。
