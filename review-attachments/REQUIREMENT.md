# REQUIREMENT：Web 端交付验收

- **Change ID**：`web-delivery-acceptance`
- **关联**：`.specs/web-delivery-acceptance/CHANGE.md`、`.specs/CONTEXT.md`
- **范围基线**：本 change 验收时实际挂载的 API 与实际可达的 Web 操作；以下清单为 2026-11-04 代码快照，执行前需重取分母并记录差异。
- **状态**：需求门待投票；本文件定义验收要求，不代表测试已执行或功能已通过。

## 用户故事

- **US-1**：作为项目负责人/管理员，我想逐项确认非微调接口的正常操作、拒绝与异常结果，以便判断后端能力和数据状态是否可信。
- **US-2**：作为项目参与者，我想逐项使用有权访问的页面操作并得到明确反馈，以便完成协作任务且知道失败原因。
- **US-3**：作为 Agent/运行时操作者，我想从创建复杂项目到配置、执行和查看结果走通真实路径，以便确认页面、接口、数据与日志能共同支撑交付。
- **US-4**：作为负责验收的管理员，我想看到全量覆盖、缺陷和复验的对应证据，以便不把局部成功误报为全量通过。

## 验收准则

以下 AC 中的“每项”表示**按清单的每一行单独执行一次**；每行实例都是一条独立 AC，不得用某一代表项代替其他项。响应、状态变化及日志须符合该操作现行契约；契约不存在或冲突时记录“待裁定/未通过”，不得自行猜测为通过。每项的验证方式是一次 HTTP 请求或一次页面操作；跨层证据按同一操作的关联标识核对。

### AC-1 · 全量接口分母（US-1、US-4）

- **Given** 本次验收的后端版本已固定。
- **When** 运行一次 OpenAPI 清单核对命令（见附录 A）。
- **Then** 每个实际挂载的非微调 `方法 + 路径` 都在接口清单中恰有一行，微调批次两项单列排除，新增或消失的操作有差异记录。
- **验证方式**：附录 A 的清单核对命令一次。

### AC-2 · 接口正常行为（US-1）

- **Given** 附录 A 中一个非微调接口操作及满足其权限和输入前置条件的隔离测试身份。
- **When** 对该行发起一次有效请求。
- **Then** 返回符合该操作契约的响应；读操作呈现可核对的当前数据，写操作呈现结果且对应持久状态一致；健康、流式、外部依赖及有意拒绝的操作按各自契约判定。该请求可关联到正常日志，且不泄露秘密数据。
- **验证方式**：该行的一次 HTTP 请求，核对响应、适用的数据库状态与同一请求日志。

### AC-3 · 接口拒绝与错误（US-1、US-4）

- **Given** 一个需要权限或校验输入的非微调接口操作，以及无权身份或无效输入。
- **When** 对该行发起一次拒绝场景请求。
- **Then** 返回契约规定的拒绝/校验反馈，未发生未经授权的数据变化；错误响应和日志不含凭据、token、密钥或非授权项目内容。
- **验证方式**：该行的一次拒绝场景 HTTP 请求；每种适用的拒绝条件各执行一行用例。

### AC-4 · 全量页面分母（US-2、US-4）

- **Given** 前端版本、身份和权限已固定。
- **When** 对附录 B 的页面/详情入口进行一次逐项清单核对。
- **Then** 所有实际可达页面上的按钮、表单、标签、菜单、链接及有意义的状态操作都各有一行验收用例；微调工厂及其操作单列排除，受权限限制的入口标出身份，不把原型页数当作实现页数。
- **验证方式**：附录 B 的逐页清单核对一次；每个可操作控件作为独立行记录。

### AC-5 · 页面正常操作（US-2）

- **Given** 附录 B 某个非微调页面操作，且用户有权执行。
- **When** 在浏览器执行该行所列的一次操作。
- **Then** 页面显示与操作一致的成功状态或结果；若触发接口，该调用的响应、适用的数据库状态及日志链路与页面反馈一致。
- **验证方式**：该行的一次浏览器操作，并核对同一操作的调用与证据。

### AC-6 · 页面受限与失败反馈（US-2）

