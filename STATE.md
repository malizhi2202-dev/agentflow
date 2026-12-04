# STATE — 跨会话状态

> 本文件记录当前进行中的工作与上次断点。**每次会话结束前更新**。
> 最近更新：2026-12-04。当前批次、时间盒、冻结证据和下一步唯一见 `.specs/DELIVERY-STATUS.md`；完整目标见 `.specs/AGENTFLOW-DELIVERY-GOAL.md`，T09 单项状态见逐叶台账。

- **2026-12-04 三端需求整合 v1.0**：以 12-03 冻结 v1.1 清单/原型为目标，新增 `.specs/ui-redesign-tri-platform/REQUIREMENTS.md`；RULINGS 增补现行三端口径并标记旧 Team/Squad 与导航规则已被取代。旧产品主档、127 页原型和 v28 UI 设计/计划均保留并加版本指针；冻结设计、原型四文件未改。当前未提交代码状态见全栈蓝图；**本轮只整理文档，未运行测试或浏览器验收**。

- **2026-11-30 讨论每轮确认**：只读相关成员推荐、确认/拒绝继续、成员不跨轮沿用、简明汇总已实现并部署；隔离MySQL2/2、前端28/28及build通过。证据 `.specs/chat-discussion-consent/SUMMARY.md`；真实在线多Agent回答质量仍待验收。

- **2026-11-30 群内任务动作第一批**：平台工具查询/创建/指派/启动/状态/评论接线，权限交集和群共享读取校验；五个隔离MySQL行为场景及真实Hermes→群worker→task queued→群回执验证通过。证据 `.specs/group-agent-actions/SUMMARY.md`。入队不等于任务产物完成。

- **2026-11-30 群任务成员/团队派发修复**：WS编号紧接中文、交给小队执行意图、任务级群成员共享与权限撤回、任务协作Agent范围、真实团队队列与实际回执。209迁移已部署；隔离MySQL核心3场景、非团队群成员扩展及真实Hermes团队派发验证通过，证据追加于 `.specs/group-agent-actions/SUMMARY.md`。历史用户WS-1指令未自动重放；全场景覆盖仍未完成。

- **2026-12-02 目录清理**：8个无引用临时脚本/空锁删除，历史手工脚本和演示图归位，4个旧工作树连同未提交内容移到项目外；更新README和脚本/文档导航。移动文件内容、链接、Shell语法、Git差异及5173/8000服务检查通过，证据 `.specs/repository-cleanup/SUMMARY.md`。

## 会话状态（GO.md 第一步四字段 · 2026-10-24 起必填）

- **2026-11-30 T02-2已验证**：消息真实作者、同会话引用/结构化提及、按会话+作者的幂等键及迁移197完成；空sender补强后随机MySQL schema10/10，相关迁移/快捷建议/队列删除回归30/30，独立审阅通过。保留并发194–196增量，未生产迁移。下一步T03-1群访问API及旧私聊隔离；UI采用用户已确认新版原型。

- **2026-11-30 用户确认群UI**：用户原话“这一版可以”，确认新版四页原型作为实现基线，后续进入真实功能接线。继续T02-2消息作者/引用/提及；现场发现其他工作已新增migration194–196及quick_actions_json，后续迁移号必须重新核对并保留并发增量，禁止复用194。

- **2026-11-30 UI层次与配色修订**：按用户反馈更新群原型，四页切换（群聊/工作/资料/待我处理）、分栏任务与语义色；Chromium验证交互及390px布局，截图已写入群change目录。仅原型验证，真实功能仍按TASK继续。

- **2026-11-30 群 UI 可见原型与验收口径**：用户要求看到实际 UI 设计，且所有规划功能经过测试后能用。新增 `.specs/group-agent-collaboration/group-ui-prototype.html`，按既有 tokens 呈现群会话、独立作者、任务卡、群设置、资料、待办、群决定、语音入口与手机窄屏；仅本地交互示意，真实 API 与设备尚待 TASK 后续完成。最终交付仍需 AC01–36 同版真实运行/浏览器/设备验收，基础专项通过不等于产品可用。

- **2026-11-30 群协作进入研发**：用户明确要求先讲复用、按 CodeKit 拆任务并研发。复用清单/UI-DESIGN/TASK已落盘，33项任务覆盖AC01–36。T01纯策略合同已实现，RED→GREEN及独立审阅后8测试通过；仅策略子项完成，群API/界面尚未打通。T02-1群会话/成员模型及迁移193已实现，随机MySQL群schema10项+私聊回归6项通过，迁移纪律16项通过；未生产迁移。下一任务T02-2真实消息作者/引用/提及持久化，随后T03群API；原交付总目标证据保持独立，不把新增群任务计为已验收。

- **2026-11-30 群协作设计增补**：用户要求需求确定后完成设计与验收；已把群触发三模式、人类认领/转交、修改/停止/验收权限、交付后人工验收、确认的群决定、并行产物版本冲突、待我处理与分派纠错纳入 `.specs/group-agent-collaboration/` 的 PRODUCT/REQUIREMENT/DESIGN/UAT/CONTEXT。准则扩充为 AC01–36，均待实现/实测；不改变当前 Mutica 交付批次状态。

- **2026-11-30 群需求主线纠正**：用户明确指出上次回复过度突出持续语音、未完整总结群交互。新增 `.specs/group-agent-collaboration/PRODUCT.md` 作为总入口，按九个模块、点名/无点名/协作交互矩阵及端到端旅程总结，映射既有技术方案和 AC01–28。整体范围始终包含多人多 Agent 群、自动接单、协作、多媒体、工作交付及两种语音；不能以语音单项替代整项。本次补全文档，没有声称产品已实现。

- **2026-11-30 新需求设计（独立草案，未进入实现）**：按用户要求使用 CodeKit 整理 `.specs/group-agent-collaboration/{CHANGE,CONTEXT,REQUIREMENT,DESIGN,UAT}.md`，覆盖多人多 Agent 群、无 @自动分派、协作/等待人、图片/文档/视频/群语音，以及用户已明确确认的单 Agent持续语音回答与插话打断。AC01–28 均待实现/验收；建议同工作区、入群可见历史、纯材料概况提示、本地 ASR/TTS，需要审阅/资格验证。后续议题：外部 IM 同步、跨组织邀请、多人实时通话、音色克隆。本次只做需求/设计/验收脚本，不改变下方总目标和既有批次证据，不把草案计为交付通过。

