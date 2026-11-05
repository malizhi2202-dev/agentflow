# T01 — 隔离验收环境与证据记录

状态：**BLOCKED，未验收；W1/T02 未解锁。** 本记录只包含本工作树本轮可复核的输出；不把历史工作树或其他批次结果折算为本次证据。

## 跨任务失败检查

- 已查阅 L-013：本次改动 Python 校验器，旧教训是文本替换可能造成语法合法的函数遮蔽；此次差异是限定单一精确代码块，替换前检查锚点存在且唯一，替换后运行 `py_compile`、实际 CLI 回归并审阅完整 diff。
- 已查阅 L-014：真实 MySQL 与 SQLite 语义不可互换；本次不使用 SQLite 替代 MySQL，不把旧批次结果计入现场，通过此前初始化 errno 13 与登记 MySQL TCP ECONNREFUSED 记录阻塞。

## 基线与依赖

- MALI-16 原分支 `agent/agent/mali-16` 从 `47a2231fd983a7a67fb25f1b7d9dffc46042f225` 快进合入对齐分支 `agent/align/mali-16-task-5ac0f8b6` 的 HEAD `18ef19e78a49ff33ab237678e70c4e1e1bc08cb2`；`git merge-base --is-ancestor 47a2231 HEAD` → 0。当前 HEAD 的 TASK blob 与批准源 `5ac0f8b6` 完全一致：两者 `git rev-parse <rev>:.specs/web-delivery-acceptance/TASK.md` 均为 `703daf7be74ebaaaec5c2a35ec596b8f6928d4d4`。本次只合入既有交接提交，没有覆盖三个 T01 写集成果。
- 本轮工作树起点为 `5a5a91d4e4c111022bc5d715cdd414a7c1c48c69`，批准 TASK blob 仍为 `703daf7be74ebaaaec5c2a35ec596b8f6928d4d4`；写集为本文件、`scripts/acceptance/check_evidence.py`、`.gitignore`。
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
| 独立 MySQL 初始化（交接后重试） | 先在任务 `local-runtime/` 建立 `mysql/data-init`、`mysql/data` 与 `mysql/run`。`mysqld --no-defaults --initialize-insecure --user=malizhi --datadir="$PWD/.specs/web-delivery-acceptance/evidence/T01/local-runtime/mysql/data" --basedir=/usr` → 1，stderr: `Can't create directory ... (OS errno 17 - File exists)`；改用不存在的 `data-init2` → 1，`OS errno 13 - Permission denied`；省略 `--user` 改用不存在的 `data-init3` → 1，仍为 `OS errno 13 - Permission denied`。目录创建只发生在任务忽略路径；未提权、未改系统配置。 | 隔离 MySQL/schema 未建立；阻塞 |
| 登记环境 TCP 可达性 | Python socket 对 `192.168.36.129:3306` 执行一次 3 秒 TCP connect → `tcp_connect_exit=0 errno=111`（ECONNREFUSED）；未发送 SQL、未认证、未读写数据 | 登记主机不可连接；无法使用获批 schema |
| 服务 datasource 关联 | 没有本轮服务实例/启动记录和 MySQL schema 查询结果 | 未建立；仅端口检查不能证明关联 |
| 健康/权限探针 | 无可证明归属的服务和 schema | `service_probe_exit=NOT_RUN`；`mysql_probe_exit=NOT_RUN` |
| 五类身份 UI 探针 | 未创建身份；浏览器不可用；未向现存服务发认证请求 | `identity_probe_exit=NOT_RUN`；admin/guest/owner/participant/operator 均未验证 |
| 只读 DB/日志主体 | 未创建或使用主体；未读取共享库或日志 | 未建立；最小权限未验证 |

MySQL 初始化失败后没有回退连接共享实例，也没有读取任何现存身份、配置、凭据或他人数据。因服务与 schema 无法建立，未声称有真实应用健康响应、权限结果、Datasource 交叉关联或浏览器现场证据。

## 原始件清单、扫描与访问控制

