# AgentFlow 全站 UI 重做：设计基础批 Implementation Plan

> **版本状态（2026-12-04）**：本计划对应 2026-10-28 的历史设计批次，不是当前三端实施计划。现行需求以 [三端需求 v1.0](../ui-redesign-tri-platform/REQUIREMENTS.md) 与 [全栈开发蓝图](../../docs/fullstack-development-blueprint.md) 为准；保留原计划作为历史记录。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为全站原型与真实界面重做建立可验证的设计规则、品牌方向、页面族对照和批次顺序，并交付首批代表页的新版可点击原型。

**Architecture:** 本计划只实施“设计基础批”，后续每个代码批次依据本批矩阵单独写计划。先盘点主档、127 个原型变体和当前可达 React 页面；再用代表任务流程验证视觉系统，冻结规则后按明确评分排批。每一批都先同步原型，再实现页面与浏览器验收。

**Tech Stack:** 现有 HTML/CSS/JavaScript 原型，React 18、TypeScript、Vite、Zustand；不为设计基础批新增运行时依赖。

**Spec:** `.specs/v28-ui-redesign/DESIGN.md`

## Global Constraints

- 现行语义以 `.specs/platform-evolution/RULINGS.md`、产品细节以 `.specs/product-design/PRODUCT-DESIGN.html` 为准；真实能力以源码和 `STATE.md` 核实。
- 覆盖全站可达页面和 127 个原型页面/变体；第一批先核数，不能按文件数猜页面数。
- 原型演示数据须显式标注，真实页面不造数据；权限、API 和业务状态机不因视觉重做而改变。
- 品牌方向是“专业、冷静、未来感”，最终色板、字体与标记由首批视觉方案选定后冻结。
- 设计和实现必须覆盖正常、加载、空、错误、无权限、只读与窄屏状态；键盘可用、焦点可见、标题层级唯一。
- 当前工作树有尚未提交的 v27 改动；保护其内容，不以重做名义重置或覆盖。

## Review Focus

1. **已裁撤或只在原型存在的页**：矩阵必须标记“可达/详情变体/已裁撤”，批次不得复活旧入口（Task 1 核查）。
2. **主档与原型冲突**：记录差异与 RULINGS 依据，原型不得悄悄改产品语义（Task 1、2 核查）。
3. **表单草稿与详情视图切换**：新版原型需演示保留草稿、返回与焦点路径（Task 3 验收）。
4. **假数据和未实现能力**：所有演示值与不可用动作明示，不把原型点击效果当真接口（Task 3 验收）。
5. **浏览器环境不可用**：截图/交互门不通过时该批状态只能记“待视觉验收”，不得宣称完成（Task 3、4 验收）。

---

## File Structure

| 文件 | 职责 |
|---|---|
| `.specs/v28-ui-redesign/INVENTORY.md` | 页面族、原型变体、真实路由及文档条款对照；只记录实测 |
| `.specs/v28-ui-redesign/UI-SYSTEM.md` | 顶层交互规则、页面模板、状态与响应式规则、品牌方案选择记录 |
| `.specs/v28-ui-redesign/BATCHES.md` | 评分、依赖、批次范围与逐批验收线 |
| `.specs/product-design/prototype/` | 代表页新版可点击原型；保留旧版对照与演示数据声明 |
| `.specs/v28-ui-redesign/TEST.md` | 原型链路、桌面/窄屏、键盘和文档对照的真实验证记录 |
| `STATE.md` | 当前设计批与代码批的真实状态 |

### Task 1: 全站页面族与产品口径盘点

**Files:**
- Create: `.specs/v28-ui-redesign/INVENTORY.md`
- Read: `.specs/platform-evolution/RULINGS.md`, `.specs/product-design/PRODUCT-DESIGN.html`, `.specs/product-design/prototype/`, `frontend/src/App.tsx`, `frontend/src/pages/`, `STATE.md`

**Interfaces:**
- Produces: 每行包含 `family / user_job / product_section / prototype_variants / route / React_owner / capability_state / mismatch / priority_inputs` 的页面族矩阵，供 Task 2–4 使用。

- [ ] **Step 1:** 用 `rg --files` 重新计数原型 HTML、页面文件和可达路由，在 `INVENTORY.md` 写明命令、日期和计数口径。
- [ ] **Step 2:** 按主档 §6、RULINGS 和 App 路由逐族填矩阵，分清一级页、详情变体、元页和已裁撤入口；每个偏差附具体文件/条款。
- [ ] **Step 3:** 复核矩阵覆盖所有当前可达入口和原型族；`python3 scripts/proto_parity_check.py --strict` 的结果作为现状证据，不能代替语义核查。
- [ ] **Step 4:** 仅提交本任务工件，提交信息 `docs(ui): inventory page families for redesign`。

### Task 2: 顶层交互规则与视觉系统

