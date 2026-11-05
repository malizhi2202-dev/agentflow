# T01 环境与身份边界证据

## Task status

**BLOCKED** — T01 已完成仓库侧隔离边界准备，未启动服务、数据库、登录或业务探针；不得释放 W1。

## Environment and authorization

- 批次：`T01-20261105-01`。
- 仓库提交：`870bfaf6`（承接 `e315db97` 的合并提交）；工作分支：`agent/agent/mali-6-1b5606ac2741-283a85ca5247`。
- 授权记录：issue 评论 `01a1a677-225b-7a8f-88f7-bec7a7e9a6f6` 授权隔离环境验证并要求期限结束删除；评论 `01a1a78e-cbb2-784a-b05b-3e6e361db1d3` 批准现存 `agentflow` schema 用作隔离测试库。TASK 中记录环境地址 `192.168.36.129` 为用户确认的非线上环境。
- 未验证实际服务版本、运行时数据库连接目标及 schema 身份：本轮没有读取进程环境/命令行或凭据，也没有连接服务或数据库。仅有 schema 授权不能证明运行中的服务确实连接到该隔离 schema。
- 具体阻塞项：尚无可核验的只读数据库身份/授权映射、只读业务日志访问路径/身份，以及五类身份在目标环境中的实际系统角色和项目授权。获取这些证明若需读取凭据或触及未授权资源，必须先由资源 owner 提供安全的只读访问方式及授权证据；本工件不请求或记录凭据值。

## Synthetic identities and effective permissions

| 标签 | 需求映射 | 目标环境实际身份/角色/项目权限 | 状态 |
|---|---|---|---|
| `guest` | 访客，保持未登录，不创建账号 | 未验证 | BLOCKED |
| `admin` | 管理员，使用带批次前缀的合成账号 | 未验证；账号未创建 | BLOCKED |
| `owner` | 负责人，使用带批次前缀的合成账号 | 未验证；账号未创建 | BLOCKED |
| `participant` | 获授权参与者，使用带批次前缀的合成账号 | 未验证；账号未创建 | BLOCKED |
| `operator` | Agent/运行时操作者，使用带批次前缀的合成账号 | 未验证；账号未创建 | BLOCKED |

这些标签来自 `REQUIREMENT.md`，不能代替目标系统权限核验。未创建账号、项目或业务数据。

## Storage and evidence boundaries

| 项目 | 实际检查 | 结果 |
|---|---|---|
| `.logs/` | 创建前 `test -e` 为 false；创建后 `stat` 显示当前执行用户所有、模式 0700 | 本次业务日志专用目录已准备；尚无本次日志。既有日志未触碰 |
| `.acceptance-raw/web-delivery-acceptance/T01-20261105-01/` | 创建后目录及父目录均为当前执行用户所有、模式 0700；本次原始文件数为 0 | 边界满足；未生成 HAR、截图、响应或逐请求日志 |
| `.gitignore` | 已加入 `.acceptance-raw/web-delivery-acceptance/T01-*/`；`git check-ignore -v` 对验证样例命中此规则 | 通过 |
| 工件/原始件分离 | 脱敏结论只写入本文件；原始目录中没有文件 | 通过 |
| 保留期限 | 用户要求测试完毕即删除；本次未启动探针，没有可留存的原始材料 | 本批原始证据清理后不保留；后续批次仍须在执行前记录期限 |

## Probe, scan, and cleanup record

| 项目 | 命令/检查 | 退出码/输出 | 结论 |
|---|---|---|---|
| 当前基线 | `git status --short --branch`; `git rev-parse HEAD` | HEAD 为 `870bfaf6`；原有未跟踪 `.multica/`、`AGENTS.md` 保留 | 通过；未覆盖或清理它们 |
| 批次目录权限 | `stat -c '%A %a %U:%G %n' .logs .acceptance-raw .acceptance-raw/web-delivery-acceptance .acceptance-raw/web-delivery-acceptance/T01-20261105-01` | 四个目录均为 `drwx------ 700 malizhi:malizhi` | 通过 |
| 原始目录忽略 | `git check-ignore -v .acceptance-raw/web-delivery-acceptance/T01-20261105-01/probe.har` | `.gitignore:26:.acceptance-raw/web-delivery-acceptance/T01-*/ ...`；退出码 0 | 通过 |
| 原始件扫描 | `python3 scripts/acceptance/check_evidence.py --task T01` | 证据结构有效；当前批次原始文件 0；未发生 OCR/敏感值扫描 | 通过（无文件可扫描，不代表业务探针已通过） |
| 业务健康/权限探针 | 未运行 | N/A | BLOCKED：目标服务、数据库只读身份/权限、日志只读身份/路径及实际角色授权尚未核实 |
| 合成数据创建 | 未运行 | N/A | 未创建账号、项目或测试数据 |
| 原始材料清理 | `rmdir .acceptance-raw/web-delivery-acceptance/T01-20261105-01 .acceptance-raw/web-delivery-acceptance .acceptance-raw` | 仅在目录为空时执行；执行成功，退出码 0 | 本批空目录已清理；无原始文件需要删除；`.logs/` 与脱敏工件保留 |
| 清理后确认 | `test ! -e .acceptance-raw/web-delivery-acceptance/T01-20261105-01` | 退出码 0 | 本批原始证据路径不存在 |

