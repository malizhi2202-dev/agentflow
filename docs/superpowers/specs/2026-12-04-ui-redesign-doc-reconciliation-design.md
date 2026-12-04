# 三端重设计文档整合设计

## 意图

为 AgentFlow 当前三端 UI 重设计建立一套清楚、可信的文档入口，让读者能区分最新版界面基线、既有产品设计、当前代码事实、实施建议与交付状态，减少同一信息在多个过期入口中冲突。

## 成功标准

- 从仓库首页、会话指令和 `docs/` 导航均能找到三端冻结原型及其当前实施状态。
- 明确旧产品设计文档与三端重设计的适用范围，不把旧原型标为三端最新版，也不误称其产品能力全部失效。
- 全栈蓝图清晰标注“代码已实现 / 部分实现 / 计划”，并以代码核验结果为准。
- 不移动或删除历史文档，不修改三端冻结清单列出的四个基线文件。
- 本轮只整合文档，不改产品代码，不声称未验证的功能可用。

## 当前发现

- `CLAUDE.md`、`README.md` 和 `.specs/product-design/INDEX.md` 仍把旧版 v20/v24、127 页原型列作当前入口。
- `.specs/ui-redesign-tri-platform/` 有冻结清单、设计系统和三端交互原型，但缺少目录级总入口。
- `docs/fullstack-development-blueprint.md` 已引用冻结基线，但同时包含源码现状和未来改造动作；现有未提交代码已实现同步状态、部分共享运行时与客户端端态能力，前端三端壳层尚未接入 `App.tsx`。
- `STATE.md` 最近更新时间为 2026-11-30，未记录本轮三端重设计代码与文档状态。

## 实现状态核验口径

用户要求结合当前代码，因此本轮以 **2026-12-04 当前工作区源码快照** 为代码事实源，包含尚未提交的改动；每一项须标注「工作区未提交」，不得表述为已合并、已部署或已验收。状态应由源码核对支撑；没有测试/运行证据的项目不得标为“已验收”。

## 方案

1. **只增加一个总索引**：改动小，但 `README.md`、`CLAUDE.md` 和旧索引仍会指向过期基线，继续制造冲突。
2. **把旧文档物理合并或移动**：表面集中，但会破坏历史路径、相对链接及现有知识产物引用，也会模糊各文档原有职责。
3. **建立事实源层级并校准入口（推荐）**：不搬迁内容；在三端重设计目录新增 README/实施状态索引，更新现有文档地图与蓝图状态标记，并在 `STATE.md` 记录最新进度。此方案符合项目的历史保留纪律，也能让每类事实保持单一归属。

## 建议的事实源职责

- 三端重设计的视觉、页面和交互目标：`.specs/ui-redesign-tri-platform/` 冻结文件。
- 更广泛的既有产品概念和能力：`.specs/product-design/PRODUCT-DESIGN.html`；它继续有效，但不再充当三端最新版视觉原型入口。
- 现行平台裁定：`.specs/platform-evolution/RULINGS.md`。
- 代码实现状态：实际源码 + `STATE.md` 的跨会话状态摘要；文档目标不能代替实现证据。
- 本轮实施拆解与差距：`docs/fullstack-development-blueprint.md`，其中目标项与已实现项须明确分栏或标注。
- 导航与文档用途：仓库 `CLAUDE.md`、`README.md`、`docs/README.md` 指向以上唯一归属。

## 范围与边界

计划更新 `.specs/product-design/INDEX.md`、仓库 `CLAUDE.md`、`README.md`、`docs/README.md`、`docs/fullstack-development-blueprint.md` 与 `STATE.md`；新增 `.specs/ui-redesign-tri-platform/README.md`。仅做事实核对、入口整理、状态标记和去重指针。

冻结的 `DESIGN-SYSTEM.md`、`FREEZE-MANIFEST.md`、`prototype/index.html`、`prototype/styles.css`、`prototype/app.js` 保持原样。历史需求包、`RULINGS.md`、`ROADMAP.md`、`TOPICS.md` 不重写；发现新的产品裁定需求时另行处理。本轮不更新实现计划本身的功能范围，也不改任何前后端代码。

## 仍由执行者判断的细节

- 新增 README 采用简短导航和“已实现 / 部分实现 / 未接入”矩阵，不复制设计正文。
- `STATE.md` 只新增本轮最新状态，不重写历史工作记录或长期交付目标。
- 文档日期统一使用会话日期 2026-12-04；涉及数量与迁移版本时注明这是工作区源码扫描口径，并保留未提交状态说明。

## 执行记录

- 2026-12-04：依据用户“先整合文档”的明确请求，采用方案 3；当前代码状态按当日工作区源码记录，保留未提交标记。
- 现行需求入口为 `.specs/ui-redesign-tri-platform/REQUIREMENTS.md`；正式导航与差距表见三端 README、产品 INDEX、`docs/README.md`、全栈蓝图、README/README.en、CLAUDE 与 STATE。
- 本轮按后续明确要求扩展为“保留旧档、加版本指针、整合现行需求”：新增 `.specs/ui-redesign-tri-platform/REQUIREMENTS.md` v1.0；在 `RULINGS.md` 增加 R10-1 并将旧 UI 裁定标记为被取代；给 v24 产品档/旧 127 页原型/v28 UI 设计与计划加历史说明；更新中英文首页与文档索引，并标注团队/资源关系文档的适用范围。

- 冻结四文件哈希复核与清单一致；未改产品代码；未运行产品测试或浏览器验收。
