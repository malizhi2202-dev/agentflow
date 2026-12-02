# T09 CLI 与 Desktop 语义核对进度（2026-11-29）

基准 Mutica commit：`757732a205239357e8893ffbf20b8cb465bc1a83`（核对时要求工作树 clean）。本记录是静态源码盘点，不代替 AgentFlow 行为测试，也不构成交付通过。

## CLI 命令树：已完成的静态核对

新增 `CLI-SEMANTICS.md` 与 `scripts/build_mutica_cli_semantics_index.py`，从 Cobra 命令声明和 `AddCommand` 注册关系生成可复查命令树，再对照 `ENTRYPOINTS.md` 的 21 个根命令映射。

- 固定版本声明与挂载结构：195/195 个可达节点一致。
- 嵌套 `Use` 声明：173 个，其中 16 个仅是无独立 handler 的 group/container，157 个是有 handler 的子命令动作。
- 根层命令：21 个；其中 5 个有 handler。按“有 handler 的动作”计数是 157 + 5 = 162；另有 16 个仅作分组的容器。
- 这解决了“173 个都是待审可执行命令”的错误口径。索引校验只能证明树结构和源锚点，不证明产品行为等价。

## 已进行的 CLI 源码语义初审

以下初审根据 Mutica 固定版本中的 handler、API 调用与可见 ACL/副作用路径完成；AgentFlow 双边逐叶映射、数据库/运行时行为验收和签核仍未完成。

| 命令族 | 源码初审覆盖 | 初审发现的关键行为/边界 | 尚未完成 |
|---|---|---|---|
| `issue` / comments / subscribers / metadata | list/get/create/update/assign/status/reorder、评论 CRUD/resolve、订阅、run/messages/usage、rerun/cancel、labels、metadata、timeline、custom properties | 共用 workspace member 门禁；任务/评论另有对象 ACL。评论编辑可取消旧触发运行并重排提及；删除保留回复墓碑；任务 cancel 会中断 daemon run；reorder 走 GET 后 PUT。 | 逐命令绑定 ISS/SCX/OBS 等冻结叶项；核验 AgentFlow 的评论重排、删除墓碑、停止运行和拒绝行为。 |
| `project` | list/get/create/update/delete/status/resources | 删除限制 owner/admin，并在事务中清理项目 chat context 与 scoped views。 | 逐项核对 AgentFlow 的资源关联、项目删除清理、权限和并发/失败回滚。 |
| `label` | list/get/create/update/delete | handler 有 human/workspace 门禁；删除会级联移除 issue、agent、skill 的 label 关联。 | 确定标签各对象行为分别映射到冻结叶项；对照 AgentFlow 级联与授权。 |
| `property` / issue property values | 定义 list/get/create/update/archive/unarchive；issue value list/set/unset | 定义变更要求 owner/admin，Agent 被拒绝；归档保留既有值；值写入在 issue 对象路径。 | 定义和取值写入分别映射；核验 AgentFlow 的归档保留、workspace role 与作用域。 |
| `autopilot` | list/get/create/update/delete/trigger/runs/triggers/rotate | creator、workspace owner/admin、collaborator 的读写/触发权限不同；webhook credential 默认脱敏；部分 Agent-originated write 要求 human originator。 | CLI 未暴露的 collaborator 管理、delivery/replay、run detail、cron preview/quota 等 API 要逐项判定范围；比较 AgentFlow ACL、签名密钥脱敏和运行入队语义。 |

以上列出的是已读源码行为，不能据此把对应叶项记为对齐。更细的入口表见 [`CLI-SEMANTICS.md`](../CLI-SEMANTICS.md)。

## 逐动作候选映射补记

2026-11-29 增加四份命令级审计记录：[`task`](T09-CLI-TASK-FAMILY-2026-11-29.md)、[`workspace/agent/runtime`](T09-CLI-WORKSPACE-FAMILY-2026-11-29.md)、[`project`](T09-CLI-PROJECT-FAMILY-2026-11-29.md) 与 [`chat/config/login/update/version`](T09-CLI-MISC-FAMILY-2026-11-29.md)。按完整命令字符串与生成索引作集合比对，审计记录覆盖 **162/162** 个 executable command rows，无重项、无漏项；每行动作提供候选叶项或范围外依据以及 AgentFlow 对照指针。

逐动作列表覆盖不等于完整语义对照或通过：候选 ID 仍须签核；Mutica flags/请求参数、服务端身份/ACL、错误映射、持久化/队列/本地副作用及拒绝场景仍待逐项核对。命令字符串集合由 `python scripts/check_mutica_cli_audit_coverage.py` 核验；CLI 树 `195/195` 和动作行 `162/162` 是结构/映射证据，不是行为等价证明。