原始件受控根目录：`.specs/web-delivery-acceptance/evidence/T01/raw/`（本轮创建，目录权限 0700）。由于环境/浏览器未建立，没有原始件可扫描；不存在扫描成功的声明。无文件权限或脱敏索引可核验。

| 类型 | 原始件 | 扫描/脱敏索引 | 访问权限 |
|---|---|---|---|
| har | 缺失（未运行） | 未扫描；索引缺失 | 无文件可核验 |
| screenshot | 缺失（无浏览器）；OCR 工具不可用 | 未扫描；索引缺失 | 无文件可核验 |
| response | 缺失（未运行） | 未扫描；索引缺失 | 无文件可核验 |
| request-log | 缺失（无服务） | 未扫描；索引缺失 | 无文件可核验 |

校验器对受控目录逐件检查凭据键、Bearer/JWT token、私钥标记、email、中国大陆手机号和身份证号形式；截图必须有逐件 OCR 文本扫描记录，否则失败。当前缺件使四种材料均未通过扫描。诊断仅输出路径和类别，不输出匹配值。

## 留存、到期清理与忽略

- `retention_period=until T01 verification completes, then delete`：依据用户在评论 `01a1a677-225b-7a8f-88f7-bec7a7e9a6f6` 明确授权“保留期限测试完毕就删除”。本轮合成 OCR 回归截图与 OCR 文本仅在校验期间保留，测试结束立即删除；命令 `test ! -e .specs/web-delivery-acceptance/evidence/T01/raw/synthetic-ocr-regression.png && test ! -e .specs/web-delivery-acceptance/evidence/T01/raw/synthetic-ocr-regression.png.ocr.txt` → exit 0，`cleanup_verified=yes`。这只证明本轮自建合成件到期清理，不代表存在的真实原始件已扫描或清理；真实原件未采集，尚无其访问权限/逐件清理可核验材料。
- 本轮环境复探：Python 3.14.0、Node v22.23.1、MySQL 8.0.46；`tesseract/chromium/chromium-browser/google-chrome/playwright` 均 unavailable；登记 `192.168.36.129:3306` TCP connect → errno 111 (ECONNREFUSED)。没有访问服务、数据库或凭据。
- 仓库 `.gitignore` 已含覆盖 T01–T11 任意层级 `raw/` 和 `local-runtime/` 的规则。两个 `git check-ignore -q` 探针分别退出 0；原始件已跟踪检查由校验器运行 `git ls-files` 完成。当前 `raw/` 与 `local-runtime/` 均在忽略范围内，目录下未采集任何原始件。
- 工作区没有本轮采集的真实原始件或待清理数据；合成回归件的保留期与到期清理已按上述用户授权执行。

## 校验器回归与判定

- 凭据键回归：合成输入 `"password": "synthetic-sentinel"` 被凭据键正则识别；断言只输出命中状态、不打印哨兵值。
- OCR 漏检回归：生成包含合成敏感文字的 PNG 与对应 `.png.ocr.txt`。HEAD 旧校验器退出 1 但未输出 sensitive-data hit（复现漏检）；修复后退出 1 且报告 `synthetic-ocr-regression.png (image/OCR): sensitive-data scan hit`，stdout/stderr 均不含合成值。合成截图和 OCR 文本均已删除并经上述 `test ! -e` 验证。
- 本轮批准 TASK 第 42 行完整 verify：`python3 scripts/acceptance/check_evidence.py --task T01 && git check-ignore -q .specs/web-delivery-acceptance/evidence/T01/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log && git diff --check` → exit 1；stdout `T01: BLOCKED (4 issue(s))`，stderr 为空。阻塞项：service、mysql、identity 成功探针缺失，`T01/raw` 原始件目录不存在。由于首命令非零，`&&` 后续项未执行；独立两个 `git check-ignore -q` 分别 exit 0，`git diff --check` exit 0。
- 批准 TASK 第 42 行完整 verify（创建受控 `raw/` 目录后）：`python3 scripts/acceptance/check_evidence.py --task T01 && git check-ignore -q .specs/web-delivery-acceptance/evidence/T01/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log && git diff --check` → **exit 1**；stdout：`T01: BLOCKED (8 issue(s))`，缺成功 service、MySQL、identity 探针、HAR/screenshot/response/request-log 四类原件及留存/清理证据；stderr 为空。由于首段退出 1，链式命令后续步骤未执行。独立运行两个 `git check-ignore -q` 均 exit 0；`git diff --check` exit 0。校验器的 T01 被阻塞状态与 `done` 条件一致，不能释放 W1/T02。
- 失败/未运行原因已逐项记录。T01 **未通过**：缺少归属可证的隔离 MySQL/schema 和 datasource 关联、五类身份、只读主体、实时探针、四类真实原始件及其逐件扫描/脱敏索引与对应清理材料。合成回归件的授权保留期和到期清理已核验，但不折算为真实验收原件。不可释放 W1/T02。

