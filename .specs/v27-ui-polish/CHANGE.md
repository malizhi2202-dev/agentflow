# CHANGE：v27 UI 信息架构与大页分栏优化

- **Change ID**：`v27-ui-polish`
- **创建日期**：2026-10-28
- **路径建议**：中等
- **状态**：实现与自动化验证完成；浏览器级视觉走查未执行（环境限制），详见 `TEST.md`。

## Why

v26 已建立 Agent 详情/创建的分栏骨架；后续小队任务入口仍有重复页面，旧导航路由保留了不可达视图，Automations 与 ProjectDetail 页面内容较长、查找和切换成本高。

## What

延续已裁定的 v27 范围：小队指派入口并入 Teams 的小队 tab；移除 8 个不可达遗留视图及只被其使用的页面文件；Automations 与 ProjectDetail 按 v26 的分栏交互整理内容，不改业务 API 与数据语义。

## 视觉调性

- **选定**：沿用既有工程控制台（中性、信息密度优先）。
- **理由**：本批是既有后台页面的信息架构优化，不重做品牌或视觉语言。
- **参考产品**：沿用 AgentFlow 当前壳层与 v26 Agent 详情交互。
- **明确排除**：营销式大图与渐变装饰；全局 token 重设计。

## 影响面

- [x] 影响 `REQUIREMENT.md`
- [x] 影响 `DESIGN.md` / `UI-DESIGN.md`
- [x] 仅前端页面与路由，不改 API、数据模型或迁移

## 范围排除

- 不改 MonitoringDashboard、KnowledgeBase、后端接口、原型页族定义和全局 design tokens。
- 不补 v26 浏览器走查欠账；那项仍单独人工回销。

## 验收线

- 小队任务只从 Teams·小队 tab 进入；重复侧栏入口和孤立页面消失。
- 8 个不可达 view key 不再进入视图分发，parity strict 维持通过。
- Automations 与 ProjectDetail 用清晰的 tab 分组承载现有功能，切换不丢当前页面状态。

## 风险与未知

- 历史 URL / 隐藏入口可能仍引用旧视图；实现前做全仓引用检索，并为导航与页面行为保留回归用例。
- 两个大页有表单与异步数据，分栏不可造成草稿丢失或重复请求。