- **活跃 Change / 唯一总目标**：按 `.specs/AGENTFLOW-DELIVERY-GOAL.md` 完成交付：固定 Mutica SHA 的既有能力逐项对齐及部署验收，同时交付会话按 Agent 分组与跨 Agent/运行时接力、可选决策小模型、经授权的对话/记忆训练和评测、Codex/Claude Code/DSh 多 Agent 讨论与蜂群；全部在同一交付版本通过合并终验。范围包括真实任务派发/状态流转、Agent/项目/团队关系、工具与知识资源挂载、权限及失败恢复，不以 UI/API 存在代替行为验收。两部分是一个目标，阶段只表示依赖顺序，不得用阶段完成冒充总完成。此前 `web-delivery-acceptance` 与 `v27-ui-polish` 状态作为历史留存，不代表当前活动目标。
  - **当前执行停点**：80 个 Mutica 叶项分母已冻结；HTTP 460/460、CLI 树 195/195、backend startup 23/23 结构检查通过。Desktop IPC 静态映射为 39/39 Main channel 找到 preload、14 个 Main→Renderer 事件展开，另已盘点 39 个注册和 14 个事件的候选叶项/敏感副作用。四份 CLI 家族审计与生成索引集合核对为 162/162 handler 动作、无重漏；候选映射、参数/ACL/错误/副作用仍未全部签核。当前 T09 逐叶账为 71 项 `partial evidence`、8 项 `unassessed`、1 项 `verified aligned`；这表示证据未形成完整叶项验收，不是实现率或测试通过率。 SCX-01 已实现评论来源预览/创建、不可变快照、任务及评论附件克隆、评论附件上传/绑定/下载/删除清理、来源差异显示、请求者限定失败重试、跨 retry chain 工具幂等，以及持久孤儿克隆清理 worker；migration 184/185 分别持久化稳定幂等 scope 与清理意图。最新 disposable MySQL `tests.test_comment_source_context + tests.test_migrations_discipline` 29/29；离线/在线隔离 Chromium 各 5 个检查点通过，真实执行 migration 185。已有来源快照保留到子任务删除是有意生命周期差异，待签核；仍缺撤权下载/并发删除矩阵、Mutica daemon quick-create/enqueue 等价或差异裁定及 T19 同版终验。project CLI 局部合同覆盖 10/10 命令路径；真实 CLI→PAT→Uvicorn→MySQL 十命令成功路径、跨项目资源 ID 拒绝已验证。资源 label/position 已贯通 model/migration/API/CLI/UI，最新 API 模块 29/29、CLI project tests 9/9、详情 UI 10/10、migration checks 3/3；display-only label/order 修改保持排队运行不被取消（专项 1/1）。本机目录执行器可在 API/CLI 中更新，校验项目拥有者、在线任务执行与本机目录能力，并拒绝跨用户执行器（404）和重复绑定（409）；切换执行器取消关联 queued run 的专项也通过。该行为仍未构成 Mutica daemon-ID 对照签核。项目 CLI 正式 parity 仍 0/10；Git repo URL 更新已接通 API/CLI/UI，含重复 409 和非法 URL 400。剩余是完整角色/错误矩阵、Mutica daemon ID 与 AgentFlow owner-bound executor 语义的有意差异裁定、更新/删除副作用签核。全量测试不得为报进度重复跑；没有代码变化的已通过专项引用历史证据。接下来继续逐叶完成双边语义核验、IPC/worker 运行语义和证据状态后再封 T09。T08 全量后端/前端/离线在线浏览器结果是历史基线，后续代码已变更；T09 封口前不报总体完成百分比或日期，封口后分别报告 Mutica 叶项验收率与新增协作 A～D 状态。Mutica `mdt_` claim token 的 workspace scope 语义差异仍须签核，AgentFlow 不得因此扩大授权。完成清单、A～D 和同版本合并终验后才算总目标达成。
- **前序已提交工作**：`v25-r25-clearance`（五笔 `bb54ea48/92e62cc7/66913ab1/9531ed8b/45a2526f` + 用户 `34991e73`）· `v24-doc-refresh` · `ui-parity`（`51fd105d`）· `v22-*` 三件 · `v23-multica-import`；历史提交与推送状态沿用原记录。
- **当前阶段**：清单封口与 T15/T18 可靠性/ACL 收敛；T08 当前代码验收已通过，总目标仍 active。具体实现/验证状态见 `.specs/mutica-functional-parity/TASK.md`，不得沿用下方旧历史快照估算总体覆盖率。
  - **当前 Task**：T08 历史基线已记录：当时全后端 MySQL 2019/2019（1980.847s、exit 0）、全前端 66/66 files/565/565 tests、typecheck/build/lint 通过、离线和在线 Chromium 均 `passed=true`/`errors=[]`。详细证据见 `.specs/mutica-functional-parity/evidence/T08-2026-11-26.md`；该基线之后工作树有代码改动，不能代表当前交付版本通过。当前继续 T09 入口/语义/逐叶账封口与 T15/T18 ACL/生命周期专项；新逐叶证据台账和 CLI 动作映射见 `.specs/mutica-functional-parity/TASK.md`。T09 尚未完成逐项验收，不能报总完成率。