## 其他 CLI 家族初审线索

对 workspace/repo/agent/skill/squad/chat/daemon/runtime/auth/user/setup/attachment 已完成首轮源路径梳理，形成下列需要进入逐叶验收账的边界：

- workspace CLI 覆盖创建/读取/成员邀请/MCP 等部分操作，不覆盖所有成员角色修改、移除、邀请接收/拒绝与离开；MCP server CRUD 的 API 权限是 owner/admin。
- repo checkout 和 `--fresh` 会操作本地 Git/worktree；`--fresh` 会删改 dirty/untracked 内容，不能只当普通 API 参数核对。
- Agent CLI 有 archive/restore，没有永久删除；Agent 环境访问有对象 owner/workspace owner/admin 限制。
- Runtime profile 的本机 executable path 与 workspace profile API 是两类状态；CLI 明确不暴露 `fixed_args`。
- daemon 多数动作是本机进程/PID/log/filesystem 操作；服务端 `/api/daemon/*` 是另一条入口，二者不能合并算作单个 API。
- attachment upload 从本地路径读取文件并与当前 task 关联；download 会写本地文件。
- PAT、`mat_` task token、`X-Agent-ID`/`X-Task-ID` 的身份上下文必须分开核验；后两个 header 不构成身份授权。

尚未完成完整 157 个 handler 的逐项副作用/参数/错误语义审查。上述是审查线索，不是 157 项签核。

## Desktop IPC 静态覆盖结果与剩余语义工作

固定版本的 Desktop IPC channel 清单已自动生成，见 [`DESKTOP-IPC.md`](../DESKTOP-IPC.md)：39 个 Main `ipcMain.handle/on` 注册均匹配到 preload channel；53 个 preload 调用和 14 个 Main→Renderer 事件列出 Main/preload/Renderer 位置。多数产品页面通过共享 HTTP API client 访问后端；本地目录选择、daemon 生命周期/状态、原生窗口/下载/通知/诊断和自动更新走 Electron IPC。静态清单已覆盖入口连接，当前剩余的是判定少量无 Renderer 调用的 bridge、确认 direct/indirect API 消费完整性，并逐动作核验输入、权限、失败/副作用和对应 80 叶项。除固定 Mutica SHA 改变外，不重复生成同一清单。

## T09 明确剩余卡点

1. **入口覆盖签核**：将 157 个 handler 动作与 5 个根 handler、Desktop IPC handlers/invokes、worker/timer/listener 纳入可检查的入口全集。命令树结构索引已完成，但命令语义和 IPC 双向覆盖未完成。
2. **语义到冻结叶项映射**：每个入口明确映射 80 个最终叶项中的哪些 ID；说明条件、角色、认证、开关、状态变更、持久化/队列/外部副作用及拒绝条件。当前 broad root-family 映射不能当逐项映射。
3. **双边核验**：对每个叶项检查 Mutica 与 AgentFlow 两端的真实 handler/worker/ACL/持久化实现；源码只读发现的相同或差异都须落到“待验/部分证据/验收通过/有意差异通过/排除”及证据链接。
4. **正式验收账**：将上述结果写入唯一 80 叶项表并建立可复核的通过数。现在正式通过记录仍为 0 条；这是记录体系未建立，不表示已经跑过的专项功能测试全都失败或不存在。
5. **最终整版验证**：T09 封口以后继续处理实现差距。全后端/全前端/离线与在线浏览器/部署健康检查只在完整交付版本冻结后跑一次；不因普通代码补丁反复重跑这组终验。

## 已经测过、当前不该重复做的检查

- `460/460` HTTP 方法/路径/handler 静态锚点核对已有证据，见 `T09-HTTP-SOURCE-ANCHORS-2026-11-28.md`；源码没有变化时不重跑来代替 handler ACL 审计。
- CLI `195/195` 命令结构校验已由生成器 `--check` 覆盖；它不会给出语义签核，除非 Mutica 固定版本或索引生成器改变，不必反复重跑产品测试。
- T15 ACL 的定向 MySQL 用例属于具体撤权修复回归，不是 T09 入口清单验收；它们只在相关代码改变时重跑。已有结果和精确边界见 `T15-ACL-SCALE-2026-11-28.md` 与 `TASK.md`。
- 不在 T09 未封口期间反复运行全量测试或部署浏览器终验；新测试必须对应未满足的叶项条件或代码变更。
