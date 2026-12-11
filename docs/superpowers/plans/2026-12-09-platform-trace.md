# 平台完整调用链实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现真实、可去重且受权限限制的项目/任务/Agent/模型/工具调用链及消耗监控。

**Architecture:** 在现有 SessionMetric 和 TraceSpan 上增加业务上下文，统一服务写入。异步运行持久保存上下文；HTTP记录不计作模型用量。以MySQL为真值，React展示聚合、分页和链路时间线。

**Tech Stack:** FastAPI、SQLAlchemy、MySQL、React、TypeScript、Vitest、unittest。

**Spec:** `docs/superpowers/specs/2026-12-09-platform-trace-design.md`（用户已确认）

## Global Constraints

- 只存结构、公开摘要、脱敏错误；不存凭据、请求头、环境、隐藏推理或完整工具输出。
- trace元数据默认保留30天，可配置；不删除原会话与任务证据。
- 缺失数据NULL；已报告0保留0；不推测历史模型、父子链或工具Token。
- 统一source_key幂等；运行总量与其逐调用不能重复计费。
- 所有读取、total与聚合均执行同样的workspace/项目/会话/owner权限。
- 原工作区已有大量未提交修改，保留全部；不提交无关改动，不改交付项目源码。

## Review Focus

- 重复或迟到回执不得增加用量/改写已终结执行身份（任务1、3）。
- 群成员退出、项目移动或撤权后不得经旧trace看到原节点（任务4）。
- 并行/交接不是严格树时保留links，不猜parent（任务2）。
- 无usage、0usage与仅总量回执必须能区分（任务1、3、5）。
- 清理trace不能影响业务记录，且数据库批量清理有界（任务6）。

### Task 1: 上下文、幂等指标与Span写入

Files: `backend/models/metrics.py`, `backend/models/orchestration.py`, `backend/services/observability.py`（新）, `backend/migrations.py`, `backend/tests/test_observability_context.py`（新）。

Interfaces: `TraceContext`不可变dataclass，包含workspace/project/task/run/conversation/group/agent/runtime/trace/parent身份；`record_call(db, *, context, source_key, kind, name, status, duration_ms, usage=None, model_name=None, error_code=None) -> dict`，返回span_id/metric_id/idempotent。`bind_context(context)`、`current_context()`用ContextVar，异步任务需显式serialize。

- [x] 写测试：重复source_key只有一份Span/指标；冲突context拒绝；NULL/0区分；tool不伪造Token。
- [x] 隔离MySQL运行并确认先失败。
- [x] 扩展兼容字段/唯一索引，迁移217；实现同事务写入、稳定来源及上下文序列化；旧记录event_kind=legacy。
- [x] 跑新测试及既有test_observability/metrics_owner_isolation，确认权限和旧读取兼容。

### Task 2: 单聊/群聊与平台动作产生端

Files: `backend/services/chat_service.py`, `group_run_worker.py`, `group_openai_responses.py`, `agent_chat_tools.py`, `group_action_tools.py`, `runtime_tracer.py`, `backend/main.py`, `backend/models/chat_run.py`, `backend/tests/test_observability_chat.py`（新）。

Interfaces: 从ChatRun持久上下文恢复bind_context；模型usage与响应model传record_call；工具dispatch以稳定run+turn+callid建source_key；派发动作将当前上下文传入任务运行创建，不接受客户端自报权限身份。

- [ ] 写测试：单聊/群聊真实上下文关联；两次工具同名不同callid各一条；重放同callid不重复；并发context不串话。
- [ ] 先红后绿接入上述产生端；补充触发消息/父节点/links持久字段。
- [ ] HTTP中间件改记http span，不创建SessionMetric，测试POST chat不制造auto-traced模型记录。
- [ ] 模型缺失显示unknown来源，不能用配置占位符或hash冒充真实model。

### Task 3: 执行器回执与项目推理

Files: `backend/services/executor_queue.py`, `collab_service.py`, `local_project_runtime.py`, `routes/local_project_runtime_api.py`, `models/collab.py`, `backend/tests/test_observability_executor.py`（新）。

Interfaces: 入队持久化TraceContext；claim返回服务器验证的上下文；`record_run_usage(db, run, item)`只在真实usage存在时记录run总量，唯一source_key=executor-run:<run_id>；已具完整子调用时总量标汇总不计费。

- [ ] 写重复complete/跨executor拒绝/无usage/0usage/失败usage/缓存/实际model测试，先红后绿。
- [ ] 在现有租约/围栏验证后同事务写入；继承不可变项目快照，不能用任务改派后新项目覆盖历史。
- [ ] 项目推理为每请求生成trace及实际模型调用span，不保存prompt正文；只有实际回执可入账。
- [ ] 回归test_executor_events、runtime_usage、local_project_runtime。

### Task 4: 查询、聚合与权限

Files: `backend/routes/observability_api.py`（新）, `backend/services/observability_queries.py`（新）, `backend/routes/metrics_api.py`, `backend/main.py`, `backend/tests/test_observability_access.py`（新）。

Interfaces: GET `/api/observability/traces`返回items/total/limit/offset；GET `/api/observability/traces/{trace_id}`返回已授权nodes/links/coverage；metrics维度聚合使用单一可计费记录集合。

- [ ] 测试workspace/项目/群成员撤权、计数不泄漏、同名Agent分开、稳定分页、父子与run汇总不重复。
- [ ] 实现源对象实时可读性过滤，拒绝无权限trace 404；所有列表、计数、统计使用同一可见集合。
- [ ] 统一Agent/模型/项目排行和全局概览口径；工具独立按调用次数/错误/耗时，Token未知。
- [ ] Legacy独立标注，禁止auto-traced影响模型排行；不删除历史数据。