- **2026-11-28 当前增量**：T15 任务读取路由 Cookie/PAT 在途撤销矩阵 disposable MySQL **25/25**；新增评论创建撤权 **1/1**、评论编辑/删除及回应六个写接口的 12 种 Cookie/PAT 撤权组合 **1/1**，均拒绝且无副作用；正常评论/回应回归 **8/8**。任务回应 POST 另验证最终凭证锁持有期间 Cookie/PAT 撤权事务等待至写入提交，定向 **1/1**。其它写接口锁后撤权与所有非任务资源 ACL 仍未验。T09 固定 Mutica HTTP 源码校验器通过：完整父路径、method、handler **460/460 exact**，并反向核对 `router.go` 注册行和 helper 调用点无漏映射；middleware/权限语义与其他入口仍待核验。T09 未封口、总目标未完成。证据见 `evidence/T15-ACL-SCALE-2026-11-28.md` 与 `evidence/T09-HTTP-SOURCE-ANCHORS-2026-11-28.md`。
- **2026-11-27 CHAT-SUGGEST-01 增量**：实现会话 owner/workspace 私有建议刷新 API 与 ConversationCenter 最新成功回复建议 UI；active/stale/archived/provider failure 有明确响应，不写 Message/ChatRun；刷新完成时重新检查会话/Agent/用户权限。隔离 MySQL API 6/6、上下文预算 1/1、ChatWindow 18/18、聊天运行/队列回归 27/27、pin/events 17/17、typecheck/lint/py_compile/diff-check 通过。随后离线/在线 Chromium 全流程通过，实际执行建议 API→确定性本地 DSh CLI fixture→点击建议在当前会话发送，两模式 `passed=true`、`errors=[]`。真实用户模型/生产 CLI 组合及同版本终验仍待完成；清单状态 partial。目标仍 active，T09 未封口；本增量不构成总体百分比。
- **2026-11-27 A4 · Claude Code CLI 接入增量**：AgentFlow 增加本机 Claude Code CLI 检测、Agent runtime `claude_code`、CLI provider JSON/usage 解析、临时工作目录、safe mode、禁用工具、无 session persistence、无交互审批及取消进程组回收；Mutica importer 将 runtime `claude` 映射为 `claude_code`。MySQL 定向后端组合 48/48、CLI provider 回归 21/21、前端运行时选择器 10/10、typecheck/lint/py_compile/diff-check 通过。真实 CLI smoke 未通过：本机 Claude 设置将 CLI 指到 `qwen3.8-flash`，endpoint 返回 HTTP 400 `Arrearage`；当前不能把该结果计作 Claude 模型验收。A3/D1 同会话接力/三 CLI 讨论与生产 CLI 成功路径仍待实现/验收，详细边界见 `.specs/conversation-agent-collaboration/evidence/CLAUDE-CODE-2026-11-27.md`。总目标仍 active，T09 未封口。
- **本轮 T09 进展（2026-11-26）**：更正 daemon token 源码口径：Mutica Remote MCP claim 的 `mdt_` 是 workspace+daemon scope，不含 task ID；全 `/api/daemon` group 挂 `DaemonAuth`，handler 再执行各自 ACL。深审发现 `ResolvePluginMCPCredential` 的 helper 只校验 task workspace，不校验 task 是否属于 token daemon/claim/run；测试树仅找到 contribution ID 格式用例，未找到此 endpoint 的 ACL 用例；尚待隔离动态复现。已同步候选叶项、CROSSWALK、总目标和 TASK；逐 endpoint allow/deny、任务结束后 token 窗口及 WebSocket 行为仍待签核。AgentFlow 不复制 workspace-only secret retrieval。仅源码审计，不计运行验收。已机械核验候选定义/状态表 47 个唯一 ID 同序，Inventory 80 个唯一叶项无重复；修正候选总结残留的 46 计数。该检查只证明结构，不证明功能验收；未运行产品测试。
- **2026-11-29 T09 Desktop IPC 静态索引增量**：新增 `scripts/build_mutica_desktop_ipc_index.mjs` 和 `DESKTOP-IPC.md`。脚本用 Mutica 本地 TypeScript AST，在 SHA `757732a205239357e8893ffbf20b8cb465bc1a83` 且 worktree clean 时扫描 145 个 Desktop TS/TSX 文件；Main IPC 39 个注册（27 handle/12 on），Preload 53 个调用，Main→Renderer 14 个事件。39/39 Main 注册与 preload channel 匹配，事件 listener/renderer 引用已列出；bridge 无 Renderer 直接引用的待判别项仍在表里。该增量关闭“IPC 清单未枚举”，没有关闭语义、ACL、AgentFlow 叶项映射或 worker 全入口审计。校验：`node --check`、生成后 `--check` 通过。
- **2026-11-29 T09 逐叶台账和入口语义增量**：新增 80 行唯一叶项证据台账，复核 `INVENTORY.md` 后与冻结 80 个 ID 完全一致，47 项有直接/交叉引用局部证据、33 项尚未定位到叶项级证据、正式验收通过为 0；已修正台账相对链接，逐链接检查无断链。四份 CLI 家族记录与命令索引集合对比为 162/162 动作行、无重漏；候选映射仍需逐项语义签核。另有 Desktop IPC 39 注册/14 事件语义盘点。自动化定向模块 `test_automation_executor + test_automations_v2` 83/83 OK，136.777s，记录在 `.specs/mutica-functional-parity/evidence/AUTO-02-SCHEDULE-2026-11-29.md`。这些结果不计为叶项通过。
- **2026-11-29 T09 逐叶证据复核修正**：将已有专项结果映射到对应叶项后，当时逐叶账为 66 `partial evidence` / 14 `unassessed` / 0 formal pass（HITL-01 补验前；当前为 67/13/0）；覆盖证据不自动等同叶项通过。详见 `.specs/mutica-functional-parity/evidence/T09-LEAF-ACCEPTANCE-LEDGER-SEED-2026-11-29.md`。
- **2026-11-29 Project CLI 端到端验收增量**：真实 CLI 子进程以 identity-only PAT 经 Uvicorn/FastAPI 操作 disposable MySQL，覆盖 project create/list/get/update/status、resource add/list/update/remove、project delete 十个命令，并验证字段/资源持久化及删除级联；定向 1/1，完整 `tests.test_project_resources` 23/23。既有跨项目资源 ID update/remove 拒绝也在同模块通过。完整 parity formal sign-off 仍 0/10，因角色/错误矩阵、字段差异和更新/删除副作用尚未完成契约裁定；T09 逐叶正式通过数不变。详见 `.specs/mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md`。
- **2026-11-29 HITL-01 task-thread liveness 增量**：实现启动即扫/每分钟 worker、owner 任务可读性校验、owner 通知/marker 原子去重、回复后为等待 Agent 排 durable follow-up 并重开 in_review；重复未回应环境/凭据停车的一次性有限默认裁决也已实现。MySQL wait + notification preferences **15/15**，覆盖重复裁决去重、单次/已回应/生产红线不自动裁决；编译与 scoped diff check 通过。真实 Uvicorn stop/start、完整浏览器线程流程、其他策略边界及同版验收仍缺；HITL-01 仍 partial，T09 为 67 partial / 13 unassessed / 0 formal pass。证据 `.specs/mutica-functional-parity/evidence/HITL-01-2026-11-29.md`.
- **中断任务**：无。目标继续 active；未提交工作树必须完整保留。
- **ai_context_doc**：`CLAUDE.md`（2026-10-24 用户选定；`.specs/CONTEXT.md` 已作废不用）
- **last_intel_scan**：（未跑；按用户选择跳过）

## 当前阶段

**实施阶段：波 0–7 全部落地 + v21/v22/v23 + ui-parity 全量对齐完成（2026-10-25）**——`PRODUCT-DESIGN` §1.6.0 六个升级波次 + 设计遗留项收口（波 7）按序落地并提交；随后 v21（测试基建 / 真运行时 / 用户审计表化）、v22（导航 6 组 / 运行时发现 / 创建 Agent 去凭据 / 前端壳层对齐）、v23（multica 内容迁入）、ui-parity（127 页原型逐族对齐 P0–P5）四轮落地。**2026-11-16 存储裁定更新：应用、迁移、测试与验收统一使用 MySQL；SQLite 不再是受支持的运行时或本地档。**裁定⑧ 开发冻结已解除。

**本轮（v24-doc-refresh）起因**：用户指出「项目里边的代码实现和 `./specs` 的文档 product-design 的实现的不一致」。四路只读对账（数据模型 / API 端点 / 前端语义 / 文档自述）+ 质量门实测后的判定是——

> **主因是「文档滞后于代码」，不是「代码写错了」。** 主档 v20 的 §1.6「代码实态」表停在 10-12 基线 `4ac819bf`；其上 **89 个提交**（32 触 `backend/`、18 触 `frontend/`）没回填一个字。
> **次因是「设计与代码口径真有不一致」**——共 10 条（D1–D10），当时**不改设计也不改代码**，一律挂账等裁定。〔后续账：D1–D11 已由「都做」授权实施（v24 代码批 · §五点五·一）；其残项 R25-1…11 已由四条人工裁定清账（v25 批 · §五点五·三）。〕

## 最近完成

