# 工作区成员生命周期设计

## 目的

补齐 Mutica 已有的工作区成员管理：owner/admin 能维护成员角色和移除成员；任意成员可退出；任何路径都不能让工作区失去最后一个 owner。

## 当前情况与约束

- AgentFlow 已有 `WorkspaceMember`，角色字段使用 `owner`、`admin`、`member`，但只有列出和添加接口。
- Mutica 的 `/members/{memberId}` 提供 PATCH/DELETE，`/leave` 允许成员退出；owner 数量不能降为零，只有 owner 能授予或撤销 owner。
- workspace 行锁串行化角色变更和移除，避免并发请求同时通过最后 owner 检查。
- 移除成员只撤销该 workspace 的成员资格，不删除 workspace 任务、聊天、审批、运行或交付历史。AgentFlow 的 Project/Team/Agent 等资源当前没有 workspace 外键；其访问继续由各自 owner/public/member ACL 管理，不推断 workspace 归属。

## 采用方式

保留现有 API/ORM 结构，新增 PATCH、DELETE 和 leave 路由；使用 workspace 行锁和事务保护角色与最后 owner 不变量。另一种方式是先将所有资源改为 workspace-owned 后再做成员管理，范围过大且会混淆现有 owner/public 权限，不符合本阶段先补齐当前成员 ACL 的边界。

## 行为

- GET 成员列表和添加成员响应暴露稳定的 membership `id`，管理端据此寻址。
- PATCH 只接受 owner/admin/member。普通 member 不能管理成员；admin 不能变更 owner 或授予 owner；只有 owner 可移交/撤销 owner。
- demote/remove/leave 不能移除最后一个 owner。非 owner 成员可自行退出。
- DELETE 与 leave 提交 membership 移除后，workspace 请求立刻按既有 membership guard 拒绝；历史 workspace 数据保留。
- UI 在当前工作区管理弹窗展示成员、角色、添加/移除和退出入口，并依据当前角色隐藏不可执行操作；最终授权仍由服务端判定。

## 验收

- 隔离 MySQL HTTP 测试覆盖 role 权限、admin 限制、last-owner 并发保护、移除后 workspace API 拒绝访问、退出和历史保留。
- 前端组件/浏览器验证管理弹窗、角色变更、成员移除、退出后切换可用 workspace。