- **Given** 某页面操作处于无权限、空数据或已知错误前置条件。
- **When** 在浏览器尝试该行的一次操作。
- **Then** 页面明确显示受限、空状态或失败原因；不出现错误的成功反馈，不发生未授权的数据变化，错误详情不泄露秘密或他人项目内容。
- **验证方式**：该行的一次浏览器操作；三种适用状态分别成行。

### AC-7 · 复杂项目自然路径（US-3）

- **Given** 隔离环境中有负责人、参与者与操作者的最小权限测试身份，以及可用的非微调运行时能力。
- **When** 按附录 C 的某一步执行一次真实页面操作。
- **Then** 该步骤出现可感知结果，并可映射到附录 A 的接口行、适用的持久状态和日志；完成全部步骤后可查看项目、任务、执行产物与状态。能力或外部依赖缺失须标阻塞，不能计通过。
- **验证方式**：附录 C 中该步骤的一次浏览器操作；流程按序逐步执行。

### AC-8 · 未串入流程的独立覆盖（US-4）

- **Given** 已有附录 A、B 的全量清单和附录 C 的步骤映射。
- **When** 核对一次覆盖矩阵。
- **Then** 每个非微调接口与页面操作均指向一个复杂项目步骤或独立用例，且有通过/失败/阻塞/未测之一的结果；无映射项和未测项不计通过。
- **验证方式**：覆盖矩阵完整性核对命令一次。

### AC-9 · 缺陷修复与复验（US-4）

- **Given** 某验收行的操作失败且有复现步骤与初次证据。
- **When** 在修复后重新执行该行的一次操作。
- **Then** 记录新响应、页面反馈、适用的数据状态和日志，并明确旧失败是否消失；未复现或缺少证据保持未通过/阻塞，不计通过。
- **验证方式**：该行的一次复验操作。

### AC-10 · 数据隔离与敏感信息（US-1、US-2、US-3）

- **Given** 使用隔离环境中的合成成员/项目数据和最小权限身份。
- **When** 执行一项涉及凭据、成员或项目数据的接口或页面操作。
- **Then** 数据只在授权范围内可见；错误响应、日志与保留证据均不暴露凭据、token、密钥，个人及业务内容只保留验收所需脱敏片段，测试数据不进入真实用户项目或第三方通道。
- **验证方式**：该项的一次操作并检查其响应、日志和证据。

### AC-11 · 异常输入与越权（US-1、US-2）

- **Given** 一个接收外部输入或项目标识的非微调操作。
- **When** 以无权身份或恶意/异常输入执行一次该行操作。
- **Then** 请求按契约被拒绝或安全处理，不修改他人项目，不返回敏感数据；页面若参与该操作须显示失败反馈。
- **验证方式**：该行的一次请求或页面操作；越权与异常输入分别成行。

## 范围切分

### v1（本次必做）

- 全部实际挂载的非微调接口及其正常、适用的拒绝/异常路径；核对响应、适用的数据变化和日志。
- 全部实际可达的非微调页面及其每个可操作控件；核对页面反馈、调用、适用的数据变化和日志。
- 一个复杂项目的创建、配置成员/Agent/编排、任务处理、执行、结果与告警/审计查看；逐步映射清单，未纳入路径的接口与页面操作仍独立验收。
- 缺陷复现、范围内修复和复验；最终报告给出分母、通过/失败/阻塞/未测/排除及证据。

### v2（下一轮议题）

- 验收证据自动汇总与报表效率增强；不包含 v1 的任何接口、页面或复杂项目步骤。登记为后续议题 `web-acceptance-report-automation`。

### out（永久不作为本 change 验收通过项）

- 微调工厂页面、微调批次 GET/POST 及复杂项目中的微调步骤；不计入本次覆盖分母。
- 仅有原型、已裁撤或尚未实现的功能，及视觉重做、像素级优化；不以这些内容替代当前功能验收。
- 仅凭历史自动化通过或单一复杂项目走通即宣称“全部接口/页面通过”。

## 非功能性需求

