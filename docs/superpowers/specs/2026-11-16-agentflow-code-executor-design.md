# AgentFlow 代码任务执行器设计

## 目的

让项目任务能够在被明确授权的 DSh/Codex 执行机器上使用项目代码资源，创建隔离工作区，持续输出运行事件，并把可审查的变更结果交回任务详情。现状中的本机 CLI 普通对话和任务文字回复继续工作，但不再被当作项目代码执行已完成。

## 现状与约束

- `RuntimeRegistry` 当前是 daemon 心跳/CLI 发现目录，`AF_DAEMON_TOKEN` 是全局共享 token；不能据此认定某台机器有权领取任意用户任务。
- Agent 只保存 CLI 名称；不能选择多台同 CLI 机器中的具体执行器。
- `WorkItemRun` 和 `WorkItemRunLease` 已提供持久运行账本和本地 worker 租约；任务 worker 当前在 Web 服务进程中经 `ChatService` 执行。
- `ProjectResource` 目前只存已校验的 Git URL/ref，未 checkout；不允许把浏览器提交的任意本机路径直接交给服务端执行。
- Mutica 的 DSh 插件依赖 Mutica daemon、`mat_` 任务凭证和 Mutica API；其事件、取消和 worktree 生命周期可作参考，但不能直接复用其认证或任务 API。
- AgentFlow 的外部工具与资源权限必须始终由原始调用者授权；执行器身份只证明机器身份，不能给 Agent 或 daemon 提权。

## 目标

1. 每台执行机器有独立、可撤销、服务端只保存摘要的身份凭证；心跳字段不能伪造另一个机器的执行权。旧共享 token 只保留发现能力。
2. 只有机器能真实领取并执行任务后，Agent 才可绑定具体在线执行器；之前不展示可执行绑定选项，避免把发现伪装成派发。未绑定 Agent 保持现状；绑定任务离线时排队，不改派到别的机器。
3. 领取使用原 `WorkItemRun`，原子租约和 fencing token 防重复/过期 worker 写回；取消、心跳、事件、成功/失败回传均按运行与领取权校验。
4. 执行凭证范围限定到发起用户、Agent、任务/会话、项目和可用工具；执行中再次检查资源可见性及 Agent 可运行性。
5. Git 资源只由执行机器在受管理目录中 checkout；使用任务级 Git worktree 隔离。代码产物以分支/commit/diff 元数据进入 run 详情，平台不自动 merge 或 push。
6. worktree 创建/清理失败必须可见且保留数据指针；禁止静默退回原目录写入。
7. 对 DSh 与 Codex 分别做真实端到端验收，包括进度/取消、失败、重启后租约恢复、文件 diff 和权限撤回。

## 非目标

- 不把 DSh/Codex 的模型登录凭据上传平台。
- 不在 Web 服务进程中按用户提交的路径或 Git URL 直接执行 Git/CLI。
- 不自动合并、推送远端分支或创建 PR；这些动作需要明确的后续人类审批功能。
- 不改写普通聊天目前的运行方式；聊天项目代码工作区续跑作为独立后续阶段，不冒充任务代码执行。

## 实现方向与取舍

### A. 独立 AgentFlow daemon 协议（采用）

在现有 daemon 上增加机器身份认证和 AgentFlow 专属 claim/lease/cancel/event/result 协议；运行时只领取绑定给自己且已通过调用者授权的 run。优点是执行身份、工作区、权限和任务回传属于 AgentFlow 的明确边界，适用于 DSh 与 Codex。成本是需要真实实现 server/client 协议与短期任务凭证。

### B. 直接复用 Mutica DSh runtime 插件（不采用）

该插件的任务凭证、工具 API、session/工作目录契约均属于 Mutica。将其接入 AgentFlow 仍需替换认证和服务端 API，实际不是直接复用；且不能覆盖 Codex。仅参考其 framing、事件和 DSh 生命周期处理。

### C. 仅在 AgentFlow Web 主机执行（不采用）

可较快在本机创建 worktree，但无法把 Agent 绑定到用户选择的远端运行机器，也无法满足运行时离线排队与多机器领取；让服务进程直接访问用户目录还有越权和数据隔离风险。

## 主要接口边界

- 管理面：拥有者/管理员注册和撤销执行器；运行时列表返回执行器 ID、CLI、能力和在线状态，绝不返回 token 或二进制路径。
- Agent 配置：可选 `runtime_registry_id`，保存时确认该执行器属于当前工作区/拥有者、支持 Agent 运行时和所需能力；既有未绑定 Agent 不自动绑定。
- 执行面：daemon 带机器凭证领取指定执行器的 queued run；claim 响应带短时 run 凭证、fencing token、最小上下文和取消/事件上报地址。服务端基于原始 `originator_id` 实时装配并校验可见上下文。
- 回传面：heartbeat 延长租约；events 按序写入 run 事件；complete/fail 以 fencing token 幂等终结；过期或撤销的 worker 回传被拒绝。
- 工作区：项目资源以资源 ID 引用。daemon 使用本机受控 workspace root，验证 URL/路径及符号链接边界，在每个任务创建独立 worktree。用户不能把任意服务器路径传给 daemon。
- 结果：run 存储分支、commit、diff 摘要/受控产物引用；原始 diff 与日志需设置大小限制、权限检查和保留策略。

## 分阶段交付

1. **执行器身份**：机器级凭证生命周期、可信心跳、旧发现记录隔离和撤销测试；此阶段不开放 Agent 绑定或任务领取。
2. **任务租约与绑定协议**：Agent 绑定具体执行器、queued run 定向领取、claim fencing、续约、取消和幂等终结；离线时保留 queued。
3. **受限执行上下文**：短时任务凭证、用户权限重检、事件账本和工具/API 身份串接。
4. **项目 Git 工作区**：daemon 管理的 workspace root、checkout/ref、安全 worktree、清理与冲突处理。
5. **产物回传与 UI**：run 详情展示实时进度、分支、变更文件和可审查 diff；失败保留 worktree/回执。
6. **真实验收**：DSh、Codex 各跑 HTTP/daemon/worker 隔离链，覆盖跨用户拒绝、撤权、离线、重复领取、租约过期、停止、失败保留和最终 diff；与现有本机 worker、聊天及团队派发做回归。

## 验收条件

不能以“daemon 在线”“run 创建成功”“Agent 回复了代码文字”作为完成证据。必须真实证明绑定机器领取正确任务、未绑定机器领取不到、其他用户不可读写任务、停止能中断执行、失联租约不会由旧 worker 覆盖、项目代码从指定 ref 开始、变更以可审查产物返回，且不自动改动原工作副本或远端分支。
