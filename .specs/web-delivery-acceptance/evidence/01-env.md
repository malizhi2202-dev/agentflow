# T01 — 隔离验收环境与证据记录

状态：**BLOCKED，未验收；W1/T02 未解锁。** 本记录只包含本工作树本轮可复核的输出；不把历史工作树或其他批次结果折算为本次证据。

## 基线与依赖

- 开始时检查的 MALI-6 临时基线为 `9d12df41`，其批准源 `5ac0f8b6` 不为祖先且 TASK 内容不同。随后将本轮文件移入既有 MALI-16 对齐分支 `agent/align/mali-16-task-5ac0f8b6`（基线 `f9345882`）。该基线的 `TASK.md` blob 与批准提交完全相同：两者 `git rev-parse <rev>:.specs/web-delivery-acceptance/TASK.md` 均为 `703daf7be74ebaaaec5c2a35ec596b8f6928d4d4`，`git diff --quiet 5ac0f8b6 HEAD -- .specs/web-delivery-acceptance/TASK.md` → 0。该分支对齐了批准 TASK 内容；5ac 提交对象不是该分支的祖先。
- `mysqld --version` → `mysqld  Ver 8.0.46-0ubuntu0.22.04.4 for Linux on x86_64 ((Ubuntu))`。
- `python3 --version` → `Python 3.14.0`；`node --version` → `v22.23.0`。
- `command -v tesseract chromium chromium-browser google-chrome playwright`（逐项检查）→ 全部 `unavailable`。没有可用浏览器/OCR，故本轮未生成 UI 截图，也未声称完成图中文字扫描。
- 项目服务未启动；无服务/浏览器版本与批次 ID 可记录。没有读取进程环境、环境变量转储、凭据或可能含凭据的配置原文。

## 环境归属与实际探针

ISOLATED SERVICE: 未建立。
ISOLATED MYSQL/SCHEMA: 未建立。
FIVE SYNTHETIC IDENTITIES: admin/guest/owner/participant/operator 均未签发或验证。
READ-ONLY DB/LOG PRINCIPALS: 未建立。
DATASOURCE ASSOCIATION: 未建立。
RETENTION PERIOD: 未建立或批准。
EXPIRY CLEANUP: 未验证。

| 检查项 | 命令 / 非秘密结果 | 判定 |
|---|---|---|
| 独立 MySQL 初始化 | `mysqld --no-defaults --initialize-insecure --user=malizhi --datadir="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql/data-init" --basedir=/usr` → 1；stderr: `Can't create directory ... (OS errno 13 - Permission denied)`，MySQL 日志指出 data directory unusable。仅在本任务路径尝试，无 sudo、无系统配置修改 | 隔离 MySQL/schema 未建立；阻塞 |
| 登记环境 TCP 可达性 | Python socket 对 `192.168.36.129:3306` 执行一次 3 秒 TCP connect → `tcp_connect_exit=0 errno=111`（ECONNREFUSED）；未发送 SQL、未认证、未读写数据 | 登记主机不可连接；无法使用获批 schema |
| 服务 datasource 关联 | 没有本轮服务实例/启动记录和 MySQL schema 查询结果 | 未建立；仅端口检查不能证明关联 |
| 健康/权限探针 | 无可证明归属的服务和 schema | `service_probe_exit=NOT_RUN`；`mysql_probe_exit=NOT_RUN` |
| 五类身份 UI 探针 | 未创建身份；浏览器不可用；未向现存服务发认证请求 | `identity_probe_exit=NOT_RUN`；admin/guest/owner/participant/operator 均未验证 |
| 只读 DB/日志主体 | 未创建或使用主体；未读取共享库或日志 | 未建立；最小权限未验证 |

MySQL 初始化失败后没有回退连接共享实例，也没有读取任何现存身份、配置、凭据或他人数据。因服务与 schema 无法建立，未声称有真实应用健康响应、权限结果、Datasource 交叉关联或浏览器现场证据。

## 原始件清单、扫描与访问控制

原始件受控根目录：`.specs/web-delivery-acceptance/evidence/T01/raw/`（当前目录权限 0700）。由于环境/浏览器未建立，没有原始件可扫描；不存在扫描成功的声明。无文件权限或脱敏索引可核验。

| 类型 | 原始件 | 扫描/脱敏索引 | 访问权限 |
|---|---|---|---|
| har | 缺失（未运行） | 未扫描；索引缺失 | 无文件可核验 |
| screenshot | 缺失（无浏览器）；OCR 工具不可用 | 未扫描；索引缺失 | 无文件可核验 |
| response | 缺失（未运行） | 未扫描；索引缺失 | 无文件可核验 |
| request-log | 缺失（无服务） | 未扫描；索引缺失 | 无文件可核验 |

校验器对受控目录逐件检查凭据键、Bearer/JWT token、私钥标记、email、中国大陆手机号和身份证号形式；截图必须有逐件 OCR 文本扫描记录，否则失败。当前缺件使四种材料均未通过扫描。诊断仅输出路径和类别，不输出匹配值。

## 留存、到期清理与忽略

- 原始件留存期限：未获知/未建立；未把拟议期限写成已批准策略。到期清理执行主体、到期时点和删除核验记录：缺失；未声称清理完成。
- 仓库 `.gitignore` 已含覆盖 T01–T11 任意层级 `raw/` 和 `local-runtime/` 的规则。两个 `git check-ignore -q` 探针分别退出 0；原始件已跟踪检查由校验器运行 `git ls-files` 完成。
- 工作区没有本轮采集的原始件或待清理数据；但这不能替代期限/清理流程证据。

## 校验器回归与判定

- 凭据键回归：合成输入 `"password": "synthetic-sentinel"` 被凭据键正则识别；断言只输出命中状态、不打印哨兵值。
- 失败/未运行原因已逐项记录。T01 **未通过**：缺少归属可证的隔离 MySQL/schema 和 datasource 关联、五类身份、只读主体、实时探针、四类原始件及其扫描索引、留存期限与到期清理核验。不可释放 W1/T02。

## 下一步

在本任务可写的隔离目录可运行 MySQL，或登记测试主机 `192.168.36.129:3306` 恢复可达后，先建立独立 schema 与本任务服务实例，再以不暴露凭据的只读输出交叉核实 datasource。由登记环境授权流程提供五类合成身份、独立只读 DB/日志主体和留存期限/到期清理机制；用可用的受控浏览器与 OCR 工具逐身份采集四类原始件并扫描。随后在同一批准 TASK 基线上重跑完整 verify；在缺项清零且命令退出 0 前保持 W1/T02 锁定。不得通过读取现存密钥、他人数据或修改系统安全配置来绕过当前阻塞。