- **性能**：本 change 无新增量化性能目标；遇到超时按现行接口契约与基线记录失败或阻塞，不臆定阈值。
- **可访问性**：本 change 无新增等级目标；可操作控件的实际可达性与反馈计入页面清单。
- **安全/隐私**：隔离环境、最小权限、合成数据；验证越权、恶意输入与敏感信息不外泄；凭据/token/密钥禁止进入工件、截图、日志，成员与项目内容仅留脱敏片段。
- **兼容性**：以当前产品声明支持的浏览器/运行环境为准；若无明确清单，记录实际环境，不宣称跨浏览器通过。
- **可观测性**：每项适用操作有可关联的请求、响应、状态和日志证据；允许按契约无数据库写入，错误必须有可定位但不泄密的反馈。
- **供应链**：对本次实际使用的依赖风险给出检查结果和处理状态；无证据不得写“安全通过”。

## 依赖与假设

- 以 `.specs/web-delivery-acceptance/CHANGE.md` 的 G1 4/4 修订版为边界；当前源码快照只用于确定清单起点，执行前应核对运行版本和实际可达性。
- 验收需隔离环境、最小权限身份、可访问的数据库、日志和浏览器；外部运行时或第三方能力不可用时如实标阻塞。
- API 契约、权限及页面操作的真实预期需在后续设计/任务阶段逐行补充；不能把未知契约写成“应成功”。

## 覆盖矩阵

清单字段：`范围 ID → 操作 → 身份/前置条件 → 预期反馈 → 适用数据状态 → 日志/证据 → 复杂项目步骤或独立用例 → 结果`。后续 TEST 用本节逐行建用例，不得缩减分母。附录 A 是当前运行时接口分母；附录 B 是页面入口分母，**每个入口的全部可操作控件须继续展开为行**；附录 C 给出复杂项目步骤映射。清单未展开和未测均不算通过。

### 附录 A · 非微调接口操作清单

来源：`DATABASE_URL=sqlite://` 下读取 `backend/main.py` 的 `app.openapi()`；按每个 HTTP 方法与路径计一行。此快照只证明挂载，不证明可访问或通过。`GET/POST /api/decision-models/finetune/batches` 排除。各行默认映射 AC-2；权限/输入适用时另映射 AC-3、AC-11；是否属于复杂项目步骤按附录 C 在执行时标注，其余为独立用例。

当前快照：277 个操作；排除 2 个微调批次操作；v1 分母 275 个操作。

