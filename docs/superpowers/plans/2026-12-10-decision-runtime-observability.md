# 本地决策模型与真实对照监控实施计划

> **For agentic workers:** Use superpowers:executing-plans inline. 沿用用户已批准设计和执行授权；第一阶段已实际验收完成，不再请求相同设计确认。平台代码由本会话修复，业务交付仅由AgentFlow内部执行。

**Goal:** 本机Ollama模型参与真实群路由，在监控中追溯实际消耗、回退和最多10对纯决策对照，再由全新群自主交付4A项目。

**Architecture:** 复用现有受限JSON路由、冻结候选与调用前后授权校验。独立的群决策绑定控制本地模型使用，失败回到原已授权路由；模型调用写入统一TraceSpan/SessionMetric，额外决策元数据只引用实际调用。配对仅双跑决策，不双跑业务动作。

**Tech Stack:** FastAPI、SQLAlchemy/MySQL、httpx、Ollama、现有Codex纯推理基线、React监控组件。

**Spec:** `docs/superpowers/specs/2026-12-10-decision-observability-design.md`（用户已批准）。

## Global Constraints
- Stage1项目8已由Chat72/消息355实际置completed；不复用其群或交付目录创建4A。
- 正常调用只计真实用量，未知保留null，不虚构费用或节省；不同模型Token不可解释成等量算力。
- 最多10对，同输入、同候选版本的纯决策；候选成本含真实回退/升级，负差值保留；一致率不等于正确率。
- 仅沿当前同群明确授权使用模型，不借用私聊绑定；模型不批准、解除互斥或绕过权限。
- 默认不存原文，沿用30天链路元数据保留、项目/工作区权限和分页20。
- 用户后续明确约7GB显存、只用1.5B至2B专用路由模型，并授权下载：停用/卸载运行内存中的gemma4:12b，采用作者公开权重Arch-Router-1.5B Q4_K_M，通过Ollama运行。此前通用Qwen3.5 4B/2B拉取均已停止。冷启动超时与推理超时分开，已付费未知不写零。
- CLI共享目录保守互斥边界不变；不改业务代码、测试、报告或记忆，不提交混合旧改动。

## Review Focus
- 冷启动超过旧300ms阈值时采用有界独立探测超时；真实超时保持未知用量。
- 模型配置变化、群撤权或成员变动发生在推理期间时，不允许旧结果执行业务。
- 计量只写一次，决策元数据不能重复加到模型总量；失败解析也保留实际提供商Token。
- 并发配对不得超10，崩溃不重放付费调用；回退成本、配对耗时和冷启动覆盖清晰。
- 监控跨工作区/项目权限、筛选和分页均服务端执行；质量无标签时显示未标注。

## Task 1：决策调用真实计量与Ollama传输
**Files:** 新增`backend/models/decision_runtime.py`、`backend/services/decision_runtime.py`、`backend/tests/test_decision_runtime.py`；修改`backend/models/__init__.py`、`backend/services/decision_inference.py`。
**Interfaces:** `complete_decision(row, messages, *, purpose, max_tokens, client_factory=None) -> dict`返回解析JSON；调用元数据用不可见于提示的上下文保存。现有决策入口签名兼容。
- [x] 红测：Ollama/API实际输入输出及缓存缺失保持null、JSON失败仍计量、超时未知、探测与热推理超时分离；既有OpenAI兼容和关闭零调用不回归。
- [x] 实现有界传输、仅提供商上报的Token/耗时/加载时间，统一observe_call与独立决策元数据；原文仅哈希，不记录凭据。
- [x] 运行隔离MySQL专项及原decision_inference测试到绿；只读复核计量去重和失败路径。

## Task 2：同群授权绑定、受限路由与最多10对对照
**Files:** 新增`backend/services/group_decision_binding.py`、`backend/services/decision_pairs.py`、`backend/tests/test_group_decision_binding.py`、`backend/tests/test_decision_pairs.py`；修改`backend/services/group_dispatch.py`、`backend/services/decision_inference.py`、`backend/routes/decision_api.py`。
**Interfaces:** 绑定读写按当前群管理权限，返回版本化模型配置；路由冻结绑定版本/配置指纹并前后复核。对照纯函数接收同一JSON请求、候选版本和两个已授权调用，不接收业务执行回调。
- [ ] 红测：未授权/跨群/撤权零本地调用；调用中配置变化不执行；未知候选拒绝；无效JSON走原授权基线而不新增业务动作。
- [ ] 实现群绑定与显式用途route；纯推理CLI基线禁用内建工具；复用现有候选/资源/成员校验及失败后原路由。
- [ ] 红测并发配对上限10、重复请求不双扣、失败/升级成本归入候选、缺失/零基线不造提速率。
- [ ] 实现有界配对及审计差值，只对纯决策计量，保留质量未知和实际负值；专项及群路由回归通过。

## Task 3：监控视图与配置入口
**Files:** 新增`backend/services/decision_observability_queries.py`、`backend/tests/test_decision_observability.py`、`frontend/src/components/monitor/DecisionMonitorPanel.tsx`；修改`backend/routes/metrics_api.py`、`frontend/src/pages/MonitoringDashboard.tsx`、`frontend/src/pages/DecisionModels.tsx`，增加有意义的筛选/分页组件测试。
**Interfaces:** `/api/metrics/decisions`返回权限过滤后的分页调用和配对统计；筛选沿用项目/Agent名称控件，补用途/模型/结果；模型目录提供明确的群路由绑定入口。
- [ ] 红测工作区、项目和Agent权限，分页20、真实计量和null、配对成本/中位数/P95、未知质量与真实负值。
- [ ] 实现服务端查询和统一风格的“决策模型”监控标签，显示trace/会话/任务导航、本地/基线/回退分列和统计口径。
- [ ] 相关MySQL/前端测试及build通过，真实浏览器点击筛选、分页、调用链入口；不重做整体侧栏。

## Task 4：真实配置及全新4A群项目验收
**Files:** 仅平台配置与本计划/progress记录；交付目录由内部Agent自主创建，外部不写。
- [ ] 作者官方GGUF下载并校验SHA256，通过Ollama导入Arch-Router-1.5B Q4_K_M，目录展示专用路由角色/规模/启用状态，再真实探测；Gemma12B已停用，不把ASR或通用聊天模型冒充专用路由模型。
- [ ] 新建群加入研发小队成员，显式绑定该群路由和有界配对；原QA群不变。
- [ ] 仅发送原始4A目标，内部Agent自主创建项目、拆分/派发/执行、前后端托管及验收；发生平台问题修平台后续办现有任务。
- [ ] 验证真实决策span/实际Token/回退和不超过10对统计，记忆自动产生、资料按需召回、互斥和调用链、4A真实浏览器/API功能及内部任务/项目终态。
- [ ] 最终只报告实际通过、样本及限制，不宣称首次完整项目交付具有因果提效。

## Verification / integration
每项先观察对应红测再实现；测试经`scripts/run_backend_mysql_tests.py`创建隔离库，不重置业务库。仅空闲并持有调度准入锁时重启。用户已授权实施，继续inline执行，不在共享混合工作区提交无关修改。
