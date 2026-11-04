---
name: AgentFlow
description: 中性、紧凑、以任务和证据为中心的工程控制台；延续现有视觉体系。
baseline:
  pattern: "既有 table-crud / dashboard 页面模式"
  system: "既有 AgentFlow 控制台"
  deviation: "只调整信息分组和页内导航，不改色彩、字体、组件皮肤或壳层。"
colors:
  brand: "沿用 frontend/src/styles/tokens.css"
  bg: "沿用 frontend/src/styles/tokens.css"
  surface: "沿用 frontend/src/styles/tokens.css"
  text-primary: "沿用 frontend/src/styles/tokens.css"
  border: "沿用 frontend/src/styles/tokens.css"
typography:
  display: { fontFamily: "沿用项目字体", fontSize: "沿用", fontWeight: 600, lineHeight: 1.2 }
  headline: { fontFamily: "沿用项目字体", fontSize: "沿用", fontWeight: 600, lineHeight: 1.3 }
  title: { fontFamily: "沿用项目字体", fontSize: "沿用", fontWeight: 600, lineHeight: 1.4 }
  body: { fontFamily: "沿用项目字体", fontSize: "沿用", fontWeight: 400, lineHeight: 1.5 }
  label: { fontWeight: 500, textTransform: none, letterSpacing: "沿用" }
  mono: { fontFamily: "项目 mono token" }
spacing: { xs: "沿用", sm: "沿用", md: "沿用", lg: "沿用" }
rounded: { sm: "沿用", md: "沿用", lg: "沿用" }
motion: { ease-out: "沿用现有 CSS", duration-fast: "沿用", duration-base: "沿用" }
shadow: { hover-lift: "无新增", card-lifted: "无新增" }
---

# UI Design：AgentFlow v27

## 0. 视觉语汇对齐

### 0.1 观察报告

- Token 源：`frontend/src/styles/tokens.css` 与 `frontend/src/styles/ui.css`。
- 视觉以低装饰中性表面、细分隔线、紧凑表格/卡片为主；操作状态用既有 chip 语义色。
- 交互复用现有按钮、tab、panel、section-title 语义，不引入新动效。
- 图标沿用 lucide-react；文案维持中文工程向。

### 0.2 用户校准结论

- 本 change 沿用此前已接受的 AgentFlow 控制台风格；不重新征询风格选择。

### 0.3 应用策略

- 沿用全站 token、壳层和控件。
- 延伸仅限页内 tab/分栏与内容分组。
- 不打破既有视觉语汇。

## 1. 美学北极星

延续工程控制台的中性、信息密度优先风格；让长页面更容易扫描和定位，同时保持现有数据与操作语义。

## 2. 设计问题

- **目的**：帮助自动化与项目操作者快速定位配置、运行和协作信息。
- **调性**：极简、工程向；沿用现状。
- **约束**：React 现有组件；键盘可用；不改全局视觉 tokens。
- **差异化**：分栏只改变定位方式，现有任务信息和工作状态保持连续。

## 3–5. 颜色、字体、间距、圆角、动效

全部沿用当前设计 token，不引入新色值或尺寸。

## 6. 关键组件规约

- Tab 使用现有视觉语义，显示选中态、焦点态，支持方向键/Home/End。
- Panel/section-title 沿用当前密度和标题层级；页面名仍由壳层承担。
- 内容切换时不以动画代替反馈，也不隐藏错误或空态。

## 7. 占位符策略

不新增图片、假数据或装饰性占位内容；数据缺失沿用真实空态。

## 8. 反 slop 自检

没有渐变大背景、玻璃卡片、emoji 图标、伪造统计或无功能按钮；不新增依赖。
