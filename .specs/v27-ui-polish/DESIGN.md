# DESIGN：v27 UI 信息架构与大页分栏优化

- **Change ID**：`v27-ui-polish`
- **关联**：`REQUIREMENT.md`、`CLAUDE.md`、`STATE.md`

## 0. 技术栈选定

- **选定**：沿用现有前端栈
- **前端**：React 18、TypeScript 5.5、Vite 5.4
- **后端/数据库/部署**：不变，本 change 不触碰
- **关键依赖**：现有 React、Zustand、lucide-react；不新增依赖
- **理由**：AC 全为页面结构、路由与局部状态组织，现有栈足够。
- **明确排除**：新增路由/状态管理框架；全局 CSS 重构。

## 0.5 既有架构对齐

### 0.5.1 本次触碰模块

触碰模块：`frontend/src/App.tsx`、`frontend/src/pages/Teams.tsx`、`frontend/src/pages/Automations.tsx`、`frontend/src/pages/ProjectDetail.tsx`、关联页面组件/样式与对应测试。

新增模块：仅在页面内按需提取 tab/pane 描述，不新增通用框架。

禁动清单：`backend/**`、数据库迁移、`frontend/src/styles/tokens.css`、MonitoringDashboard、KnowledgeBase、产品原型。

### 0.5.2 既有抽象

| 需要 | 既有实现 | 决定 |
|---|---|---|
| 分栏与草稿保留 | v26 `agent-detail/panes.ts`、`useAgentDraft`、`AgentDetail.tsx` | 复用其交互原则，不跨域强行共用数据状态 |
| 页面 tab | Teams 与 Memory 现有实现 | 复用语义与键盘行为 |
| 页面数据 | 各自 Zustand store | 不把读取状态提升到共享 store |

## 1. 决策清单

| # | 决策 | 选择理由 | 取舍代价 |
|---|---|---|---|
| D1 | 每个页面用本地 pane 清单驱动 tab 和内容 | 保持标题、顺序与内容映射单一事实源 | 页面间不抽象成通用框架 |
| D2 | 页面级 store/state 在 pane 切换时保留 | 切换不丢请求结果和用户草稿 | 暂不按 pane 卸载隔离内存 |
| D3 | 删除旧视图前全仓搜索 key/import/页面引用 | 避免遗留链接和副作用 | 仅清理这 8 个已裁定 key 的专属死代码 |
| D4 | 保持 tab 键盘操作与 ARIA 语义 | 沿用项目既有可访问性约定 | 增加少量回归断言 |

## 2. 数据流

```text
App nav selection ──> active page
                         ├─> page tab state
                         └─> existing page store / API state (unchanged)
Teams squad tab ──> existing squad store actions
```

## 3. 状态机

页面 tab 状态仅在该页面挂载期间变化；导航离开页面后按既有页面生命周期处理。不得因 pane 切换重置同页 store、表单草稿或正在展示的结果。

## 5. 风险

| # | 风险 | 影响 | 缓解 |
|---|---|---|---|
| R1 | 死视图仍被 URL 或隐藏入口使用 | 误删可达能力 | 先 `rg` 入口/key/import，并覆盖导航行为 |
| R2 | 拆分内容导致表单卸载 | 草稿丢失 | tabpanel 始终保留页面状态，测试跨 tab 回切 |
| R3 | 重构大页面改动过广 | 回归/评审成本增高 | 只改结构映射与必要 pane 容器，保持 API/store 不动 |

## 6. 不在范围

- 不改业务逻辑、API、权限、后端数据、响应式全站壳层或品牌 tokens。

## 9. 架构沉淀建议

本 change 无架构层面沉淀建议。
