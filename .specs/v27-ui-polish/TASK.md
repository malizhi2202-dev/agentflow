# TASK：v27 UI 信息架构与大页分栏优化

- **Change ID**：`v27-ui-polish`
- **关联**：`CHANGE.md`、`REQUIREMENT.md`、`DESIGN.md`、`UI-DESIGN.md`

## 波次划分

```text
Wave 1: T01 小队入口收敛 + 不可达视图清理（路由/引用共享边界）
Wave 2: T02 Automations 分栏
Wave 3: T03 ProjectDetail 分栏
```

## 任务清单

```xml
<task id="T01" parallel="false" status="completed">
  <name>归并小队入口并清理 8 个不可达视图</name>
  <read_files>frontend/src/App.tsx; frontend/src/pages/Teams.tsx; frontend/src/pages/SquadsPage.tsx; frontend/src/__tests__/*; scripts/proto_parity_check.py</read_files>
  <write_files>frontend/src/App.tsx; frontend/src/pages/Teams.tsx; frontend/src/pages/SquadsPage.tsx; frontend/src/pages/{Home,Detail,SpecsEditor,Runtime,WorkflowEditor,Roles,DocEditor,TemplateMarket}.tsx; frontend/src/__tests__/*</write_files>
  <action>落实已裁定的入口合并与死视图清理。先全仓引用检索；移除旧 key 对应分支、只被这些分支使用的 import/页面文件和重复 Squad 页面；保留仍由其他页面使用的共享组件。更新导航与 parity 回归。</action>
  <verify>cd frontend && npx vitest run src/__tests__/nav-groups.test.tsx src/__tests__/ui-parity-pages2.test.tsx && npx tsc --noEmit && cd .. && python3 scripts/proto_parity_check.py --strict</verify>
  <done>旧入口与孤立视图均无引用，Teams 小队操作可达，导航/parity 检查通过。</done>
  <depends_on></depends_on>
  <auto>true</auto>
</task>
<task id="T02" parallel="false" status="completed">
  <name>将 Automations 九节整理为可保留状态的 tabs</name>
  <read_files>frontend/src/pages/Automations.tsx; frontend/src/stores/automations.ts; frontend/src/__tests__/*automations*</read_files>
  <write_files>frontend/src/pages/Automations.tsx; frontend/src/__tests__/*automations*</write_files>
  <action>按 UI-DESIGN 将九节分组到清单、配置、触发器、账本、治理等 tabs；沿用页面 store，保证 tabpanel 切换不卸载草稿/请求数据，保留空态和后端错误原文。</action>
  <verify>cd frontend && npx vitest run src/__tests__/automations-nine-sections.test.tsx && npx tsc --noEmit</verify>
  <done>九节全部可达，既有操作与错误/空态测试通过，tab 键盘交互有效且切换不丢编辑草稿。</done>
  <depends_on>T01</depends_on>
  <auto>true</auto>
</task>
<task id="T03" parallel="false" status="completed">
  <name>将 ProjectDetail 内容整理为 tabs</name>
  <read_files>frontend/src/pages/ProjectDetail.tsx; frontend/src/__tests__/*project*</read_files>
  <write_files>frontend/src/pages/ProjectDetail.tsx; frontend/src/__tests__/*project*</write_files>
  <action>将现有概览、对话、Agent 等内容组织到可扫描的 tabs；保持 API/store 行为、项目返回、Agent 详情导航和同页表单草稿，不因切换重复加载。</action>
  <verify>cd frontend && npx vitest run src/__tests__/*project* && npx tsc --noEmit</verify>
  <done>现有项目详情功能均可达，切换保持状态，返回和 Agent 导航行为回归通过。</done>
  <depends_on>T02</depends_on>
  <auto>true</auto>
</task>
```

## 任务门自评

四角色（工程效能/架构/研发/测试）自评：范围覆盖 AC-1~4，任务依赖按共享路由后再单页落地，验证命令可执行。当前没有可用的独立专家 agent，记录为主 agent 自评，不冒充独立投票。

| Task | 专家策略 | 理由 |
|---|---|---|
| T01 | 自动 | 删除范围已有用户裁定；操作可回滚且有引用检索与导航/parity 回归 |
| T02 | 自动 | 页面内结构调整，限定文件并有交互回归 |
| T03 | 自动 | 页面内结构调整，限定文件并有交互回归 |

## 阻塞日志

| 任务 | 阻塞原因 | 待人工决策项 | 时间 |
|---|---|---|---|
```