## 下一步

先获得可在本任务目录初始化 MySQL 的受控运行条件，或待登记测试主机 `192.168.36.129:3306` 恢复可达；再建立独立 schema 与本任务服务实例，并以不暴露凭据的只读输出交叉核实 datasource。按现有授权在完成验收后清理原始件；先建立五类合成身份、独立只读 DB/日志主体，再用可用的受控浏览器与 OCR 工具逐身份采集四类原始件并逐件扫描及清理核验。随后在同一批准 TASK 基线上重跑完整 verify；在缺项清零且命令退出 0 前保持 W1/T02 锁定。不得通过读取现存密钥、他人数据或修改系统安全配置来绕过当前阻塞。


## OCR sidecar permissions recheck (2026-11-06)

- 已查阅 L-013：采用最小精确补丁，并运行 Python 编译检查、真实 CLI 回归与 diff 核对；差异是当前只为 OCR 侧车补充 owner-only 权限判定。已查阅 L-014：不使用 SQLite 替代登记 MySQL 现场。
- `scripts/acceptance/check_evidence.py` 现在对 `.ocr.txt` 侧车拒绝 group/other 任一读写执行权限（`stat.S_IMODE(...) & 0o077`），并只输出侧车相对路径与类别。原有 symlink 拒绝仍有效。实际 diff：该脚本 2 行新增。
- 宽权限合成拒绝回归：在受控 `T01/raw/` 临时创建无敏感内容的 `synthetic-wide-ocr.png`（0600）及 `.ocr.txt`（0644），执行 `python3 scripts/acceptance/check_evidence.py --task T01` → exit 1；输出 `T01: BLOCKED (7 issue(s))`，其中明确含 `synthetic-wide-ocr.png.ocr.txt: OCR evidence permissions are not owner-only`，不含 fixture 内容。断言宽权限诊断存在且内容未泄露通过；PNG 和侧车随后删除。
- `python3 -m py_compile scripts/acceptance/check_evidence.py` → exit 0。
- 按本批准 TASK 第 42 行执行完整命令：`python3 scripts/acceptance/check_evidence.py --task T01 && git check-ignore -q .specs/web-delivery-acceptance/evidence/T01/raw/probe.har && git check-ignore -q .specs/web-delivery-acceptance/evidence/T11/local-runtime/probe.log && git diff --check` → exit 1；stdout `T01: BLOCKED (7 issue(s))`，stderr 为空。阻塞精确为：缺成功 service、MySQL、identity 探针，以及 HAR、screenshot、response、request-log 四类现场原件。由于校验器首段退出 1，完整链的后续检查未运行；拆开独立核验 `git check-ignore -q`（T01/T11）和 `git diff --check` 均 exit 0。
- 这次权限回归只证明宽权限侧车被拒绝；它不提供隔离服务/MySQL schema 归属、datasource 关联、五类身份、独立只读主体或任何真实现场原件。上述缺项仍须待提报人解决 MySQL 可达性/任务目录权限后，以真实现场补采、逐件扫描和清理，并交原专家复核；未用合成现场或 SQLite 折算验收。