| 时间 | 事项 | 产物 |
|---|---|---|
| 2026-11-27 | **Mutica parity CHAT-PIN-01 · 用户级 Agent 收藏** | migration 154 与 `chat_agent_pins` 按用户隔离；固定/取消 API、公开撤权实时隐藏、删除级联清理；对话中心选择器可优先展示固定 Agent。隔离 MySQL 4/4、会话 pin 回归 2/2、迁移纪律 7/7、前端 8/8、typecheck 通过。清单标 partial，尚待离线/在线浏览器和交付版终验 | `.specs/mutica-functional-parity/{TASK,INVENTORY,CANDIDATE-LEAVES,CROSSWALK}.md` |
| 2026-11-18 | **Mutica parity T14/T15 · 已排期与开始日期任务列表** | `scheduled=true` 贯通任务列表、分组、facets 和个人保存视图；列表展示开始/截止日期；开始日期升降序排序，空日期置后且稳定。MySQL grouping 11/11 · saved views 3/3 · 前端 51 文件/457 项 · typecheck/build ✓ · 隔离浏览器 20 流程 errors=[]。T14/T15 仍未结案，分组目录分页、table/复合分组与移动语义仍待做 | `.specs/mutica-functional-parity/{TASK,DEV}.md` · `backend/routes/tasks_api.py` · `frontend/src/{components/task/BoardFilters.tsx,pages/Tasks.tsx,stores/collab.ts}` |
| 2026-11-18 | **Mutica parity T17 · run 写入并发门禁** | 聊天工具与结构化团队动作先持久化运行收据，再在 run 级 MySQL 锁内执行；leader no_action 在相同命名锁下检查新事务中的收据，涵盖已预先建立的 `REPEATABLE READ` 快照；任务完成评论同样被门禁保护；审批等待态不误算成已执行写入。团队/聊天工具/MCP 相关隔离 MySQL 91/91、team activity 23/23。T17 继续 active，尚有副作用路径审计与真实运行验收 | `.specs/mutica-functional-parity/DEV.md` · `backend/services/{team_activity,agent_chat_tools,team_agent_actions}.py` |
| 2026-11-18 | **Mutica parity T14e · 任务泳道视图** | 新增父任务/项目/负责人泳道、七状态列、过滤、详情入口和泳道/组内分页；后端父任务分组不泄露不可见父标题。隔离 MySQL 9/9 · 前端 23/23 · typecheck ✓；拖放待 T15 条件更新契约，T14 继续 active | `.specs/mutica-functional-parity/DEV.md` · `backend/routes/tasks_api.py` · `frontend/src/pages/Tasks.tsx` |
| 2026-11-18 | **Mutica parity T17 · run 写入并发门禁** | 聊天工具与结构化团队动作先持久化运行收据，再在 run 级 MySQL 锁内执行；leader no_action 在相同命名锁下检查新事务中的收据，涵盖已预先建立的 `REPEATABLE READ` 快照；任务完成评论同样被门禁保护；审批等待态不误算成已执行写入。团队/聊天工具/MCP 相关隔离 MySQL 91/91、team activity 23/23。T17 继续 active，后续审计发现远程/本机 CLI 直接工作区写入绕过 ledger 等缺口，需扩展修复 | `.specs/mutica-functional-parity/DEV.md` · `backend/services/{team_activity,agent_chat_tools,team_agent_actions}.py` |
| 2026-11-17 | **Mutica parity T14d · 任务优先级/标签分组** | 看板与表格新增按优先级、标签分组；标签组保留零计数目录项与无标签组、遵守 scope/任务 ACL；保存视图支持新分组值。隔离 MySQL 22/22 · 前端 22/22 · typecheck ✓；T14 独立泳道、多类型属性 facets 与浏览器/性能验收仍未结束 | `.specs/mutica-functional-parity/DEV.md` · `backend/routes/tasks_api.py` · `frontend/src/{pages/Tasks.tsx,components/task/BoardFilters.tsx}` |
| 2026-11-17 | **Mutica parity T14b · 标签/类型属性与任务板标签过滤** | 任务详情右栏集成标签与自定义属性；标签在看板卡片/列表显示并支持服务端筛选；标签筛选进入保存视图白名单；migration 099 幂等及范围唯一性检查。前端 39/39 · MySQL 8/8 · typecheck ✓。T14 其余属性筛选、分组/facets 与浏览器验收未完成 | `.specs/mutica-functional-parity/DEV.md` · `backend/{routes/tasks_api.py,migrations.py,tests/}` · `frontend/src/{components/task,pages,stores}/` |
| 2026-11-17 | **Mutica parity T14a · 个人保存视图** | `task_saved_views` + MySQL migration 098 · 登录用户私有 CRUD / 筛选白名单校验 · 看板支持应用、更新、新建和删除；MySQL 定向 4/4 · 前端 16/16 · typecheck ✓。T14 的标签、自定义属性、分组/facets 仍未实现 | `.specs/mutica-functional-parity/DEV.md` · `backend/{models/task_saved_view.py,migrations.py,routes/tasks_api.py}` · `frontend/src/components/task/BoardFilters.tsx` |
| 2026-10-26 | **v26-agent-ui · Agent 详情/创建 tab 化（本轮）** | 用户三裁（侧栏「Agent 详情」项移除 · 顶层六标签 · 创建态同骨架）→ 十六分区纵向平铺改 **能力 5/设置 7 子栏**两级承载（`panes.ts` 唯一事实源 · AnchorBar 退场 · secN 保留）· **概览=只读工作台**（sessions 代替口径注 + EntityBreakdownPanel 监控并入 + 只读卡「去编辑▸」）· 工作=`tasks?assignee`+定时任务（非 admin 权限注）· 记忆/对话保留为顶层栏（R26-2 带退役条件）· 创建两栏默认落含必填 · 草稿容器 `useAgentDraft` 提壳层（**恰一次 PUT · 跨栏不丢** CFG-06/AD-05 双锁）· 删 `AgentDetailPage.tsx`。提交 `66aed2d5`（笔1/2 · 用户收编）+ `68c54285`（AD-01~06）+ docs。门禁：tsc 0 · vitest **265**（259+6）· build ✓ · parity exit 0 · 0 diff；systemctl 三件 active/HTTP 200；**浏览器走查留人工**。RULINGS **§五点六** R26-1…4（含 11 条 v1 差异登记）· 主档 §5.4/§6.4〔v26 实现注〕· INDEX 行 13 | `.specs/v26-agent-ui/{CHANGE,TASK,TEST,REVIEW}.md` · `frontend/src/{pages,components,stores,styles}/` · `RULINGS.md` · `PRODUCT-DESIGN.html` · `INDEX.md` · `STATE.md` |
| 2026-10-25 | **v25-r25-clearance · R25 残项清账批（本轮）** | 四条人工裁定（全做 A+B+C · R25-5 HMAC+token 双通道过渡 · R25-7 全局总闸落表 · R25-3 exec_ledgers 表挂起）→ 五笔入库：① `bb54ea48` **迁移 032–037**（rsi global 总闸行 · squad 形态族 `avatar_url`/`created_by`/表级 FK RESTRICT · 队列七列+两索引 · automations 三列+`signing_secret` · `mention_targets` · `im_bindings`；DOWN 032–037 逐版登记）② `92e62cc7` **治理**（总闸 off 短路一切类目 · `assert_editable` 消费四结构列 + 词表成文 · webhook HMAC-SHA256 双通道 + 投递账记因）③ `66913ab1` **指派开跑**（`run_from_assignment` 停车闸 + `assign start` 双入口）④ `9531ed8b` **前端四件**（记忆列接线 / 规则版本只读 diff / `GoldenSetsCard` + 影子重放选冻结集 / `AssignConfirm` 确认层 + 总闸真行读写）⑤ docs 批。RULINGS **§五点五·三** R25 结案表 + **§五点五·三之一** structure_rules 词表（唯一定义处）· 主档 **v24**（chip/页脚链/§3.3 十一行注/§1.6 复测 65 表 38 版 33 模块）· INDEX §五 第 12 行。**真 MySQL 重放**：pending=[] + 形状 9 项验收（FK 表级 · 七列 · 三列+签名 · 两新表 · 泛化列 · global 行）。门禁：后端 **774 OK（skipped=6）** · tsc 0 · vitest **259** · build ✓ · parity --strict exit 0。**「表先行·写侧挂账」残项族如实继承**（coalesce 投喂点 / `concurrency_policy` 消费 / 收据与 IM 绑定写侧 / 订阅多行表重建 / `avatar_url` 等写侧 / token 退役 / exec_ledgers 挂起） | `.specs/v25-r25-clearance/` · `backend/{migrations.py,models/,services/,routes/}` · `frontend/src/{stores,pages,components}/` · `RULINGS.md` · `PRODUCT-DESIGN.html` · `INDEX.md` · `STATE.md` |
| 2026-10-25 | **v24-doc-refresh · 代码 ↔ 文档一致性回填（本轮）** | ① **四路只读对账**（数据模型 / API 端点 / 前端语义 / 文档自述）② **主档 v21/v22 回填**：§1.6 标的声明与现状基线表按 `51fd105d` 实测重写八维；§1.6.0 波 0 判据「可回滚」**降级**为「版本账本 + 幂等」（无 down 实现）；§1.6.7 ①「P0/P1/P2/W 全部仍未实施」标 ⛔ 过期；§2.12 / §5.19 / §6.19–6.27 / §6.29–6.31 共 **14 节**「规划原型 · 未实现」→「已实施」+ 各附实测口径注；§3.3 表行逐张标 **已实施 / 部分实施 / 未实现 / 口径差异** 四态；§3.3 导语 26 表 → **59 表**（53 张注册进 `Base.metadata` + 6 张仅迁移建）；页眉 chip v19 → **v21**、页脚版本链补 v21/v22 ② **RULINGS**：头部补记四轮、裁⑦「users.json 表化未做」改已做、裁⑧「波 6 在途」改波 0–7 全收口、R6-1「定时作业未做」改已做、R6-3「影子重放执行器未做」改已做、R7-1 补「金标/异厂系为调用方声明」、R9-1 删「未提交」、术语表记忆四层补代码实况；**新增 §五点五「代码 ↔ 设计口径差异挂账」10 条 D1–D10** ③ **INDEX.md** 版本谱系补 v21/v22、代码基线口径改写 ④ **STATE.md 全量重写**（本文件）⑤ 工件目录 `.specs/v24-doc-refresh/` | `.specs/product-design/PRODUCT-DESIGN.html` · `.specs/platform-evolution/RULINGS.md` · `.specs/product-design/INDEX.md` · `STATE.md` · `.specs/v24-doc-refresh/` |
| 2026-10-25 | **ui-parity P5 + P3-b2**：127 页原型逐族对齐收口（页族缺失 0 / 部分 0，`--strict` exit 0）· 看板证据门（警告式）+ 对话四语义 + 知识库四节 + 管控面三卡组 · 自动化中心 9 节 + Agent 详情十六分区 · 决策模型/微调/环境参谋从规划态切真后端（迁移 019）· 自动化四表（迁移 **025**，非 020——020 已被 multica 占用，重号会静默顶掉） | `.specs/ui-parity/{CHANGE,TASK,GAP,STATUS,P3-*.md}` · `backend/migrations.py` · `frontend/src/{pages,components,stores}/` |
| 2026-10-25 | **multica 内容整体搬入**（`v23-multica-import`）：技能 30（145 文件）· Agent 38 · 小队 2 · 成员 34；新增绑定接口 `GET/POST /api/agents/{id}/tools`；工具库多文件技能包（迁移 020/021）；导入脚本 `scripts/import_multica.py` | `.specs/v23-multica-import/{CHANGE,TASK,TEST,REVIEW}.md` · `scripts/import_multica.py` |
| 2026-10-25 | **创建 Agent 去掉「模型 Provider / API Key」**（`v22-agent-runtime-model`）：模型由运行时发现注册表提供，provider 由运行时推导，凭据不再收 | `.specs/v22-agent-runtime-model/` · `backend/services/{llm_providers,cli_provider,chat_service}.py` |
| 2026-10-24 | **前端壳层对齐原型 W1 + 侧栏 IA 分组**（`v22-ui-align` / `v22-nav-groups`）：新增 `.app-top` 顶栏 + `Chip/Panel/Toolbar`；18 条平铺 → **6 个父级分组**（构建/运行/协作/知识/观测/治理）；R9-1 写回主档 §2.10a | `.specs/v22-{ui-align,nav-groups}/` · `frontend/src/App.tsx` |
| 2026-10-24 | **v21 T-07 用户与审计表化**（裁定⑦收尾）+ 全程序收口：迁移 018 · `app_users`/`audit_log` · 导入脚本（dry-run/`--apply` 幂等）· 审计单一写入器；**删掉 `users.json` 后真实 MySQL + hermes E2E 仍 23/23** | `.specs/v21-completion/{T-07-SUMMARY,CLOSEOUT,TEST}.md` |
| 2026-10-24 | **v21 T-04 测试基建**：本地 CI 四道门 + GH workflow + 覆盖率 + E2E 双通道（dsh/hermes 各 13/13）；顺带修 3 个真缺陷 | `scripts/ci.sh` · `.github/workflows/ci.yml` |
| 2026-10-24 | **波 0–7 全部收口**（v20-wave0..7）· v21 T-01~T-03 · v20-e2e-mysql · v20-rsi-adapters · v20-residual · v20-ui-* · v20-squad-authz · v20-release · S24 原型三缺口 | `.specs/v20-*/` · `.specs/v21-completion/` |
| 2026-10-23 | **v20 口径回填与三维对齐** · 主档 v20 · RULINGS.md 建立 · INDEX.md 建立 · 原型 135→127 页 | `.specs/platform-evolution/RULINGS.md` · `.specs/product-design/INDEX.md` |
| 2026-09-21 | 剥离 code-kit 耦合、目录扁平化 | 全仓 `code-kit\|codekit\|code_kit\|code-kit-monitor` grep = 0 命中 |
| 2026-09-21 | 竞品调研（67 个开源仓库一手实测） | `.specs/COMPETITIVE-RESEARCH-2026-09-agent-harness.md`（997 行） |
| 2026-09-21 | 重写产品文档与界面原型 | `.specs/product-design/PRODUCT-DESIGN.html` · `prototype/` |