| ID | 方法与路径 |
|---|---|
| I-001 | `DELETE /api/agents/knowledge-sources/{source_id}/tags/{tag_id}` |
| I-002 | `DELETE /api/agents/knowledge/tags/{tag_id}` |
| I-003 | `DELETE /api/agents/{agent_id}` |
| I-004 | `DELETE /api/agents/{agent_id}/channels/{channel_id}` |
| I-005 | `DELETE /api/agents/{agent_id}/knowledge-sources/{source_id}` |
| I-006 | `DELETE /api/agents/{agent_id}/memory/{memory_id}` |
| I-007 | `DELETE /api/agents/{agent_id}/scheduled-tasks/{task_id}` |
| I-008 | `DELETE /api/agents/{agent_id}/tools/{tool_id}` |
| I-009 | `DELETE /api/assembly/unbind/{binding_id}` |
| I-010 | `DELETE /api/auth/sessions/{session_id}` |
| I-011 | `DELETE /api/auth/tokens/{token_id}` |
| I-012 | `DELETE /api/auth/users/{user_id}` |
| I-013 | `DELETE /api/automations/{auto_id}/triggers/{trigger_id}` |
| I-014 | `DELETE /api/domains/{domain_id}` |
| I-015 | `DELETE /api/orchestration/{instance_id}` |
| I-016 | `DELETE /api/projects/{project_id}` |
| I-017 | `DELETE /api/roles/custom/{role_id}` |
| I-018 | `DELETE /api/roles/{role_id}` |
| I-019 | `DELETE /api/rsi/surfaces/{surface_id}` |
| I-020 | `DELETE /api/squads/{ref}/members/{member_kind}/{member_id}` |
| I-021 | `DELETE /api/teams/{ref}/members/{user_id}` |
| I-022 | `DELETE /api/tools/{tool_id}` |
| I-023 | `DELETE /api/workflows/{workflow_id}` |
| I-024 | `GET /api/a2a/agents/{agent_id}/card` |
| I-025 | `GET /api/admin/file-names` |
| I-026 | `GET /api/admin/files` |
| I-027 | `GET /api/admin/files/{path}` |
| I-028 | `GET /api/admin/projects` |
| I-029 | `GET /api/admin/security-config` |
| I-030 | `GET /api/admin/workflow` |
| I-031 | `GET /api/agents` |
| I-032 | `GET /api/agents/knowledge/tags` |
| I-033 | `GET /api/agents/{agent_id}` |
| I-034 | `GET /api/agents/{agent_id}/channels` |
| I-035 | `GET /api/agents/{agent_id}/knowledge-sources` |
| I-036 | `GET /api/agents/{agent_id}/knowledge-sources/{source_id}/status` |
| I-037 | `GET /api/agents/{agent_id}/memory` |
| I-038 | `GET /api/agents/{agent_id}/memory/channels` |
| I-039 | `GET /api/agents/{agent_id}/scheduled-tasks` |
| I-040 | `GET /api/agents/{agent_id}/tools` |
| I-041 | `GET /api/alerts` |
| I-042 | `GET /api/alerts/count` |
| I-043 | `GET /api/approvals` |
| I-044 | `GET /api/assembly/list` |
| I-045 | `GET /api/audit` |
| I-046 | `GET /api/audit/actions` |
| I-047 | `GET /api/audit/stats` |
| I-048 | `GET /api/auth/deploy-info` |
| I-049 | `GET /api/auth/list` |
| I-050 | `GET /api/auth/me` |
| I-051 | `GET /api/auth/permissions` |
| I-052 | `GET /api/auth/sessions` |
| I-053 | `GET /api/auth/tokens` |
| I-054 | `GET /api/auth/users` |
| I-055 | `GET /api/auth/users/{user_id}/permissions` |
| I-056 | `GET /api/auth/users/{user_id}/projects` |
| I-057 | `GET /api/automations` |
| I-058 | `GET /api/automations/{auto_id}` |
| I-059 | `GET /api/automations/{auto_id}/deliveries` |
| I-060 | `GET /api/automations/{auto_id}/rule-versions` |
| I-061 | `GET /api/automations/{auto_id}/runs` |
| I-062 | `GET /api/automations/{auto_id}/triggers/preview` |
| I-063 | `GET /api/changes` |
| I-064 | `GET /api/changes/{change_id}` |
| I-065 | `GET /api/changes/{change_id}/{artifact}` |
| I-066 | `GET /api/channels/{channel_type}/oauth/poll` |
| I-067 | `GET /api/chat/conversations` |
| I-068 | `GET /api/chat/{conversation_id}/messages` |
| I-069 | `GET /api/control-plane/cluster` |
| I-070 | `GET /api/control-plane/probes` |
| I-071 | `GET /api/control-plane/queue` |
| I-072 | `GET /api/control-plane/reconcile` |
| I-073 | `GET /api/decision-models` |
| I-074 | `GET /api/decision-models/advisor` |
| I-075 | `GET /api/domains` |
| I-076 | `GET /api/domains/{domain_id}/attribution-policy` |
| I-077 | `GET /api/domains/{domain_id}/capabilities` |
| I-078 | `GET /api/domains/{domain_id}/queue-count` |
| I-079 | `GET /api/domains/{domain_id}/queue-monitor` |
| I-080 | `GET /api/gateway/domains-capabilities` |
| I-081 | `GET /api/git/safety` |
| I-082 | `GET /api/health` |
| I-083 | `GET /api/inbox` |
| I-084 | `GET /api/inbox/count` |
| I-085 | `GET /api/metrics/agent/{agent_id}` |
| I-086 | `GET /api/metrics/entity-breakdown` |
| I-087 | `GET /api/metrics/entity/{entity_type}/{entity_id}/breakdown` |
| I-088 | `GET /api/metrics/global` |
| I-089 | `GET /api/metrics/host` |
| I-090 | `GET /api/metrics/live` |
| I-091 | `GET /api/metrics/orchestration/queue/depth` |
| I-092 | `GET /api/metrics/orchestration/{instance_id}` |
| I-093 | `GET /api/metrics/orchestration/{instance_id}/trace` |
| I-094 | `GET /api/metrics/orchestration/{instance_id}/trace/{span_id}` |
| I-095 | `GET /api/metrics/project/{project_id}/breakdown` |
| I-096 | `GET /api/metrics/rankings` |
| I-097 | `GET /api/metrics/sessions` |
| I-098 | `GET /api/metrics/{entity_type}/{entity_id}` |
| I-099 | `GET /api/orchestration` |
| I-100 | `GET /api/orchestration/migrate-check` |
| I-101 | `GET /api/orchestration/queue/list` |
| I-102 | `GET /api/orchestration/templates` |
| I-103 | `GET /api/orchestration/{instance_id}` |
| I-104 | `GET /api/orchestration/{instance_id}/md` |
| I-105 | `GET /api/orchestration/{instance_id}/yaml` |
| I-106 | `GET /api/ping` |
| I-107 | `GET /api/projects` |
| I-108 | `GET /api/projects/{project_id}` |
| I-109 | `GET /api/roles` |
| I-110 | `GET /api/roles/custom` |
| I-111 | `GET /api/roles/templates` |
| I-112 | `GET /api/rsi/breakers` |
| I-113 | `GET /api/rsi/golden-sets` |
| I-114 | `GET /api/rsi/memories` |
| I-115 | `GET /api/rsi/memories/decay` |
| I-116 | `GET /api/rsi/proposals` |
| I-117 | `GET /api/rsi/reviews` |
| I-118 | `GET /api/rsi/surfaces` |
| I-119 | `GET /api/rsi/switches` |
| I-120 | `GET /api/runtime/execution-contract` |
| I-121 | `GET /api/runtime/sessions` |
| I-122 | `GET /api/runtime/sessions/{session_id}` |
| I-123 | `GET /api/runtime/stats` |
| I-124 | `GET /api/runtime/stream` |
| I-125 | `GET /api/runtime/summary` |
| I-126 | `GET /api/runtimes` |
| I-127 | `GET /api/search` |
| I-128 | `GET /api/squads` |
| I-129 | `GET /api/squads/{ref}` |
| I-130 | `GET /api/tasks` |
| I-131 | `GET /api/tasks/{task_id}` |
| I-132 | `GET /api/tasks/{task_id}/runs` |
| I-133 | `GET /api/teams` |
| I-134 | `GET /api/teams/{ref}` |
| I-135 | `GET /api/teams/{ref}/assets` |
| I-136 | `GET /api/token-usage` |
| I-137 | `GET /api/tools` |
| I-138 | `GET /api/tools/{tool_id}` |
| I-139 | `GET /api/tools/{tool_id}/demo` |
| I-140 | `GET /api/watch` |
| I-141 | `GET /api/webhooks/automations/{token}` |
| I-142 | `GET /api/workflows` |
| I-143 | `GET /api/workflows/{workflow_id}` |
| I-144 | `GET /api/workflows/{workflow_id}/agents` |
| I-145 | `POST /api/admin/projects/switch` |
| I-146 | `POST /api/agents` |
| I-147 | `POST /api/agents/knowledge-sources/{source_id}/tags` |
| I-148 | `POST /api/agents/knowledge/tags` |
| I-149 | `POST /api/agents/{agent_id}/approval-request` |
| I-150 | `POST /api/agents/{agent_id}/channels` |
| I-151 | `POST /api/agents/{agent_id}/channels/{channel_id}/test` |
| I-152 | `POST /api/agents/{agent_id}/chat` |
| I-153 | `POST /api/agents/{agent_id}/knowledge-sources` |
| I-154 | `POST /api/agents/{agent_id}/knowledge-sources/upload` |
| I-155 | `POST /api/agents/{agent_id}/knowledge-sources/{source_id}/test` |
| I-156 | `POST /api/agents/{agent_id}/load-memory` |
| I-157 | `POST /api/agents/{agent_id}/memory` |
| I-158 | `POST /api/agents/{agent_id}/memory/search` |
| I-159 | `POST /api/agents/{agent_id}/run` |
| I-160 | `POST /api/agents/{agent_id}/scheduled-tasks` |
| I-161 | `POST /api/agents/{agent_id}/stop` |
| I-162 | `POST /api/agents/{agent_id}/tools` |
| I-163 | `POST /api/alerts/acknowledge-all` |
| I-164 | `POST /api/alerts/{alert_id}/acknowledge` |
| I-165 | `POST /api/approvals/{approval_id}/respond` |
| I-166 | `POST /api/assembly/bind` |
| I-167 | `POST /api/auth/login` |
| I-168 | `POST /api/auth/logout` |
| I-169 | `POST /api/auth/password` |
| I-170 | `POST /api/auth/tokens` |
| I-171 | `POST /api/auth/users` |
| I-172 | `POST /api/automations` |
| I-173 | `POST /api/automations/{auto_id}/archive` |
| I-174 | `POST /api/automations/{auto_id}/breaker` |
| I-175 | `POST /api/automations/{auto_id}/pause` |
| I-176 | `POST /api/automations/{auto_id}/resume` |
| I-177 | `POST /api/automations/{auto_id}/triggers` |
| I-178 | `POST /api/automations/{auto_id}/triggers/{trigger_id}/invoke` |
| I-179 | `POST /api/automations/{auto_id}/triggers/{trigger_id}/rotate` |
| I-180 | `POST /api/automations/{auto_id}/triggers/{trigger_id}/toggle` |
| I-181 | `POST /api/channels/{channel_type}/callback/{webhook_uuid}` |
| I-182 | `POST /api/channels/{channel_type}/oauth/start` |
| I-183 | `POST /api/chat/conversations` |
| I-184 | `POST /api/control-plane/agent/{agent_id}/pause` |
| I-185 | `POST /api/control-plane/agent/{agent_id}/reschedule` |
| I-186 | `POST /api/control-plane/agent/{agent_id}/restart` |
| I-187 | `POST /api/daemon/report` |
| I-188 | `POST /api/decision-models` |
| I-189 | `POST /api/decision-models/{model_id}/bindings` |
| I-190 | `POST /api/decision-models/{model_id}/reprobe` |
| I-191 | `POST /api/decision-models/{model_id}/toggle` |
| I-192 | `POST /api/domains` |
| I-193 | `POST /api/domains/{domain_id}/route` |
| I-194 | `POST /api/domains/{domain_id}/scale` |
| I-195 | `POST /api/gateway/route` |
| I-196 | `POST /api/inbox/archive-read` |
| I-197 | `POST /api/inbox/read-all` |
| I-198 | `POST /api/inbox/{inbox_id}/archive` |
| I-199 | `POST /api/inbox/{inbox_id}/read` |
| I-200 | `POST /api/metrics/record` |
| I-201 | `POST /api/orchestration/apply` |
| I-202 | `POST /api/orchestration/templates` |
| I-203 | `POST /api/orchestration/templates/{template_id}/deploy` |
| I-204 | `POST /api/orchestration/validate` |
| I-205 | `POST /api/projects` |
| I-206 | `POST /api/projects/upload-legacy` |
| I-207 | `POST /api/projects/{project_id}/execute` |
| I-208 | `POST /api/projects/{project_id}/parse` |
| I-209 | `POST /api/projects/{project_id}/stop` |
| I-210 | `POST /api/roles` |
| I-211 | `POST /api/roles/custom` |
| I-212 | `POST /api/rsi/breakers/{name}/reset` |
| I-213 | `POST /api/rsi/breakers/{name}/trip` |
| I-214 | `POST /api/rsi/golden-sets` |
| I-215 | `POST /api/rsi/golden-sets/{golden_set_id}/freeze` |
| I-216 | `POST /api/rsi/l0/extract` |
| I-217 | `POST /api/rsi/memories` |
| I-218 | `POST /api/rsi/memories/quarantine` |
| I-219 | `POST /api/rsi/proposals` |
| I-220 | `POST /api/rsi/proposals/{proposal_id}/probe` |
| I-221 | `POST /api/rsi/proposals/{proposal_id}/publish` |
| I-222 | `POST /api/rsi/proposals/{proposal_id}/shadow` |
| I-223 | `POST /api/rsi/proposals/{proposal_id}/shadow/run` |
| I-224 | `POST /api/rsi/proposals/{proposal_id}/signoff` |
| I-225 | `POST /api/rsi/surfaces` |
| I-226 | `POST /api/rsi/switches/{category}` |
| I-227 | `POST /api/runtime/execution-contract/validate` |
| I-228 | `POST /api/runtime/sessions/{session_id}/retry` |
| I-229 | `POST /api/squads` |
| I-230 | `POST /api/squads/{ref}/archive` |
| I-231 | `POST /api/squads/{ref}/assign` |
| I-232 | `POST /api/squads/{ref}/members` |
| I-233 | `POST /api/tasks` |
| I-234 | `POST /api/tasks/{task_id}/assign` |
| I-235 | `POST /api/tasks/{task_id}/comment` |
| I-236 | `POST /api/tasks/{task_id}/runs` |
| I-237 | `POST /api/tasks/{task_id}/status` |
| I-238 | `POST /api/tasks/{task_id}/subscribe` |
| I-239 | `POST /api/tasks/{task_id}/triage` |
| I-240 | `POST /api/tasks/{task_id}/unsubscribe` |
| I-241 | `POST /api/teams` |
| I-242 | `POST /api/teams/{ref}/assets/{kind}/{asset_id}/claim` |
| I-243 | `POST /api/teams/{ref}/assets/{kind}/{asset_id}/release` |
| I-244 | `POST /api/teams/{ref}/members` |
| I-245 | `POST /api/teams/{ref}/status` |
| I-246 | `POST /api/teams/{ref}/transfer-owner` |
| I-247 | `POST /api/tools` |
| I-248 | `POST /api/tools/{tool_id}/disable` |
| I-249 | `POST /api/webhooks/automations/{token}` |
| I-250 | `POST /api/workflows` |
| I-251 | `POST /api/workflows/{workflow_id}/publish` |
| I-252 | `PUT /api/admin/file-names` |
| I-253 | `PUT /api/admin/files/{path}` |
| I-254 | `PUT /api/admin/security-config` |
| I-255 | `PUT /api/admin/workflow` |
| I-256 | `PUT /api/agents/knowledge/tags/{tag_id}` |
| I-257 | `PUT /api/agents/{agent_id}` |
| I-258 | `PUT /api/agents/{agent_id}/channels/{channel_id}` |
| I-259 | `PUT /api/agents/{agent_id}/knowledge-sources/{source_id}` |
| I-260 | `PUT /api/agents/{agent_id}/scheduled-tasks/{task_id}` |
| I-261 | `PUT /api/auth/users/{user_id}` |
| I-262 | `PUT /api/automations/{auto_id}` |
| I-263 | `PUT /api/changes/{change_id}/{artifact}` |
| I-264 | `PUT /api/control-plane/schedule` |
| I-265 | `PUT /api/domains/{domain_id}` |
| I-266 | `PUT /api/domains/{domain_id}/attribution-policy` |
| I-267 | `PUT /api/projects/{project_id}` |
| I-268 | `PUT /api/roles/custom/{role_id}` |
| I-269 | `PUT /api/roles/{role_id}` |
| I-270 | `PUT /api/rsi/surfaces/{surface_id}` |
| I-271 | `PUT /api/runtimes/{runtime_id}/visibility` |
| I-272 | `PUT /api/tasks/{task_id}` |
| I-273 | `PUT /api/tools/{tool_id}` |
| I-274 | `PUT /api/tools/{tool_id}/content` |
| I-275 | `PUT /api/workflows/{workflow_id}` |