**Files:**
- Create: `.specs/v28-ui-redesign/UI-SYSTEM.md`
- Read: `.specs/v28-ui-redesign/INVENTORY.md`, `.specs/v28-ui-redesign/DESIGN.md`, `frontend/src/styles/tokens.css`, `frontend/src/styles/ui.css`, `.specs/product-design/prototype/assets/base.css`

**Interfaces:**
- Consumes: Task 1 页面族矩阵。
- Produces: 5 类页面模板（工作台/列表/详情/时间线/画布）、状态矩阵、导航/动作层级、响应式/键盘规则，以及供用户选择的 3 个品牌视觉方案；用户选定后补最终 token、字体和标记规范。

- [ ] **Step 1:** 逐条映射设计稿八条规则和主档 §6.0 公共纪律到模板与组件，明确每种模板首屏状态、主动作和证据入口。
- [ ] **Step 2:** 用真实页面内容制作 3 个可比较的视觉方向，均符合“专业、冷静、未来感”；展示同一代表任务场景，标明色彩/字体/密度差异和取舍。
- [ ] **Step 3:** 请用户选择视觉方向；把选定色板、字体、标记、小尺寸与对比度规则写入 `UI-SYSTEM.md`。未选定前不得改全局 CSS token。
- [ ] **Step 4:** 审查现有 `var(--*)` 引用和 token 定义，列出无定义变量与迁移规则；不在本任务修改产品代码。
- [ ] **Step 5:** 仅提交本任务工件，提交信息 `docs(ui): define AgentFlow interaction and visual system`。

### Task 3: 代表流程的新版可点击原型

**Files:**
- Modify: `.specs/product-design/prototype/projects.html`, `.specs/product-design/prototype/board.html`, `.specs/product-design/prototype/agent-detail.html`, `.specs/product-design/prototype/automations.html`, `.specs/product-design/prototype/canvas.html`
- Create: `.specs/product-design/prototype/assets/v28.css`（仅新版页面引入，避免其余原型在本批意外变形）
- Create: `.specs/v28-ui-redesign/TEST.md`

**Interfaces:**
- Consumes: Task 1 矩阵、Task 2 已选品牌方案与 5 类模板。
- Produces: 上述 5 页分别验证列表、工作台、详情、时间线、画布模板，覆盖创建/处理/查看证据的代表任务链路，展示正常、空、错误、无权限与窄屏状态；原型链接可在同一演示宇宙中点通。

- [ ] **Step 1:** 将这 5 页对应的主档条款、现状偏差和交互目标登记到 `TEST.md`；若 Task 1 发现其中一页已裁撤，先修订本计划再动原型。
- [ ] **Step 2:** 先重画原型的首屏信息层级与导航，再补完整状态和关键点击路径；所有演示数据标识、未实现能力和危险操作后果显式可见。
- [ ] **Step 3:** 在真实浏览器验证桌面与窄屏的首屏、无横向整页滚动、焦点顺序、键盘页签/抽屉和跨页返回；将截图、操作路径与结果记入 `TEST.md`。浏览器环境阻塞时记录原因并保留任务未完成状态。
- [ ] **Step 4:** 运行原型链接/一致性检查和 `git diff --check`；仅提交原型与验证记录，提交信息 `design(ui): redraw representative AgentFlow flows`。

### Task 4: 按规则确定代码批次与回写状态

**Files:**
- Create: `.specs/v28-ui-redesign/BATCHES.md`
- Modify: `STATE.md`

**Interfaces:**
- Consumes: Task 1 的偏差与优先级输入、Task 2 设计系统、Task 3 原型验证。
- Produces: 每批明确页面族、用户任务、依赖、原型文件、React 文件、测试与浏览器验收线；下一批可以独立写实施计划。

- [ ] **Step 1:** 给每个页面族记录四项排序依据：文档偏差、任务频率/阻塞、组件复用、风险/依赖；写明理由，不能仅给主观总分。
- [ ] **Step 2:** 以完整用户流程为边界切批，并列出每批的“原型 → 代码 → 状态 → 浏览器验收”交付清单；首个代码批必须包含公共壳层/token 与代表页，避免旧新品牌并存无归属。
- [ ] **Step 3:** 更新 `STATE.md`，如实记录本基础批通过项、浏览器验证状态、未提交的 v27 工作与下一代码批；运行 `git diff --check`。
- [ ] **Step 4:** 提交本批工件，提交信息 `docs(ui): sequence full-site redesign batches`；随后为首个代码批编写单独实施计划，不把全站 39 个页面塞进一份代码计划。

## Self-Review

- 设计稿的范围、八条规则、品牌方向、原型与代码同步、分批准则分别由 Task 1–4 覆盖。
- 视觉方案需用户选择，已设在 Task 2 的明确门；Task 3 不会在方案未定时动原型。
- 浏览器环境是硬验收门；无法运行时如实挂账，不以 TypeScript 或 jsdom 替代。
- 本计划产出设计基础批与代表原型；全站代码实现由 `BATCHES.md` 切成后续独立计划，任务持续至各批完成。