## 进行中

- ✅ **change `v25-r25-clearance`（本轮 · 五笔收口）**：R25-1…11 残项清账——**除 R25-3（用户裁「表挂起」）与 R25-9（维持不改号）外全部结案**；结案表与「表先行·写侧挂账」残项继承在 `RULINGS.md` §五点五·三；structure_rules 词表唯一定义在 §五点五·三之一（改词表先改该节、再改码）。
- ✅ **change `v24-doc-refresh`（前序收口）**：文档批（主档 v21→v23）+ 代码批（迁移 026–031 实施 D1–D11）+ 真库首跑修复（`0eea314c`，教训 L-014）+ 结案回写（`75d32a89`）。
  - ⚠ **台账归属**：`STATE.md` / `TOPICS.md` / `ROADMAP.md` 由 leader（交付总调度）独占写，子 agent 一律禁写这三个文件（09-23 曾发生 STATE 被回滚成旧快照）。
- （无并行对账在跑——两路发现早已吸收为 §五点五 的 D 批与 R25 批，R25 亦已清账。）

### 挂账（**历史快照 · 已全部裁定并结案**，结案账见 `RULINGS.md` §五点五·一 / §五点五·三）

> D1–D10 → **§五点五·一**（迁移 026–031 · v24 代码批）；由它们派生的残项 R25-1…11 → **§五点五·三**（v25 清账批 · 四条人工裁定）。下表保留仅为说明各条当年挂的是什么，**不再是待办**。