### 附录 B · Web 页面入口与操作清单

来源：`frontend/src/App.tsx` 的视图分发与详情条件。每行是入口分母，页面内部按钮、表单、标签、菜单、链接及状态操作在执行清单中逐控件展开；本次禁止只抽样“主要功能”。登录、强制改密、顶栏个人入口、导航与权限空态也计入。入口受限时验收对应的拒绝反馈。若代码或权限使入口不可达，记录原因和差异，不伪称已测。

| ID | 页面组 | 入口/详情 | 复杂项目步骤或独立用例 |
|---|---|---|---|
| P-01 | 身份 | 登录 | 前置 |
| P-02 | 身份 | 强制改密 | 前置 |
| P-03 | 身份 | 个人中心 | 独立用例 |
| P-04 | 身份 | 顶栏、导航、权限空态 | 独立用例，三者逐控件拆行 |
| P-05 | 构建 | 工具库 | C3 或独立用例 |
| P-06 | 构建 | 工具详情 | C3 或独立用例 |
| P-07 | 构建 | 工作流列表 | C3 或独立用例 |
| P-08 | 构建 | 工作流创建 | C3 或独立用例 |
| P-09 | 构建 | 工作流详情 | C3 或独立用例 |
| P-10 | 构建 | 角色市场 | C3 或独立用例 |
| P-11 | 构建 | 角色详情 | C3 或独立用例 |
| P-12 | 构建 | Agent 创建/列表 | C3 或独立用例 |
| P-13 | 构建 | Agent 详情 | C3 或独立用例 |
| P-14 | 构建 | 阶段模型配置 | C3 或独立用例 |
| P-15 | 构建 | 决策模型目录 | 独立用例 |
| P-16 | 运行 | 编排列表 | C3 或独立用例 |
| P-17 | 运行 | 编排新建/编辑 | C3 或独立用例，二者逐操作拆行 |
| P-18 | 运行 | 编排文档 | C3 或独立用例 |
| P-19 | 运行 | Agent 管控 | C5 或独立用例 |
| P-20 | 运行 | 运行时 | C5 或独立用例 |
| P-21 | 运行 | 回放 | C5 或独立用例 |
| P-22 | 运行 | 自动化 | C5 或独立用例 |
| P-23 | 运行 | 执行隔离 | C5 或独立用例 |
| P-24 | 运行 | 对外集成 | 独立用例 |
| P-25 | 运行 | 环境参谋 | 独立用例 |
| P-26 | 协作 | 项目列表 | C1 或独立用例 |
| P-27 | 协作 | 项目详情 | C1/C2/C6 或独立用例 |
| P-28 | 协作 | 任务 | C4 或独立用例 |
| P-29 | 协作 | 收件箱 | C4 或独立用例 |
| P-30 | 协作 | 团队与小队 | C2 或独立用例 |
| P-31 | 协作 | 对话中心 | C4 或独立用例 |
| P-32 | 知识 | 知识库 | C3 或独立用例 |
| P-33 | 知识 | 记忆中心 | C3 或独立用例 |
| P-34 | 观测 | 监控 | C6 或独立用例 |
| P-35 | 观测 | 告警 | C6 或独立用例 |
| P-36 | 治理 | 用户管理 | C2 或独立用例 |
| P-37 | 治理 | 审计日志 | C6 或独立用例 |
| X-01 | 排除 | 微调工厂及批次列表/创建 | out，不计分母 |

