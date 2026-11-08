# REQUIREMENT：v27 UI 信息架构与大页分栏优化

- **Change ID**：`v27-ui-polish`
- **关联**：`@.specs/v27-ui-polish/CHANGE.md`；沿用 `@.specs/v26-agent-ui/`

## 用户故事

- **US-1**：作为项目成员，我希望在 Teams 的小队 tab 中管理小队指派，避免在两个页面间重复寻找。
- **US-2**：作为平台用户，我希望主导航只保留可达页面，避免无效入口和陈旧视图路由。
- **US-3**：作为自动化/项目操作者，我希望按任务分区切换大页内容，方便聚焦且保留当前页面数据与草稿。

## 验收准则（AC）

### AC-1 · 小队入口归并
- **Given** 用户打开 Teams 页面
- **When** 切换至小队 tab
- **Then** 能完成既有小队列表与指派操作，且侧栏无重复“小队中心”入口，`SquadsPage` 不再存在
- **验证方式**：Teams 与导航回归用例

### AC-2 · 不可达视图清理
- **Given** 导航视图分发器
- **When** 检查旧 key `home/detail/specs/runtime/workflow/roles/docs/templates`
- **Then** 它们不再有死分支、专属 import 或仅供其使用的页面文件；引用检索无漏删；parity strict exit 0
- **验证方式**：导航测试、`rg` 引用检查、`python3 scripts/proto_parity_check.py --strict`

### AC-3 · Automations 分栏
- **Given** 自动化中心已有 9 节与交互
- **When** 用户切换顶层 tab
- **Then** 9 节按清单/配置/触发器/账本/治理分组可达，原有操作与错误提示保留，切换不清空正在编辑的本地草稿
- **验证方式**：Automations 页面用例、TypeScript 检查

### AC-4 · ProjectDetail 分栏
- **Given** 项目详情页存在概览、对话、Agent 等内容
- **When** 用户切换顶层 tab
- **Then** 现有功能均可达，返回与 Agent 导航行为保持，页面数据不因切换而重复加载或丢失草稿
- **验证方式**：ProjectDetail 页面用例、TypeScript 检查

## 范围切分

### v1（本次必做）
- AC-1、AC-2、AC-3、AC-4。

### v2（下一轮考虑）
- 对剩余未分栏的长页面做可用性盘点；如有证据再单独立 change。

### out（永远不做）
- 在此 change 中改后端权限、API 契约或重新设计全站品牌视觉。

## 非功能性需求

- **性能**：切 tab 不引入额外依赖或重复拉取。
- **可访问性**：tab 有可见焦点、键盘方向键/Home/End 导航和正确 tab/tabpanel 语义。
- **安全**：权限仍由服务端负责，前端只呈现现有数据。
- **兼容性**：沿用项目当前支持的现代浏览器。
- **可观测性**：无新增要求。

## 依赖与假设

- v27 三项范围来自 STATE 中 2026-10-26 用户裁定；本 change 仅把已有范围展开为可执行工件。
- 复用 v26 pane/tab 模式与项目已有的页面 store/API，不改接口。