| # | 一句话 | 影响面 |
|---|---|---|
| D1 | **记忆表三处枚举**：设计要「层级 L0–L3 + 内容域（正交）+ 生命周期 active/revoked/stale-flagged」，代码是「层级 L1–L3 + `kind` 正/负知识 + 晋升状态」——**两个正交维度被压进一列** | RSI 治理整条链 |
| D2 | 记忆表缺 `content` / `confidence` / `quarantine_until`（静置期）/ 来源链真外键 | 静置期、沿链成批撤回不可表达 |
| D3 | `surface_manifest` 设计称「非表」，代码**实建表**且缺四个结构字段 | 可改面「真源」不含结构规则 |
| D4 | `improvement_proposals` → 代码 `orchestration_proposals`；维度 `{INV,DOM}` → `{invariant,domain}`；五列缺 | 命名漂移 + 证据结构不可查询 |
| D5 | **治理账三表全缺**：`probe_evidence` / `exec_ledgers` / `rule_versions` | 两拍评估证据、塌缩熔断预算账、版本 diff 界面**无落点** |
| D6 | `automation_triggers.kind` 缺 `api` 型；`webhook_deliveries` 两键未分开记账 | 幂等语义弱于设计 |
| D7 | 小队归档 → 指向它的自动化转 `disabled` 未实现 | 归档后自动化仍在跑 |
| D8 | **运行时旧宇宙残留**：`SUPPORTED_RUNTIMES` 仍列 langchain/langgraph/autogen/crewai，`POST /api/agents` 默认 runtime 仍是 `"langgraph"` | 与 §6.28 直接冲突 |
| D9 | 波 0 判据「迁移**可回滚**」——`backend/migrations.py` 只有正向列表，无 down | 判据超前（主档已降级说明） |
| D10 | 「冻结金标 + 异厂系 judge」实为调用方传入布尔，平台不校验、无金标表 | 门禁链路成立，金标真实性不成立 |

## 人工裁定

### 已裁（历史）

原话一条消息连裁六项：「**1 允许 · 2 可以自动流转 · 3 独立的+连接表 · 4 接受 · 5 可以 · 6 推送**」

| # | 裁定 | 落点 |
|---|---|---|
| 1 | 「允许」 | 允许自定义阶段模型；实施按 S7 成型解（目录表 + 4 语义锚）——**目录表已做，4 语义锚仍未做** |
| 2 | 「可以自动流转」 | **解读待认**：现有自动流转保持、硬门不拦；done-需证据留建议层。若原意为「接受改变」说一句即纠账 |
| 3 | 「独立的+连接表」 | work_items 独立新表 + work_item_runs 连接表，不并入 projects（P1-4 已实施） |
| 4 | 「接受」 | 「未知身份一律拒绝」定案（缺凭证=401 + debug header 三重 opt-in/PAT 缓冲）——波 1 已实施 |
| 5 | 「可以」 | 状态外置前先补测试的工期延长被接受 |
| 6 | 「推送」 | 确认已推送且公开——git 历史凭据扫描+轮换评估已执行（`.specs/credential-scan/SCAN-REPORT.md`） |

〔2026-10-23 追加裁定〕① 裁定⑧ 开发冻结（10-24 **已解除**）② Squad 升为可指派一等实体 ③ 首批五类收口（域进首批、编排次批）④ Team 与小队不合并。

〔2026-10-25 v25 批四裁（AskUserQuestion 原话选项）〕① 批次范围 =「**全做 A+B+C**」 ② R25-5 =「**实装 HMAC-SHA256，token 双通道过渡**」 ③ R25-7 =「**落表：全局一行总闸**」 ④ R25-3 =「**表挂起，exec_ledgers 继续只建不写**」。结案账 `RULINGS.md` §五点五·三。

### 待裁（**0 条**）

无待裁项：D1–D11 与 R25-1…11 均已裁定并结案/明确挂起（§五点五·一 / §五点五·三）。下一批候选见「下一步建议」，均需新立项或新裁定，不属遗留分歧。

## 下一步建议

1. ~~先修两处工程断点~~ **已修（v24 代码批 C-0）**：ci.sh 解释器探测 · test_t07 格式二分 · 6 表注册（C-0 同项）。
2. ~~修「6 张表未注册进 `Base.metadata`」~~ **已修（v24 代码批 C-0）**：`backend/models/__init__.py` 已导入全部表模块——实测 **65 张表全注册、迁移仅建 0 张**（v25 批复测；`im_binding`/`mention_targets` 亦注册）。
3. ~~裁定 D1–D10~~ / ~~补完两路对账~~ **均已结案**：D1–D11 实施（§五点五·一），对账发现=§五点五·二 R25 十条+一族，v25 批已清账（§五点五·三）。待办仅剩：**人工复核两张结案表 + 过目残项继承列**；**push 与否留用户定**（本批五笔仅本地提交）。
4. **下一批候选**（均需新立项，按残项优先级）：① 评论/提及投喂真实位点（`scheduler_queue` coalesce 四列、`mention_targets` 收据、`trigger_agent_run` 评论触发源——**前提是先有评论实体表落点裁定**）② `im_bindings` 入站身份解析与 `integrations` 拆表 ③ `concurrency_policy` skip/replace 消费位点（replace 需引擎抢占语义）④ webhook **token 通道退役**裁定（双通道是过渡态）⑤ `rollback_to` 的 **down 在 MySQL 的 roundtrip 验证**（测试库登记制）⑥ 订阅「按来源多行」的表重建（expand-only 欠账）。
5. **✅ 已完成的不要重复**：波 0–7 · v21 T-01~T-08 · v22 三件 · v23 迁入 · ui-parity P0–P5 · v24-doc-refresh 两批 · **v25-r25-clearance 五笔** —— 均已提交，勿再当待办。

## 环境事实

- 后端：`backend/`，FastAPI + SQLAlchemy 2.0 + MySQL（唯一支持的数据库）
- 前端：`frontend/`，React 18 + TS 5.5 + Vite 5.4 + Zustand
- 后端依赖环境：`/tmp/afvenv2` 已废（临时目录不放持久依赖，教训 L-012 同批）；`scripts/ci.sh` 现按序探测 `$PY → .venv → python3` 并在缺失时给出建 venv 命令。**`test_t07` 已改哈希格式二分**（不再锁 argon2 是否安装）。
- 启动：后端 `uvicorn main:app --port 8000`；前端 `npm run dev`（5173，代理 `/api` → 8000）；`scripts/serve_lan.sh` + systemd user 服务（`af-runtime-daemon.service` 在跑）
- 多副本：`INSTANCE_ID` + 共享 `DATABASE_URL`；单例循环租约 90s（见 README「副本与单例循环」）
- 默认管理员：`admin` / **首启随机生成**（只打一次启动日志）；**出厂口令 `123456` 已废除**（波 1）+ `must_change_password` 强制改密
- `node_modules` **已不再被 git 跟踪**（v20-release 裁决 V3 `git rm --cached`）
- **v25 批后质量门（2026-10-25 终值）**：`proto_parity_check --strict` exit 0 · `tsc` 0 错 · `vitest` **25 文件 259/259** · `build ✓` · 后端 **774 例 OK（skipped=6）** · 注册表 **65 张表（全部注册进 `Base.metadata`，迁移仅建 0 张）** · 迁移账本 **38 版（001–037 · 019 双行）** · 本机装 `argon2-cffi` 后 argon2id 生效（scrypt 兜底路径亦有断言覆盖）
- **真 MySQL（权威档）已重放至 037 · pending=[]**（v25 批 032–037 首跑即过——批量设计时已按 L-014 三条纪律书写：表级 FK `add_fk_if_missing` / 新列 DEFAULT 或可空 / 存在性预检幂等；形状 9 项验收：FK `fk_squads_leader_agent` · 队列七列 · automations 三列+`signing_secret` · `mention_targets`/`im_bindings` · 订阅泛化列 · `avatar_url`/`created_by` · global 行 `enabled=1`，证据 `.specs/v25-r25-clearance/TEST.md`）。`rollback_to` down **未在生产 MySQL 验证过**——生产禁用，先测试库 roundtrip（032–037 DOWN 已登记）。