### 附录 C · 复杂项目步骤映射

| 步骤 | 角色与一次操作 | 页面入口 | 关联接口类别 | 外部可感知结果 |
|---|---|---|---|---|
| C1 | 负责人创建项目 | 项目列表/详情 | projects | 新项目可在列表与详情查看 |
| C2 | 负责人配置成员与权限 | 项目详情、用户/团队与小队 | projects、auth/roles、teams | 授权成员可进入，未授权者受限 |
| C3 | 操作者配置 Agent、工具和工作流/编排 | Agent、工具库、工作流、编排 | agents、tools、workflows、orchestration | 配置可查看和再打开 |
| C4 | 参与者处理任务与协作 | 任务、收件箱、对话中心 | tasks、inbox、chat | 任务状态及消息反馈可见 |
| C5 | 操作者执行并查看运行 | 运行时、Agent 管控、自动化/回放 | runtime、execution、agents、automations | 执行状态与产物可见；失败有原因 |
| C6 | 负责人核对结果和治理证据 | 项目详情、监控、告警、审计 | projects、metrics、alerts、audit | 项目结果、告警及审计可对应 |

上述“类别”是映射入口，不代表该类别下全部操作已被 C1–C6 覆盖。每个未实际调用的接口操作及未点击的页面操作必须转入独立用例。

## 自检与门禁

- [x] 每条 AC 为 Given/When/Then；量词“每项”按矩阵逐行实例化。
- [x] 每条 AC 可由一次命令/一次操作验证，附带同一操作的跨层证据核对。
- [x] `.specs/CONTEXT.md` 新增本 change 术语、决策与默认行为。
- [x] v1/v2/out 都有内容，非功能性需求显式列出。
- [ ] 需求门四位专家投票与裁决：待回帖，未通过前不进入下一阶段。
