# TASK.md — frozen work breakdown

All tasks belong to project 9. The coordinator owns these planning files exclusively: `REQUIREMENT.md`, `DESIGN.md`, `TASK.md`, `API_CONTRACT.md`. Child tasks must not edit them. Shared DB resource alias: `app_sqlite`; frontend and backend integrate only through frozen API contract.

| Wave | Work | Owner | Exact write boundary | Dependencies | Verify |
|---|---|---|---|---|---|
| 1 | FastAPI data/auth/authorization/audit/API and real multi-role `/api/ask`; document backend behavior | Agent 17 | `backend/**`, `docs/backend-api.md` | none | backend tests, OpenAPI, role/summary call evidence |
| 1 | React/Vite 4A interface against API contract; build | Agent 8 | `frontend/**` | none | npm build, UI states and API calls |
| 1 | Test plan and independent AC test harness preparation | Agent 5 | `tests/**`, `TEST.md` | none | test inventory maps to AC; do not execute integration until both implementations exist |
| 2 | Integrated test, fix own tests or create bounded repair task, persistent hosting, browser and real `/api/ask` acceptance; review evidence | Agent 5 | `tests/**`, `TEST.md`, `ACCEPTANCE.md` | backend task ID + frontend task ID | pytest, browser E2E, runtime probe, real `/api/ask` |

## R19 门禁记录（2026-12-10）

### G2 方案门：待真实专家记录
FastAPI/React-Vite/SQLite 同源部署边界明确；API v1 已冻结。实现陷阱：密码库与 Python 版本兼容性须由后端实际锁定依赖验证；SQLite 最后管理员并发保护须在事务内实现并测试；SameSite cookie 仍需 Origin/CSRF 校验；真实推理超时只能返回 503，不得回退答案。任务规模 5 项，按小项目估计 1–3 天。接口错误码和失败路径均可验证。

### Task 门：待真实角色投票
当前可见场景为空且授权 MCP 服务器列表为空，尚未取得技能要求的角色投票；不得将此处的范围判断冒充投票。WS-50 涉及核心认证/授权模块并跨多个文件，按人工执行；WS-51/52/53 的 auto 决定同样等待真实投票。WS-53 依赖实际任务 ID 50、51。子任务均不得修改四份总控文档。

## XML 门禁任务块（平台 ID 与块 ID 一致）

<task id="50" name="4A 后端：数据、认证授权、审计与 API">
  <platform_task_id>50</platform_task_id><owner>Agent 17</owner>
  <read_files><file>API_CONTRACT.md</file><file>REQUIREMENT.md</file></read_files>
  <write_files><file>backend/**</file><file>docs/backend-api.md</file></write_files>
  <action>实现契约要求的 FastAPI 数据、登录登出、服务端权限、账号管理、审计和真实多角色 /api/ask；补齐运行健康路由并使用项目唯一 Cookie 名。</action>
  <verify>后端测试；OpenAPI 路由/模式检查；真实 /api/ask 角色及汇总回执；健康路由 200。</verify>
  <done>业务、失败路径、健康路由和真实推理验收均有可核验证据。</done>
  <depends_on />
  <shared_resources><resource alias="app_sqlite" access="write" /></shared_resources>
  <auto>false</auto>
  <gate_status>pending_real_role_votes</gate_status>
</task>

<task id="51" name="4A 前端：React/Vite 管理界面与构建">
  <platform_task_id>51</platform_task_id><owner>Agent 8</owner>
  <read_files><file>API_CONTRACT.md</file></read_files><write_files><file>frontend/**</file></write_files>
  <action>实现契约界面并完成构建。</action><verify>npm build；契约联调与 UI 状态核验。</verify>
  <done>构建及契约联调通过并留存证据。</done><depends_on />
  <shared_resources /><auto>false</auto><gate_status>pending_real_role_votes</gate_status>
</task>

<task id="52" name="4A 测试准备：AC 测试矩阵与浏览器验收脚本">
  <platform_task_id>52</platform_task_id><owner>Agent 5</owner>
  <read_files><file>REQUIREMENT.md</file><file>API_CONTRACT.md</file></read_files>
  <write_files><file>tests/**</file><file>TEST.md</file></write_files>
  <action>准备 AC 测试矩阵和验收脚本，不声称集成执行。</action><verify>AC 映射、脚本语法和边界检查。</verify>
  <done>测试准备有文件及评审证据。</done><depends_on /><shared_resources />
  <auto>false</auto><gate_status>pending_real_role_votes</gate_status>
</task>

<task id="53" name="4A 集成：测试、持久托管与验收">
  <platform_task_id>53</platform_task_id><owner>Agent 5</owner>
  <read_files><file>backend/**</file><file>frontend/**</file><file>REQUIREMENT.md</file><file>DESIGN.md</file><file>API_CONTRACT.md</file><file>TEST.md</file></read_files>
  <write_files><file>tests/**</file><file>ACCEPTANCE.md</file></write_files>
  <action>执行集成测试、真实浏览器 E2E、持久托管及真实 /api/ask 验收。</action>
  <verify>pytest；浏览器 E2E；project_runtime probe；真实 /api/ask；4A AC 独立复核。</verify>
  <done>所有验收项通过并提供真实证据。</done>
  <depends_on><task_id>50</task_id><task_id>51</task_id></depends_on>
  <shared_resources><resource alias="app_sqlite" access="read" /></shared_resources>
  <auto>false</auto><gate_status>pending_real_role_votes</gate_status>
</task>
完成标准：契约规定的登录/登出、服务端权限、账号、审计、统一失败语义，以及真实逐角色推理和独立汇总；不得 mock 或预置回答；仅提交真实运行证据。

旧 YAML 任务摘要已移除；有效门禁资料以本文件前述、按实际平台任务 ID 对齐的 XML `<task>` 块为准。在取得规定的真实角色投票前，不记录 `auto: true`。

G3 与测试门尚未通过：须基于实际代码、差异/文件清单和测试回执审查后记录；本记录不伪造历史提交或投票。无任务在缺少真实验收证据时标记 done。