## 已知约束

- `.specs/` 是**产品一等数据**（知识产物），**不得删除**
- 读写 `.specs/` 路径一律经 `config.get_specs_dir()`，不要硬编码目录
- 9 阶段模型已收口为单一事实源（波 0：`backend/stage_config.py` + `/api/admin/workflow` + `stores/stageConfig.ts`）；**4 语义锚仍未做**
- **一条口径只活在一个地方**：现行 → `RULINGS.md`；设计 → `PRODUCT-DESIGN.html`；界面 → `prototype/`；**代码实态 → 本文件**。引用前先查代码，不据文档反推代码已具备。
- **设计与代码的口径差异走「挂账」而非「直接改」**（`RULINGS.md` §五点五）；推翻 = 加 `⛔` 标记 + 指针，**不删原文**
- **并行 agent 一律禁写** `STATE.md` / `TOPICS.md` / `ROADMAP.md`（leader 独占）

- 2026-11-20：USER-01 首轮实现后：定向 disposable MySQL API/migration **4/4**，`npm run typecheck`、`py_compile`、scoped `git diff --check` 通过；全量后端仍需纳入 T19 重跑。该时点 T09 为 45 in-scope：28 partial、1 aligned、1 intentional-difference、5 missing、10 unassessed；1 excluded。

- 2026-11-20：USER-03 首轮 workspace 通知偏好实现：disposable MySQL API/静音/并发 patch + migration 4/4；Inbox 前端 10/10、typecheck 与静态检查通过。当前仍未接系统通知横幅。T09 当前 45 个范围内叶项为 29 partial、1 aligned、1 intentional-difference、4 missing、10 unassessed；T19 全量验收仍未进行。

- 2026-11-20：WSP-03 首轮 workspace 资料更新通过 disposable MySQL 3/3、前端组件 1/1、typecheck；当前 T09 叶项状态为 30 partial、1 aligned、1 intentional-difference、3 missing、10 unassessed（45 in-scope）。WSP-03 头像上传/daemon 失效未完成；T19 全量/浏览器验收未做。
- 2026-11-20：WSP-05 邮箱邀请首轮实现及验证见 `.specs/mutica-functional-parity/DEV.md`；T09 状态更新为 31 partial、1 aligned、1 intentional-difference、2 missing、10 unassessed（45 in-scope）。全 migration 模块此次 110 项有 4 项在旧 m128 fixture 缺 `created_at` 默认值处失败；migration 132 独立测试通过，不能据此声称全 migration 组通过。

- 2026-11-20：WSP-02 分享链接首轮后端/前端实现与证据见 `.specs/mutica-functional-parity/DEV.md`。MySQL share-link/invitation/migration **15/15**、全 migration **60/60**、分享 UI/join Vitest **8/8**、typecheck/build 通过；本轮修复泳道 TaskCard 重复拉取状态目录造成的 React 最大更新深度告警，并修正浏览器验收拖拽源定位。在线隔离 Chromium **31 项流程 passed、errors=[]**；前端全量 **60 文件 / 531 项**、typecheck、lint、build 均通过。当前 T09：46 候选、45 in-scope（36 partial、1 aligned、1 intentional-difference、1 missing、6 unassessed），1 excluded；WSP-02 partial、WSP-04 delete missing。全量后端复验和 T19 最终终验仍未完成。
- 2026-11-20：后端全量 disposable-MySQL 复验已启动，当前 runner PID `3363261` / unittest PID `3364068`，隔离 schema `af_test_3363261_7d43f9a2`；启动后正在运行，结果未出，未计为通过。WSP-04 源码对照发现 AgentFlow 的 Agent/Project/Team/Tool/KnowledgeSource/Automation 等主要以 `owner_id` 表达归属，未统一到 workspace。Mutica migrations 001/034/042/084 则给 Agent/Issue/Project/Automation/Team 设置非空 workspace_id。因而 WSP-04 要先补根实体 workspace 归属与跨工作区 public mount ACL，再实现删除；按 owner 扫除会误删其它工作区共享资源。差异已记入 `.specs/mutica-functional-parity/DEV.md` 与 `TASK.md`。