未启动任何业务探针。缺少授权/身份边界证明前，不执行网络请求、数据库读取、登录或日志读取。

## Decision

T01 当前为 **BLOCKED**。仓库侧目录权限、忽略规则及空原始目录清理记录可核；隔离服务/schema 的运行时身份、数据库和日志只读授权、五类身份的实际权限未核实。没有原始证据，因此本轮没有可脱敏结果。保持不通过，不进入 T02/W1。

## Cross-task lesson check

- 已查阅 L-002：其提醒集成测试不得落到环境中偶然存在的已迁移库。本次与之的差异是尚未启动集成测试或请求；必须先拿到可证明连接到获批 `agentflow` 隔离 schema 的只读访问，再做真实探针，不把本地 SQLite/测试 fixture 当作目标环境证据。
- 已查阅 L-009：本次不启动服务进程，不触发端口占用/遗留进程风险；后续若需启动服务，先核端口和精确子进程归属。
- 已查阅 L-014：本任务不执行 schema 迁移或写库；若后续验收涉及 MySQL 数据状态，只对已批准的目标 schema 取证，不以 SQLite 结果替代。
- 已查阅 L-001：本次显式暂存/合并文件并保留 `.multica/`、`AGENTS.md` 未跟踪内容；本任务仍仅由当前工作树单写。

## Handoff checkout recheck (2026-11-05)

已在本次可交付工作树快进承接提交 `4717055bbad52cbdeeef0485520aaef402656fce`；该提交是原 HEAD `347e9a01` 的后代，未重写两侧历史。快进后 `git status --short --branch` 仍显示原未跟踪 `.multica/`、`AGENTS.md`，二者未改动。

本次对隔离目标只做了不涉及凭据的静态/本地边界核验，没有连接 `192.168.36.129`、读取数据库或业务日志、登录或发起业务请求：

| 核验项 | 本次观察 | 判定 |
|---|---|---|
| 获批目标 | issue 授权范围为用户确认的非线上 `192.168.36.129` 上 `agentflow` schema | 授权范围已记录；本次未验证该实例当前归属或运行服务实际 schema |
| 安全数据库访问 | 仓库仅说明运行目标由 `DATABASE_URL` 提供；未提供不暴露凭据的只读连接注入方式、只读主体身份或只读 grant 证明 | 缺少安全只读访问方式及权限证据；未尝试连接 |
| 日志范围 | TASK 指定项目内 `.logs/`；本次 `test -e .logs` 退出码 1，目录不存在；未提供可读取的既有业务日志目录及只读主体 | 无日志内容/范围可供核验；未创建目录或读取其他日志 |
| 合成身份 | 需求标签为 `guest`、`admin`、`owner`、`participant`、`operator`；本次没有安全登录/身份注入方式，也没有目标环境实际角色和项目授权映射 | 五类实际权限均未验证；未创建账号 |
| 原始材料路径 | 本次工作树未执行探针，未生成原始材料；未创建原始目录 | 无材料可扫描或清理 |

本次真实 T01 verify：`python3 scripts/acceptance/check_evidence.py --task T01` 输出 `OK: T01 evidence record is structurally valid; task remains BLOCKED`，退出码 0；`git diff --check` 退出码 0。该校验仅证明工件结构和忽略/扫描规则可用，不证明目标实例、日志访问或任何身份权限通过。以上缺项未补齐前，T01 保持 **BLOCKED**，不运行健康/权限探针，不释放 W1。