### Task 5: 链路页面与任务入口

Files: `frontend/src/pages/MonitoringDashboard.tsx`, `frontend/src/components/TraceExplorer.tsx`（新）, `frontend/src/pages/TaskDetail.tsx`, `frontend/src/__tests__/trace-explorer.test.tsx`（新）。

Interfaces: TraceExplorer接收可选projectId/taskId/conversationId；从任务详情和监控项目/任务筛选进入同一组件。使用Task4 API，展开node显示身份/状态/耗时/真实用量/缺失说明，定位已有业务页。

- [ ] 测试分页total、筛选重置页码、并行时间区间、重试、未知usage和权限404/空态。
- [ ] 先红后绿增加调用树/时间线及节点详情；保持现有监控榜单、会话分页；不显示伪造节点。
- [ ] 前端typecheck/build与真实页面点击回归。

### Task 6: 清理、真实验收与最终审阅

Files: `backend/config.py`, `backend/services/observability.py`, `backend/main.py`, `backend/tests/test_observability_retention.py`（新）, 本计划。

- [ ] 测试30天边界、有限批清理、保留原会话/任务、关闭清理不影响写入。
- [ ] 加入有租约的周期清理，配置OBSERVABILITY_RETENTION_DAYS=30；同trace相关记录成组删除，不残留不安全父指针。
- [ ] 构建/重启后，在新轻量单聊与群聊真实运行核对trace/原始回执/排行去重，不复用旧项目验收任务，不代写其产物。
- [ ] 核对两个已验收问答项目健康，独立代码审阅，记录证据与未覆盖项；不宣称其他13项已全部完成。

## 执行记录

- 用户已明确要求按设计实施；采用本会话原生执行，独立窄范围修复仍并行推进。无需再次确认同一范围授权。
- 调用链模型、产生端、权限查询、监控界面及留存清理已实现；2026-12-09 已构建并部署，真实单聊/群聊验证正在收尾。
- Task 1: complete — 首轮4测试因缺模块失败；实现后5项通过。兼容组合20项中15项已通过，唯一测试边界错误修正后新5项复核通过。迁移重复执行通过。新链路代码尚未部署/接入产生端。
- Ruling: 沿用用户明确指定的本工作区和现有codex/web-v11-completion分支，不创建另一份无法直接验证当前进程的工作树；保留全部既有未提交修改。
- Task 2–5 implementation: direct/group Agent scope、模型真实用量、工具、群交接、任务入队/排队/执行/回执、项目推理接入；查询按源对象权限过滤后分页，监控四维排行与审计使用同一账本。CLI 无模型回执时保持未知。
- Verification: 执行器/context/ACL/留存36项通过；新增links/attempt后context/ACL/执行器35项通过；群交接/chat16项通过。前端新链路/分页4项通过，生产构建通过。扩展collab-pages13项中12通过，1项现有任务看板筛选标签断言失败（本轮未改该看板）。不宣称全仓测试通过。
- Fresh review: 独立审阅发现显式links被错误过滤、尝试次数未落库，已修复并加入220迁移和专项测试。后续复查发现chat尝试是1起始，与内部0起始冲突，已统一内部0起始；等待本轮专项与再次部署。
- Live: 新会话19 / run41 / trace dfdf6247b1d453b08d3592c6bb413123，真实3次模型调用、2次平台工具调用、6节点，Token合计79,791；界面与数据库一致。点名群17 / run42已启动，仍待完成核对。两个原交付项目前端4205/4206及后端8205/8206/api/health均HTTP200。
- Retention limitation: 单条链超过10,000节点时本轮清理跳过并记录计数，避免无界事务；原业务会话/任务不会被清理。尚未据此宣称13项平台问题全部修复。
- Final deployment: 218–221已应用；chat内部attempt统一0起始，界面1起始；新producer使用message-v2/chat-run-v2隔离历史幂等键，221只修旧前缀且排除v2。独立审阅指出的升级冲突已闭环，迁移重跑/v2不变专项通过。
- Final verification: 综合单聊工具/群工具/ACL/context/留存69项通过；群交接/chat16项通过；新求助fan-in与尝试序号专项4项通过，最终context/handoff8项通过。共享知识消费者新增3项及既有7项通过（合法私有ACL可召回、独立空源不崩溃、撤权不可读）。
- Live complete: 群17/run42/trace7c580950802f5f7b8e028629272c23dc同样6节点、3模型+2工具，74,131Token；两会话共153,922Token。模型名称缺回执时保持未知。
- Live project-task complete: 总控通过create_task自主创建项目6的任务26，Agent22执行成功，任务按真实状态机进入in_review，未由外部助手冒充评审完成。Trace8b9d5dd2a17d54ba8d67324afa8a2869共14可见节点（任务筛选命中10节点），串联原单聊→create_task→派发→7秒排队→90.488秒执行→工具（含真实失败）→executor_usage。真实runtime回执模型gpt-6-luna、输入29844/输出167/总30011、缓存读取29440；界面Agent/模型/项目三个维度均各记30011，不跨维度相加。
- Browser acceptance: 筛选项目6/任务26、展开执行器回执、实际模型来源、尝试#1、打开原任务WS-26、任务详情调用链入口均通过。原两个问答项目服务HTTP200。保留此任务详情页面供查看。
- Remaining outside this trace delivery: 分层记忆聚合/知识资料新索引管道/公共资料Skill候选及其发布消费、真实调度队列汇总与RSI执行消费者仍需继续完成；当前未启用未配置的真实L0模型抽取，不将dry-run当作已沉淀。
