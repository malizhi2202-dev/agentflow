# Design — Team/Squad 单一实体与旧引用兼容

## 目标

团队与旧小队合并成一个可管理实体：唯一 owner、人员成员、Agent roster、leader、可见性、状态、指引、项目/任务/自动化权限都由 Team 持有。旧小队历史 ID 和旧 API 在迁移期只作为 Team 的兼容引用，不再构成第二套授权或可变业务记录。

## 现状证据

- `backend/models/teams.py` 并存 `Team` / `TeamMember` / `TeamAgentMember` 与 `Squad` / `SquadMember`。
- migration 041 将 squad 复制成 Team，migration 043 和 `team_service.team_for_squad` 再按名称、leader 或 slug 猜映射。
- 任务/调度队列保留 `squad_id`；自动化 `owner_track='squad'` 与项目负责人也保留旧小队语义。因此只改页面不能达到用户要求，直接删旧表会丢失存量引用。

## 方案

1. **仅保留双表并增加稳定关联**：实施风险较低，但 owner/成员/状态仍有两个持久写入点，违背完整合并目标，不采用。
2. **Team 为唯一授权与可变业务实体；旧 Squad 只保留不可作为独立资源的 ID 兼容层**：为 Team 增加唯一 `legacy_squad_id`；一次性迁移建立确定映射，遇到歧义时不按姓名/leader 猜合并。任务、项目、自动化等旧 squad 引用经此 ID 转到 Team。旧 `/api/squads` 入口仅将调用代理到 Team 服务，所有成员/leader/可见性/状态变更只写 Team。待读写引用、UI 和 worker 全部使用 Team 后，再通过后续可逆/可审计迁移退役兼容列/表。**推荐并采用**，兼顾用户要求的实体/权限合一和历史引用不丢。
3. **一次性重写所有数据与 FK 并立即删除 Squad 表/路由**：会破坏历史引用、旧客户端和已入队任务，恢复路径差，不能用于现有测试环境的滚动升级，不采用。

## 一致性规则

- 映射使用持久稳定 ID，不得用名称、leader、slug 作运行时授权依据。
- 已有唯一、可证明的迁移来源关系可绑定；无来源关系时保守创建隔离 Team 或阻止迁移并写清楚审计结果，不将两个实体静默合并。
- 同一来源 squad 的 owner/人类成员/Agent roster/leader/说明/状态/归档与授权结果必须可重复迁移且不丢数据；冲突保留两边数据并报告，禁止 last-write-wins。
- 旧 API、任务、项目、自动化和 worker 的请求身份仍须在每次读写时重验 Team 权限；平台管理员管理能力不变成 Agent 调用权限。
- 所有迁移及测试使用 MySQL，迁移幂等并保留历史 `squad_id` 可追溯性。

## 验收

- MySQL migration 对空库、已有 Team、多个同名/同 leader 团队、重复执行和迁移中断恢复均确定且不丢关系。
- 旧小队 deep link、旧 API read/write、团队 UI、Agent/人类 roster、owner/leader、私密/公开权限、归档和撤回权限均指向同一 Team。
- 历史任务、project lead、automation owner 和 queued runs 能解析同一 Team leader；改名不改变 ID；删除/归档门禁一致。
- 对照矩阵只有在完整 MySQL/HTTP/浏览器和运行任务链通过后才标记 aligned。
