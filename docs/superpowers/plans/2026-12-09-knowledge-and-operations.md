# Knowledge and Operations Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans. Track evidence here; do not reset the shared dirty worktree.

**Goal:** 自动沉淀记忆、项目资料与 Skill，并验证管理观测语义，最后提供页面设计供确认。
**Architecture:** 复用来源 ACL、MySQL 持久游标和现有索引消费，增量补齐生产者；页面设计与正式界面改造分离。
**Tech Stack:** FastAPI、SQLAlchemy、MySQL、React。
**Spec:** `docs/superpowers/specs/2026-12-09-knowledge-and-operations-design.md`

## Global Constraints
- 用户最新要求：先修改验证功能问题，再出页面设计；本轮不直接改正式页面布局。
- 自动抽取不是手动触发；不得把 dry-run 当成完成。
- 原文、原项目及交付应用保留；来源撤权立即影响召回。
- 当前工作区原地修复，不打包提交已有无关改动。

## Review Focus
- 群主退群/项目撤权不得提取。
- 新消息处理中或失败不得被永久消费。
- 模型耗时不能阻塞 FastAPI 事件循环。
- 多实例不重复抽取，重试不重复落库。
- 未知运行状态不伪装成在线或执行中。

## Task 1: 自动对话抽取
Files: `backend/services/l0_job.py`, `l0_extractor.py`, `l0_llm_extractor.py`, `backend/config.py`, `backend/main.py`, tests `test_l0_automatic.py`.
- [x] RED: 单聊/群聊由后台处理、源权限、未完成消息、配置路由测试。
- [x] GREEN: 修正来源覆盖、增量范围、工作线程执行和独立运行时配置。
- [x] 验证 MySQL 回归与实际后台生成候选。

## Task 2: 任务经验与分层谱系
Files: 新增 `backend/services/memory_pipeline.py`、持久作业/谱系模型与迁移，`rsi_service.py`、`rsi_api.py`。
- [x] RED: 完成任务自动入队、幂等、失败恢复、L2/L3 来源门与审核生效测试。
- [x] GREEN: 实现有预算的后台消费者、来源信息、状态查询与正式召回准入。
- [x] 验证真实项目来源、跨项目与撤权隔离。

## Task 3: 项目资料与 Skill 消费闭环
Files: `project_knowledge_pipeline.py`、`project_file_knowledge.py`、`agent_execution_context.py`、项目资料 API、Skill 草稿服务/路由及测试。
- [x] 项目资料增量、文件版本/边界、源撤权、公共来源草稿与 Tool 发布消费回归。
- [x] GREEN: 接通生产、索引与按需检索；不自动发布私有材料。
- [x] 验证已有项目资料检索与公共 Skill 草稿可消费（后者在隔离库使用真实模型）。

## Task 4: 管理与统计功能正确性
Files: `runtime_registry.py`、`observability_queries.py`、`observability_api.py`、收件箱服务及定向测试。
- [x] 共享运行时未知状态、真实用量字段、Agent ID 筛选及既有分页/ACL回归。
- [x] GREEN: 修正后台接口，不提前改正式页面布局。
- [x] 验证 API 与服务 HTTP 可用性。

## Task 5: 页面设计
- [x] 功能验证之后制作独立可查看六页设计稿：记忆中心、知识空间、收件箱、运行时详情、监控总览与调用链。
- [x] 用户已确认六页设计，正式页面已接入真实数据；完成桌面及窄屏关键路径检查。

## Task 6: 已批准设计正式实现
- [x] 监控拆分总览、用量、调用链与会话审计，名称筛选、真实时间序列、独立单位与分页。
- [x] 记忆自动状态、L0→L3、表格详情、服务端分页、来源区间与可见谱系；知识空间站内分类与预览。
- [x] 收件箱紧凑分组和阅读区；运行时类型别名合并、实例详情与模型/Skills入口。
- [x] 定向回归、构建与浏览器关键交互；继续修复复核发现的请求排序边界。

## Evidence / Rulings
- 2026-12-09 用户已查看并同意六页设计稿，明确“做吧”；开始正式前端实施，无需再次设计确认。
- 正式界面实施分为：监控总览/统一筛选/调用链，记忆与知识空间，收件箱与运行时；全部连接真实 API，示例图片不作为产品页面。
- 用户已授权先直接修改验证，取消额外计划确认；保留页面设计确认点。
- 先做 Task 1，后续接口以真实代码调查结果收紧，不能用假入库/假在线替代功能。
- 实际项目资料复用 MemorySpaceDocument 的独立归属与分块，不为项目复制虚拟 Agent 或另建重复索引；通用独立 KnowledgeSource 的新索引系统不在本阶段额外扩建。
- 设计阶段仅出预览；用户确认后现已替换正式页面。浏览器连接恢复，已真实检查筛选、分页、片段、运行时深链接与真实技能清单。
- 完整证据与限制：[实施及验证记录](2026-12-09-knowledge-operations-verification.md)。