- **2026-11-28 CHAT-QUEUE-READ-01 台账纠偏**：当前代码已有 session queue snapshot、pending summary pagination、has-any API 与 Conversation Center UI；隔离 MySQL 31/31、前端 ChatPendingRuns + ConversationCenter 16/16 复验通过。清除了 CANDIDATE-LEAVES/TASK 中“接口 UI 尚不存在”的旧初判；该叶仍 partial，仅因 T19 同版终验未完成。T09 整体未封口，继续按逐项验收推进。
- **2026-11-28 T09 计数纠偏**：重新机械解析清单：Inventory 80 个唯一叶项（partial 60 / aligned 2 / intentional-difference 2 / missing 16）；候选定义/状态各 47 个唯一 ID、顺序一致（partial 28 / missing 15 / aligned 1 / not-a-feature 3）。计数已回填 TASK/CANDIDATE-LEAVES；这是源码初判，不是验收率，T09 继续 active。
- **2026-11-28 T09 入口映射门禁**：新增并运行 `scripts/check_mutica_entrypoint_index.py`，通过核对 HTTP 460/460、Web 50 route files + 1 analytics module row、CLI 21 roots、后台 21 startup groups 的索引行数、非空映射和叶项 ID 引用。只证明当前索引机械完整，不证明固定 SHA 扫描无漏项或功能/权限验收；T09 继续 active。
- **2026-11-28 PRO-05 项目描述链路**：对照 Mutica claim/brief 源码发现 AgentFlow `description` 未进入执行上下文，已修复 `_project_context` 并用隔离 MySQL 两例验证本地任务入口、创建/更新最新值及私有项目拒绝。远程 claim 和描述并发更新见下一条补验。
- **2026-11-28 PRO-05 远程 claim 补验**：隔离 MySQL 2/2 验真实 `/api/executor/claim` 回执含当前项目描述，以及描述在渲染/领取间更新时旧 prompt 不返回、run 仍 queued 且无租约。本轮 PRO-05 定向累计 4 项通过；真实 CLI、空描述和完整跨工作区 ACL 仍待验，PRO-05 partial、T09 active。
- **2026-11-28 PRO-05 空描述补验**：远程 claim 空白描述不生成描述段，MySQL 1/1；本轮累计 5 项定向通过。真实 CLI 与完整跨工作区矩阵仍待验，PRO-05 partial、T09 active。
- **2026-11-28 PRO-05 真实 Codex 补验**：隔离 MySQL/FastAPI/daemon/runtime executor 中，经 workspace profile 执行项目任务；仅项目描述含随机 canary，真实 Codex 最终精确返回，run succeeded、约 67.8 秒。跨工作区/跨 owner 与在途撤权矩阵仍待验，PRO-05 partial、T09 active。
- **2026-11-28 PRO-05 在途/工作区补验**：隔离 MySQL 两项定向通过：运行后描述变化使 heartbeat 请求取消、迟到成功结果收口 cancelled/context_revoked 且不保留旧摘要；同 owner 同用户跨工作区项目上下文读取拒绝。跨 owner/角色完整矩阵与真实 CLI 在途中止仍待验，PRO-05 partial、T09 active。
- **2026-11-28 RT-ACTIVITY-01 源码语义纠偏**：固定 Mutica SQL 统计 started_at 启动小时、无终态过滤/时间窗口/空小时补零，旧候选合同误写“终态任务”已更正。AgentFlow `WorkItemRun` 缺具体 runtime ID 快照，executor_id 不能代替；T09 active，RT-ACTIVITY-01 partial。
- **2026-11-28 RT-ACTIVITY-01 身份快照首段**：migration 168 加 `WorkItemRun.runtime_registry_id` 并在远程 claim 固化具体 runtime，历史行保持 NULL；隔离 MySQL 领取/迁移纪律 9/9。单 runtime 统计 API、时区、ACL、CLI 等未完成，RT-ACTIVITY-01 partial、T09 active。
- **2026-11-28 RT-ACTIVITY-01 小时 API**：新增单 runtime started_at 小时聚合和 owner/public 读门禁；隔离 MySQL 1/1 覆盖运行中/已结束、queued、同 executor 两 runtime、历史 NULL、Asia/Shanghai、私有 404。公开/实际用户时区/CLI 未验，叶项 partial、T09 active。
- **2026-11-28 RT-ACTIVITY-01 用户侧补验**：真实用户 profile timezone PATCH 后 API 回读按本地小时变化；公开 runtime Bob 可读、私有 404、空 runtime 为 []。同一 MySQL 用例 1/1；CLI table/JSON 与同版终验未做，叶项 partial、T09 active。
- **2026-11-28 RT-ACTIVITY-01 CLI 首段**：新增用户 PAT 环境变量认证的 `scripts/agentflow_cli.py runtime activity`，table/JSON 与 401 本地 HTTP 合同 1/1；真实 PAT→AgentFlow API 与同版终验未做，RT-ACTIVITY-01 partial，AUTH-CLI-01 不变。
- **2026-11-28 RT-ACTIVITY-01 真实联验**：真实 PAT→subprocess CLI→FastAPI HTTP→disposable MySQL；本地时区 table/JSON、private 404、撤销后 401 合并定向 3/3 OK。T19 同版终验及 AUTH-CLI-01 浏览器授权交接未完成，RT-ACTIVITY-01 partial、T09 active。证据见 `.specs/mutica-functional-parity/evidence/RT-ACTIVITY-2026-11-28.md`。
- **2026-11-28 AUTH-CLI-01 源码语义纠偏**：固定 Mutica `/api/cli-token` 返回的是短期 session JWT，浏览器交给 CLI 后，CLI 另建 90 天 PAT；daemon 使用/续期 PAT。早期“独立 CLI token scope/吊销/过期”初判已更正；AgentFlow 缺浏览器授权 callback→CLI 建 PAT/profile，AUTH-CLI-01 missing、T09 active。证据 `.specs/mutica-functional-parity/evidence/AUTH-CLI-01-2026-11-28.md`。
- **2026-11-28 USER-02 成员 CLI PAT**：显式空 scope PAT 可供无全局权限的普通成员通过现有令牌 UI 创建；资源 ACL 仍逐次生效。MySQL PAT/成员 CLI/API/活动 16/16、前端 4/4、typecheck/目标 ESLint/编译通过；本人可读、他人 private 404、管理 403、吊销 401。AUTH-CLI-01 浏览器→CLI 授权回调仍 missing，T09 active。
- **2026-11-28 AUTH-CLI-01 首批实现**：migration 169、一次性授权码、浏览器显式确认、CLI 回调/state、原子兑换 90 天仅身份 PAT 和 0600 profile 已接通。后端 PAT/CLI/migration 26/26、前端 7/7、typecheck/ESLint/build、离线/在线隔离 Chromium `passed=true, errors=[]`，且保存 PAT 再执行 runtime activity。固定 Mutica JWT 回调与本实现五分钟单次码为待验安全差异；本机私网 IPv4、取消不签发授权码、CLI 撤权后重登提示已验；真正两机 callback、daemon 凭据恢复/重登提示及 T19 未做。AUTH-CLI-01 partial，T09 active。证据 `.specs/mutica-functional-parity/evidence/AUTH-CLI-01-2026-11-28.md`。
- **2026-11-28 T15 核心任务写入口 Cookie/PAT 撤销**：新增最终变更门禁并覆盖编辑、删除、状态、指派、triage、移动六入口；撤销 Cookie/PAT 后 12/12 场景均 401 且状态未变。相邻 5 个任务回归模块 106/106。只记录本批证据，不代表 T15/T09/总体目标完成；剩余授权矩阵见 `.specs/mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md`。
- **2026-11-29 T15 批量任务与运行/订阅控制撤权**：批量更新/删除四种 Cookie/PAT 场景 401 且任务不变；任务范围与优先级模块 36/36，revision/批次原子回归 3/3。停止/重试四种凭证组合 401，queued/failed 运行不变（2/2）；订阅/退订四种凭证组合 401、状态不变，正常流程通过（1/1）。跨资源授权组合与完整锁后副作用顺序仍待验；证据 `.specs/mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md`。
- **2026-11-29 T15 创建任务授权补验**：创建任务插入前增加 caller/workspace/credential 与 project/team/parent/assignee 当前授权锁；workspace/project membership 初检后撤销均未生成任务，正常项目和团队任务可创建，隔离 MySQL 1/1。元数据目录写与其它创建授权并发仍未全验。
- **2026-11-29 T15 Team owner/quick-action 补验**：Team owner 转移后任务更新被 404 拒绝且数据不变（MySQL 1/1）；quick-action run 增加 caller/task 最终栅栏，撤销 Cookie/PAT 时无评论、计数或 run，完整 `test_quick_actions` 14/14。模块曾发现 Action/Agent 与 caller 锁顺序死锁，统一锁序后复验通过。标签/属性目录写、任务创建及跨资源 ACL 仍待审计。
- **2026-11-29 T15 任务元数据写授权**：任务标签关联、属性值设置/删除及标签/属性目录 CRUD 的 Cookie/PAT 撤权均无副作用；Project/Team owner 转移后目录编辑也被拒绝。`tests.test_task_metadata + tests.test_task_revision` disposable MySQL **36/36**。保存视图/偏好撤权、全实体 workspace ACL 和最终同版全量验收仍待做。证据 `.specs/mutica-functional-parity/evidence/T15-ACL-SCALE-2026-11-28.md`。

- **2026-11-29 SCX-01 评论来源预览**：固定 Mutica SHA 已核对，Go 源测试因本机未安装 Go 未执行。AgentFlow 增加任务内评论预览 API；disposable MySQL `tests.test_comment_source_context` 4/4 覆盖锚点时间边界、任务可见性及删除/跨任务拒绝。T09 由 67/13 调整为 68 partial / 12 unassessed / 0 formal pass；SCX-01 仅 partial，后续需实现 token 重验、原子快照/附件复制、detail diff、requester-only retry 与 sweeper。
