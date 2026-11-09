# TASK：Web 端交付验收

- **Change ID**：`web-delivery-acceptance`
- **依据**：`CHANGE.md`、`REQUIREMENT.md` 附录 A/B/C/D、`DESIGN.md` §0/§2/§10、`UI-DESIGN.md` §4/§5；T09 已与 `4b9f95d2` 需求门批准版、当前 DESIGN 范围同步版核对。历史 Task 门仅证明旧任务计划可执行；范围同步后的门禁须另行裁决。
- **范围**：只拆验收、缺陷准入和对账；本阶段不执行功能测试或修复。275 I、254 B、44 C 是 2026-11-04 静态基线，不是运行时分母或通过数。

## 波次与依赖

```text
W0  T01 隔离环境与身份
 ↓
W1a T02-1 本地五身份 bootstrap、登录与受控 OpenAPI 探针
 ↓
W1b T02 实时分母与唯一 owner 冻结、受限原件恢复复验
 ↓
W2  T03[P] T04[P] T05[P]   接口逐批取证，至多 3 个并行
 ↓ 关联 I 行检查点释放对应 B 批次
W3  T06[P] T07[P] T08[P]   页面逐批滚动取证，合计占位至多 3 个
 ↔ 关联 I/B 行检查点释放 T09 对应 C 批次；同一项目链 B/C 串行交接
W4  T09 复杂项目 44 行，独占项目账本，不等整组 W3 完成
W2 起首个安全空闲 slot  T10 验证门禁补齐；共享资源不隔离时用独立静默窗口
按失败证据另建 T-FIX-xx，逐项重过 Task 门
 ↓ T03～T10 与已批准 T-FIX 结果汇合
W5  T11 最终对账
```

W2/W3/W4/T10 滚动重叠时全局同时最多 3 个执行者。并行组各用独立合成身份、fixture 前缀、项目/记录集合和浏览器 profile；数据库写测试必须使用隔离库/事务或命名空间，否则冲突组串行。T09 独占复杂项目资源账本；同一项目链的 B 与 C 不同时写。T10 的完整 `bash scripts/ci.sh` 与失败注入须核实不会占用实跑批次共用的数据库、端口、浏览器或 fixture；无法证明隔离就安排独立静默窗口。`TEST.md`、`UAT.md` 只由 T11 写；`REQUIREMENT.md` 只由 T02 写。T-FIX 涉共享 `App.tsx`、stores、`ui.css`、`tokens.css`、Panel/Chip 时单一写锁。

W0 先核隔离库、五类合成身份的候选来源与创建权限、只读库/日志权限、证据保留和环境健康/权限探针；W0 不以五身份已创建、已登录或 OpenAPI 已认证为完成条件。W1a 仅在 T01 已核隔离边界内完成五身份 bootstrap/login 与认证 OpenAPI 探针，先将脱敏结果和受控原件索引落到 `evidence/02-1-auth.md`，再放行 W1b；W1b 只在实时 OpenAPI、浏览器 B/C 分母、唯一 owner、确切用例文件、资源分区和受限原件干净检出复验全部通过后释放 T02。T02 未通过时 T03～T05 及其余 T02 下游均锁定。W2 的 I 批次每批核验检查点后释放 slot；W3 的 B 批次仅在关联 I 行已取证且身份/fixture/profile 不冲突时滚动占位。T10 从 W2 起用首个安全空闲 slot，结果须在 T11 前收齐；T09 在关联 I/B 行检查点就绪后即可处理对应 C 批次，不设置整组 W3 完成屏障。C1.2 等项目准备检查点可先落盘，再于资源交接窗口让依赖该项目的 B-134/B-138 等行取证，随后 T09 续跑；同一项目链 B/C 串行。T09 的 C 批次独占复杂项目账本，只有实际失败或必需前置缺失才停依赖行，MALI-13 静态缺口单列。T11 待 T03～T10 及全部已批准 T-FIX 结果收齐后独占环境执行。批次失败只停依赖批次，无依赖批次继续。

W0 实测修正（开发执行 2026-11-07 回帖）：HTTP 200 仅证明端口可达，`root@localhost` 且 `@@read_only=0` 不能证明只读权限，主 checkout 运行的服务也不能证明执行提交健康。T01 须从执行任务的同一 SHA 启动隔离服务并记录健康响应体、进程 cwd/SHA、数据库连接归属；在本任务控制的本机隔离 schema 内建立专用只读探针主体，以成功读及写入被拒的实际结果核权限，不改共享账号/角色。日志仅用本任务自建的受限 `evidence/T01/local-runtime`，核可读、不可写和保留期限；`./logs` 缺失如实记为登记入口未核，不把本地替代冒称登记环境通过。受限原件放 `evidence/T01/raw`，公开只留 `01-env.md` 脱敏索引。T01 校验器只检查 W0 已授权且可取得的证据及本任务受限路径的 ignore，不要求 T02-1 的五身份登录、OpenAPI 或 T02～T11 尚未产生的原件/ignore；登记环境缺口单列为 NOT_VERIFIED，本地替代须有实际 MySQL/日志探针才能判通过。T01 通过后才执行 T02-1，T02-1 的原件路径和 ignore 规则由 T01 预置。

T02～T09 是固定文件 owner 的执行容器；T02 按路由或页面把 I/B-ID 切成每批至多 5 行，T09 按同一真实项目链把 C-ID 切成每批至多 5 行。每批只占一个 slot，完成命令和证据校验后写入持久检查点并释放 slot；下一批从已核验检查点续接。每批目标 2～10 分钟，超时缩到更小批次，失败/阻塞写原因并停止依赖批次，禁止跳行或把整组交给单次上下文。每批记录 batch_id、ID 集合、身份、资源前缀、浏览器 profile、对应 I 前置、命令原文、退出码、运行版本/时间、脱敏输出索引和失败/未运行原因；校验器检查每项存在且命令输出属于该批，不接受手写“通过”。T02 冻结批次时逐批列出确切用例文件名及唯一 owner；当前 T06/T07/T08 各只可写下列固定 `06-run.mjs`/`07-run.mjs`/`08-run.mjs`，若需新增文件，先修订对应 task 的 `write_files` 清单并重过 Task 门，再写文件。W2/W3 仅跑定向用例；会在默认 5173/8000 和同一 MySQL 库写种子的 `scripts/e2e/run_e2e.sh` 只由 T11 独占环境串行执行。

`scripts/acceptance/check_evidence.py` 由 T01 创建，CLI 固定为 `--task TNN`，读取该任务证据和 T02 冻结清单。T01/T02 的健康、权限、OpenAPI 与逐身份浏览器实时探针均核命令、退出码、批次、实际输出/差异和失败/未运行原因；T03～T08 对每个分配 ID 核定向运行命令与退出码、有效及适用拒绝/异常分支、请求/响应、页面反馈、适用的权威库前后态、逐请求日志、读屏/键盘/计算样式证据和状态；无请求例外须明确标记且不得伪造库/日志。T09 逐 C-ID 核运行命令/退出码、同次 B 与完整 I 链、实际可见的项目/任务 ID、现行操作结果和依赖状态；产品运行 ID 仅在现行回执或可查询持久记录确实提供时记录，平台 Agent 运行 ID 另列且不得替代。T09 将已查路径缺少稳定归属记为静态缺口，将 T01 未具备或尚未实跑记为待运行取证，将获批环境同次响应、页面、适用数据库及日志证实的错误记为实际失败；只有真实失败或现行操作的必需前置缺失才传播阻塞，缺 MALI-13 新增 ID 不阻塞批次。T11 逐项核后端、前端与共享全量 E2E 的命令原文、退出码、运行批次、真实输出索引和失败/未运行原因，并核 AC-1～14、五轮 TEST/UAT、I/B/C 集合。任何缺行、缺层、命令失败、输出不匹配、错误关联或失败/阻塞误计通过均非零退出。校验器逐件扫描原始 Network/HAR、截图（含图中文字）、响应和逐请求日志中的凭据、令牌、个人数据；原始件仅限受控路径和最小访问权限，公开工件仅存脱敏索引。缺原始件、无法扫描、疑似命中未处置、脱敏失败或原始件进入公开附件均非零退出并阻塞；诊断仅报文件位置和类别，不打印值。T11 再核原始证据访问范围、授权记录、保留期限与到期清理记录，缺项或逾期未清理同样阻塞。

## 分母与 owner 规则

T02 在 `evidence/02-denominator.md` 列出**每个实际 I-ID 与 B-ID 的唯一 owner**、对应方法+路径或页面+身份+状态+动作、实测源和差异。I-ID 按实际 OpenAPI handler 所在路由文件归 T03（身份/Agent/工具/工作流/编排）、T04（项目/任务/执行/会话/指标/告警/审计）、T05（其余）；跨文件以真实 handler 唯一归属。B-ID 按实际所属页面归 T06（P-01～P-13，P-04 的 B-008/B-207～B-231 均归此组）、T07（P-14～P-27）、T08（P-28～P-38）。B-214 必核 I-113；跨组 C 引用不转移 B 结果 owner。页面 P-ID 和 B-ID 的异常映射以附录 B 所列实际 P-ID 为准，T02 明记冲突行。T02 完成前各组不得把旧 275/254/44 计为通过；新增/缺失/重复/多请求先修矩阵并重过 Task 门。逐行 owner 集合必须无漏无重；C 行全归 T09。

八个关键 B 行固定唯一页面 owner：T07 管 B-134、B-138、B-252、B-099、B-253；T08 管 B-149、B-196、B-206。对应 I 行仍由 T02 按真实 handler 定 T03/T04/T05 owner，T09 引用 C 行不转移 B owner。滚动准入与核验见下表；每行还需核无权、空态、失败保留及重试、逐请求日志和实际查询范围。

| B/C 行与候选 I | B 批次准入及独立判据 |
|---|---|
| B-149/C4.2 → I-233 | B-147/148/242 与新任务资料就绪；核所属列及实际 task ID；失败保留草稿并在原区报错、可重试。 |
| B-134/C5.1 与独立 B-138 → 各自 I-207 | C1.2 项目待开始；两行分别核现行执行状态、反馈、同次日志；失败保留原状态。无产品运行回执记“无运行”，平台 Agent ID 不充当产品 ID。 |
| B-252/C5.3 → I-095/I-099/I-097 | 项目详情已开、C5.1 已执行；逐请求核绑定 Agent、两类会话实际 ID/范围及零会话空态；同 Agent/owner 不证明项目会话。 |
| B-099/C5.4 → I-132 | C4.2 已执行、B-098 已刷新且选定 task ID；核已有回放和实际平台运行 ID，零运行记“尚无运行”；查询失败保留任务上下文。 |
| B-253/C6.2 → I-087 | 项目详情已开、C5.1 已尝试；核指标与采集时间或空态、查询范围、监控区报错重试及图表同源逐点可读内容。 |
| B-196/C6.3 → I-041 | C5.1 已尝试且告警入口可达；核列表/数量或真实空态、过滤范围及失败重试；全局零条不代表项目无告警。 |
| B-206/C6.4 → I-045 | 项目、任务、执行操作已做且管理员可达；核事件/时间或空态、查询范围及失败重试；名称/时间近似不证明项目归属。 |

## 任务清单

执行状态（2026-11-08，MALI-79 执行回帖）：执行 HEAD `9c2ff355b976b6855d50d6de644cad27f7d70339` 的 W0 批次 `T01-w0-9c2ff355-20261108-01` 曾使 `python3.14 scripts/acceptance/check_evidence.py --task T01 && git diff --check` 退出 0；这是 W0 证据检查通过，不代表 AC-10～14 全部完成。W1a 单测 12/12 通过，但 `bootstrap_local_auth.py --verify` 因旧批次前缀、旧授权摘要及 `W0 overall: PASS` 常量拒绝，退出 1，且拒绝发生在写库前。T02-1/T02 仍 pending，实时 I/B/C 批次为 0，T03～T11 锁定。修订并提交任务源或脚本后 HEAD 改变，须在新 HEAD 重采/复验 W0 与 W1a；旧 SHA 的通过回报不能抵扣。健康 `consistent=false` 与远端、`./logs`、保留时限 `NOT_VERIFIED` 保持原样。

历史修订曾扩 T01 的受限运行写集；受限原件不入 Git 写集，路径与权限在 T01 action/done 中约束。本轮仅定向修订 W1a/T02-1 校验契约，并把其已有两份脚本/测试加入 MALI-79 的 tracked 写集；其余写集和波次不变。旧 Task 门票不抵扣新门禁。

MALI-97 续跑断点（`443abc70`）：W0/T01 checker 退出 13，W1a/T02-1 bootstrap 退出 1，真实业务批次为 0；T02 保持 pending，T03～T11 锁定。`T02-PROGRESS.md` 是 T02 新增的唯一 tracked 写文件，既有十文件、AC 与 W0→W1a→首批→全量顺序不变。执行者须先在 MALI-97 指定固定工作树核最终源码 SHA，再逐件查受限原件的路径、字节数、SHA-256、来源、权限和同 SHA 校验；当前 SHA 缺件时才重采。每次运行在该 tracked 进度文件记录已通过批次、失败命令/退出码/stderr 摘要、剩余 ID 与下一步；失败批次不得记通过或从 W0 整包盲重跑。受限原件及独立清单在 disposable worktree 结束前交接到 durable 受控位置，交接清单逐件记相对路径、字节数、SHA-256、来源和源码 SHA，复核 0700/0600 权限与实际 `git check-ignore -v` 输出；交接失败则明确阻塞，不提交或公开原件。产品缺陷另走 T-FIX，不在 T02 扩写集。此段为本次 Task 门待复核的最小修订，历史门票不抵扣。

### MALI-99 W0/T01 本机隔离实例回退修订（2026-11-09）

`127.0.0.1:3307` 已由既有 `mysqld` PID 989 占用，无密码只读连接返回 `Access denied`；当前项目 datasource 指向 PostgreSQL。W0 改走本任务自建 MySQL 实例，不再尝试未知凭据或触碰 3307 的实例、账号、schema 和数据。先只读核端口与旧工作树候选原件；旧 SHA 或缺清单的候选不算本轮通过。此修订只调整 W0/W1a 的运行绑定及验收写集，T02 业务批次仍为 0，T03～T11 继续锁定。

MALI-99 续跑边界补充（2026-11-09）：`1454299dd77b0e0395dedf4c8c12ce414182b607` 已完成校验器动态绑定及 21/21 回归，但该 SHA 的 T01 raw、manifest 和 probe 缺失，精确 checker 退出 14；旧 SHA `443abc70` 的六件候选不可抵扣。T01 的既有 SUMMARY 也只记录历史 SHA。先合入任务源修订与 `1454299d`，完成校验器、公开索引和 tracked SUMMARY 的全部提交；SUMMARY 只记提交前状态、固定后的执行步骤与受限 handoff 的查找方式，不预写最终 SHA 或通过结论。然后冻结 HEAD，以该最终 SHA 采集、交接、在同 SHA 干净检出复验。冻结后的最终 SHA、真实命令/结果/缺口和逐件原件写入受限 handoff 与 issue 回执，不再修改 tracked 文件；若确需修改，先提交新 HEAD，再按新 SHA 重采、重交接、重验，旧原件不抵扣。T02-1/T02 仅从公开索引取得稳定 handoff 定位和代码内容标识；实际实例、端口、schema、批次、最终 SHA、逐件原件及 T01 checker 退出 0 均由定位到的受限 manifest/probe 与真实命令回执证明，并在任何写库前与当前 HEAD、同批服务及实际连接核对。W0 未通过，T02 pending。

<task id="T01" parallel="false" status="pending">
  <name>用本任务自建本地 MySQL 实例核实 W0 隔离环境与五身份候选来源</name>
  <read_files>.specs/web-delivery-acceptance/{CHANGE,REQUIREMENT,DESIGN,TASK,T01-SUMMARY}.md; .specs/LESSONS.md; .specs/web-delivery-acceptance/evidence/{01-env.md,T01/{raw,local-runtime}/**/*}; scripts/e2e/README.md; backend/{database,main,config}.py; backend/requirements.txt; scripts/acceptance/{check_evidence,test_check_evidence}.py; .gitignore; STATE.md（只读，读取 ai_context_doc）; CLAUDE.md（STATE.md 指定的项目上下文）</read_files>
  <write_files>.specs/web-delivery-acceptance/T01-SUMMARY.md; .specs/web-delivery-acceptance/evidence/01-env.md; .specs/web-delivery-acceptance/evidence/T01/raw/**/*; .specs/web-delivery-acceptance/evidence/T01/local-runtime/**/*; .specs/web-delivery-acceptance/.venv-t01/**/*; scripts/acceptance/check_evidence.py; scripts/acceptance/test_check_evidence.py; .gitignore</write_files>
  <action>先读 DESIGN.md §0 技术栈选定、§0.5 既有架构对齐与 STATE.md 的 ai_context_doc 所指 CLAUDE.md，并核现有 T01-SUMMARY.md 的历史 SHA；先合入本次任务源修订与 `1454299d`，完成校验器、公开 01-env.md 和 tracked SUMMARY 的全部提交；SUMMARY 只写提交前已核事实、待执行步骤和受限 handoff 查找方式，明确「W0 待最终 SHA 验证」，不写未来 SHA、未来结果或旧 SHA 通过结论。核 tracked 写集与 `git diff --check`，冻结 HEAD 后才以该最终源码 SHA 采集和验证；先只读核既有工作树候选的路径、字节数、SHA-256、来源提交和授权；不同 SHA、无独立清单或权限不符不抵扣本轮 W0。只在本任务受控私有目录初始化并启动新的本地 MySQL；先只读核候选环回端口未占用，再以 127.0.0.1 的实际空闲高端口（可选 13307，但必须实测）绑定，记录监听 PID、进程 cwd、socket、端口和数据目录的本任务归属。3307 已被既有服务占用，不停、不连接写入、不改共享实例/账号/数据；若候选端口冲突，重新选空闲端口并把唯一实际端口写入冻结后受限清单与 issue 脱敏回执，不静默改端口或回写 tracked 索引。仅在该新实例上创建本任务唯一隔离 schema、合成 marker 和专用只读探针主体；用实际连接的 @@port、DATABASE()、CURRENT_USER()、marker、SELECT 成功和写拒绝证实边界。不得用共享 schema 或其他任务的 MySQL 原件替代。服务仅在本任务进程中通过私有环境注入指向 mysql+驱动://127.0.0.1:<实际端口>/<本批 schema> 的 DATABASE_URL，不改产品或系统配置；从同一 SHA 启动 API，核进程 cwd/SHA、健康响应、运行时 datasource 方言、目标 host/port/schema 与 MySQL 会话/marker 逐项一致；当前默认 PostgreSQL 或连接了 SQLite/共享库均非 W0 通过。连接凭据只在 0600 私有文件或受控环境中，命令、日志、公开索引只记录脱敏的 host/port/schema 与来源，不打印 DSN/密码。以 Python 3.14.6 建任务私有 venv，按 backend/requirements.txt 安装并记录解释器、依赖来源及重建命令；所有 Python 探针用该解释器。记录五身份候选来源和本任务 schema 的创建权限，但真实创建/登录留给 T02-1。受限 local-runtime 日志实测可读、非授权主体不可写和保留期限；登记 ./logs、远端未核仍记 NOT_VERIFIED。逐项留真实命令、退出码、批次、脱敏输出与失败/未运行原因。原件仅在 0700 目录、0600 文件，独立 originals manifest 逐件记相对路径、字节数、SHA-256、来源工作树/源码 SHA、授权、实例/端口/schema/批次、服务 SHA；逐件扫描 Network/HAR、截图 OCR、响应、逐请求日志中敏感信息，疑似命中未处置或扫描失败即非零。公开 01-env.md 只存提交前可确定的脱敏索引结构、待验状态和受限 handoff 查找方式；冻结后的实际端口、schema、批次、最终 SHA、结果与原件清单写受限 handoff 及 issue 回执，供校验器从受限记录核验，不回写 tracked 索引。校验器及回归测试改为从受限 manifest/probe 读取冻结后实际绑定值与 W0 状态，核其 SHA 等于 `git rev-parse HEAD`、同批 MySQL/API/原件逐件一致；公开 01-env.md 仅供定位与标示待验，不要求其中预写最终 SHA、实际端口或 `W0 overall: PASS`，T02 消费 T01 时也须调用同一受限绑定核验。测试覆盖提交 SUMMARY/公开索引后 HEAD 变化、旧 SHA/实例/端口拒绝，以及错误端口、PostgreSQL datasource、缺清单/缺件/多件/哈希或权限不符非零；不再要求固定 3307/旧 schema/旧批次。用 git check-ignore -v 核 raw、local-runtime、venv 均被忽略，禁止 Git/公开附件交付私有原件。运行结束前把全部受限原件、manifest、probe 与必要运行绑定移到经授权的 durable 受控位置，0700/0600，清单逐件校验相对路径、字节数、SHA-256、来源 SHA、恢复命令与清理方式；在冻结的同一 HEAD 干净检出恢复后复跑精确 verify，并将真实命令、退出码、stderr 摘要、最终 SHA 与逐件清单写入受限 handoff 和 issue 回执；此后不得再提交 tracked 输出。任何 tracked 修订形成新 HEAD 时，先前原件及复验立即作废，须在新 HEAD 重采、重交接、重验。可重建 venv 记录来源和重建命令后移出或清理，必须实测 test ! -d .specs/web-delivery-acceptance/.venv-t01；未完成可验证交接须报告阻塞，不宣称 W0 通过。</action>
  <verify>test "$(.specs/web-delivery-acceptance/.venv-t01/bin/python --version)" = "Python 3.14.6" &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py' &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T01 &amp;&amp; git diff --check</verify>
  <done>全部 tracked 输出已在采集前提交并冻结 HEAD；受限 handoff 与 issue 回执记录该最终 SHA、逐件清单和冻结后真实命令/结果，tracked SUMMARY 与公开索引只保留提交前待验状态及查找方式。当前最终 SHA 的本任务 MySQL 进程、实际独占端口、schema、只读主体、运行时 MySQL datasource、API 健康与日志权限均有同批真实命令、退出码和脱敏原件；专用主体 SELECT 成功且写拒绝；Python 3.14.6 精确 verify 退出 0。独立清单逐件核对原件相对路径、字节数、SHA-256、来源 SHA、权限及 ignore，受限原件/manifest/probe 已在 durable 位置可恢复，同 SHA 干净检出复验退出 0；工作树不留未交接的 ignored venv。登记入口未核仍为 NOT_VERIFIED。T01 失败不得放行 W1a。</done>
  <depends_on></depends_on><auto>true</auto>
</task>

<task id="T02-1" parallel="false" status="pending">
  <name>在隔离 MySQL 建立五类合成身份和受控认证探针</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/01-env.md; .specs/web-delivery-acceptance/evidence/T01/{raw,local-runtime}/**/*; .specs/web-delivery-acceptance/evidence/T02-1/raw/**/*; scripts/acceptance/{bootstrap_local_auth,test_bootstrap_local_auth}.py; backend/{main,auth,database,passwords}.py; backend/routes/auth_api.py; backend/services/{user_store,session_service}.py; backend/tests/_auth_harness.py; scripts/acceptance/check_evidence.py; .gitignore; backend/requirements.txt; .specs/web-delivery-acceptance/.venv-t01/**/*</read_files>
  <write_files>scripts/acceptance/bootstrap_local_auth.py; scripts/acceptance/test_bootstrap_local_auth.py; .specs/web-delivery-acceptance/evidence/02-1-auth.md; .specs/web-delivery-acceptance/evidence/T02-1/raw/**/*; .specs/web-delivery-acceptance/.venv-t01/**/*</write_files>
  <action>先按 T01 记录，从受控持久位置恢复并逐件校验 Python 3.14.6 venv，或按记录的解释器、backend/requirements.txt 依赖来源和重建命令在本任务私有 .venv-t01 重建；核版本恰为 3.14.6、核 git check-ignore -v 命中，再执行 W0 与 W1a 精确 verify。运行结束前记录环境来源和重建命令，将可重建 venv 移至受控持久位置或清理，并实测 test ! -d .specs/web-delivery-acceptance/.venv-t01 退出 0；原件和 manifest 另行持久交接，不随 venv 清理。在任何 CREATE USER、GRANT、init_db 或 replace_all 之前，先从公开索引定位 T01 当前受限 manifest/probe，逐件重算原件相对路径、字节数与 SHA-256，核受限记录中唯一实例、端口、schema、批次及最终执行 SHA 与当前 HEAD、同批服务及实际连接一致，再运行本次 T01 checker 并取得退出 0 的真实命令回执；任何一项缺失或不符均不得建立数据库写连接；受限清单有多次重采记录时不得取首个匹配项，旧批次 schema、硬编码 schema、清单缺失/歧义或与当前检出不一致均须无写入地失败。公开索引只提供稳定 handoff 定位方式与代码内容标识，按 `git ls-tree -r HEAD -- backend frontend scripts .gitignore | sha256sum` 复算；批次格式为 `T01-w0-<代码内容标识前缀>-<日期>-<序号>`。公开索引不得绑定自身提交后的 HEAD；独立私有清单在索引提交后绑定最终执行 HEAD，若后续 tracked 提交再改变 HEAD，须在新 HEAD 重采原件并更新私有清单；校验器分别核代码内容标识与最终 HEAD，旧 SHA 仍拒绝。只接受 T01 checker 在同一执行 HEAD 退出 0、由公开索引稳定定位且受限 manifest/probe 唯一指认的当前批次，不以旧 `T01-local-w0-` 前缀、旧授权摘要 `dab06a2b67a9b72139a21e901d796d513bc8f6e578c5bfee0b56169ef72e90d0` 或 `W0 overall: PASS` 作通过条件。W0 受限交接记录的 `W0 evidence checks: PASS` 仅表示证据检查通过，全部 AC 的未核项继续 `NOT_VERIFIED`。授权任务源固定为用户评论 `01a1b6d4-af3f-7162-af89-de9077307076`、原文 SHA-256 `07bb8be767d53195e117c2d443b685152a7f4db489a777edeea11a333c867b40` ；本次端口回退授权见 MALI-99 issue 描述及评论 `01a1bf94-db24-7dae-8573-9b09f43a48a2`，实际端口由 T01 本任务独占实例的同批清单确定；必须独立核对来源 ID、原文摘要与公开索引的稳定 handoff 定位和代码内容标识；批次、schema、端口及最终执行 SHA 仅从受限 manifest/probe 获取并与当前 HEAD、同批服务及实际 MySQL 连接交叉核对，公开索引的代码内容标识须由当前检出复算，且完整核对原件路径、字节数、SHA-256。缺件、歧义、多批次、旧 SHA、跨 checkout、来源不符须在任何数据库写连接或身份创建前拒绝，不从清单自报摘要推断授权。T01 当前批次标识须以可复验方式交接到 T02-1，且实际连接的 DATABASE()、服务 datasource 与授权范围均只指向该 schema；禁止读取或写入既存旧批次 schema。单测覆盖本轮批准来源匹配、旧来源摘要/错误来源 ID/伪造摘要拒绝、当前批次匹配、旧批次在前、缺失/歧义/跨 checkout/旧 SHA/原件不匹配、实例/端口/schema/批次不符及 T01 checker 非零或缺真实回执时零副作用拒绝；公开索引仍为待验状态但受限记录完整且 checker 退出 0 的路径须可接棒，并在真实执行前只读核 schema 归属。只对 T01 已证实由本任务控制的本机隔离 MySQL schema 生成 admin/guest/owner/participant/operator 合成用户；复用既有密码哈希、用户存储、POST /api/auth/login 与 GET /api/auth/me，分别签发会话并核角色/权限和 must_change_password 状态。admin 初始口令仅经任务私有受限环境注入或生成，不入命令行、日志、Git 或公开证据；必要的改密按现有接口完成。用真实会话访问同一任务 checkout 启动的 /openapi.json，应为 200 且可解析，匿名应为 401；不关闭鉴权、不放宽来源闸门、不改产品全局认证或公共 API。在独占的 `evidence/02-1-auth.md` 逐身份记录脱敏命令、服务 SHA、身份类别、登录与 /me 的 HTTP 状态、角色/权限与 must_change_password 判定、OpenAPI 200/匿名 401、退出码、运行批次和受控原件索引，供 T02 交接；原件仅存任务私有 `evidence/T02-1/raw`（0700 目录、0600 文件），沿用 T01 预置的精确 ignore 规则并以 `git check-ignore` 核实，不纳入 Git 或公开附件；只连接 T01 已证实归属本任务的 MySQL 实例、端口与 schema；无法重建该实例或实际绑定不一致时在写库前失败并如实阻塞。任何产品鉴权缺陷需另立 T-FIX 并过门，不在本任务暗改。</action>
  <verify>test "$(.specs/web-delivery-acceptance/.venv-t01/bin/python --version)" = "Python 3.14.6" &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py' &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify &amp;&amp; test -s .specs/web-delivery-acceptance/evidence/02-1-auth.md &amp;&amp; git check-ignore -q .specs/web-delivery-acceptance/evidence/T02-1/raw/probe.har &amp;&amp; git check-ignore -q .specs/web-delivery-acceptance/evidence/T02/raw/probe.har &amp;&amp; git diff --check</verify>
  <done>AC-10～14 的本地替代身份前置：T02-1 在任何写入前证明所选 schema/端口/批次/SHA 与 T01 当前私有清单及实际连接一致，旧批次、旧来源、伪造摘要、缺件、跨 checkout、旧 SHA 或歧义输入被单测证明零副作用拒绝；五类用户在隔离库与真实 API 分别登录、/me 可核且权限符合角色；受控 OpenAPI 200、匿名 401，`evidence/02-1-auth.md` 已逐身份落盘脱敏结果及受控原件索引，原件仅在私有 `evidence/T02-1/raw` 且无凭据公开。Python 3.14.6 环境来源与重建命令已记录，结束前目录不存在的测试退出 0；完整精确 verify 和同 SHA 干净检出均退出 0 才可进入 T02；登记环境仍为 NOT_VERIFIED。</done>
  <depends_on>T01</depends_on><auto>true</auto>
</task>

<task id="T02" parallel="false" status="pending">
  <name>重取实时 I/B/C 分母并冻结唯一归属</name>
  <handoff>唯一执行者：开发执行；唯一固定工作树：`/home/malizhi/multica_workspaces/malizhi-ws-cc3bdf9ad6bd/mali-79-d8ef8a310575/worktree`（实测 `agent/agent/mali-79` / `7f3c7edeffeabeba3e38955da4e7c42fe4e905ac`）；受限目标根为该树的 `.specs/web-delivery-acceptance/evidence/`。执行前先将本任务源提交合入该固定工作树，最终执行 HEAD 以合入后为准，`7f3c7ede` 仅为只读核实时基线。只读候选交接位于 `/home/malizhi/ai/agentflow/.specs/web-delivery-acceptance/evidence/T02/raw/handoff/handoff-manifest.json`，其中源 SHA 为 `9c2ff355`、T02 批次为 0；历史原件位于 `/home/malizhi/multica_workspaces/malizhi-ws-cc3bdf9ad6bd/mali-79-8b9d469ff0e5/worktree/.specs/web-delivery-acceptance/evidence/`，T01 清单绑定服务 SHA `1e8ab671`。这些均非当前 SHA 的通过证据。交接前以只读方式核对候选原件仍存在及来源授权；仅在来源、执行 HEAD、API/前端进程 cwd 与服务 SHA 均可绑定当前固定工作树同一最终 HEAD 时，才允许恢复。受控清单逐件记录相对路径、字节数、SHA-256、来源工作树与授权，逐件重算相符后方可复制；目录 0700、文件 0600，`git check-ignore` 命中，凭据不打印、不提交、不作公开附件。任何缺件、旧 SHA、哈希/权限/服务归属不符均判不可恢复，不抵扣 W0/W1a；按下述首批路径在该固定工作树重采。</handoff>
  <first_batch>本轮任务源修订后不得立即并行派 T02/T03。由开发执行一人占用上述固定工作树，在同一最终 HEAD、同一次运行内依序完成 W0 精确 verify 退出 0、W1a 精确 verify 退出 0，再对首个至多 5 个真实可访问 B/C ID 执行业务动作及同批 I 前置；API/前端服务进程须记录 cwd、服务 HEAD、时间和所连隔离 schema，并与执行 HEAD 逐项相等。运行结束前持久写出 `evidence/T02/raw/batches.json`、同批独立受控原件清单、Network/HAR、截图 OCR、响应、逐请求日志及公开脱敏索引；逐 ID 记录动作、身份、资源前缀、命令原文与真实退出码、结果和证据路径，报告新增/剩余 ID。权限拒绝逐 ID 记 `BLOCKED`，未执行记 `NOT_RUN`；导航探针、旧静态 275/254/44 及未执行动作均不得计通过。首批检查点的 done 只表示批次文件实际存在、1～5 个 ID 逐件原件哈希/权限/敏感扫描可核、执行与服务 SHA 相同且真实命令/退出码已记；T02 总 done 仍以全量 verify 为准。首批落盘并核验前不拆后续批次；之后仅可派 ID 与文件均不重叠的批次，由单一汇合者合并清单。若 W0/W1a、首批业务动作或扫描失败，保留已完成批次，逐项报告失败命令、stderr 摘要、退出码、剩余 ID 和修复分支；证据/环境问题由同一执行者在固定工作树修复，产品缺陷走 T-FIX 并重过 Task 门，不以再次重采整包代替首批交付。</first_batch>
  <first_batch_verify>首批检查点须先在本任务十文件写集内实现可执行的 `.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/collect_t02.py --verify-first-batch`，并补对应单测。该命令逐 ID 核真实 B/C 业务动作及 I 前置、身份与资源前缀、命令及真实退出码、执行/API/前端/隔离 schema 的同一最终 SHA、逐件原件相对路径/字节数/SHA-256、目录 0700/文件 0600，以及 Network/HAR、截图 OCR、响应和逐请求日志的脱敏扫描；`BLOCKED`、`NOT_RUN`、导航探针均不计成功。至少一个可访问 B/C 业务动作成功且本命令退出 0，方可声明首批检查点 done；否则保留批次和失败证据，T02 仍 pending。首批检查点不能替代下方 T02 全量 verify/done。</first_batch_verify>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN,T02-PROGRESS}.md; .specs/web-delivery-acceptance/evidence/{01-env,02-1-auth,02-denominator}.md; .specs/web-delivery-acceptance/evidence/{T01,T02-1,T02}/raw/**/*; .specs/web-delivery-acceptance/evidence/T01/local-runtime/**/*; backend/main.py; backend/config.py; frontend/src/App.tsx; frontend/src/pages/*; scripts/e2e/README.md; scripts/acceptance/{bootstrap_local_auth,test_bootstrap_local_auth,collect_t02,test_collect_t02,check_evidence,test_check_evidence}.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/01-env.md; .specs/web-delivery-acceptance/evidence/02-1-auth.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; .specs/web-delivery-acceptance/REQUIREMENT.md; scripts/acceptance/collect_t02.py; scripts/acceptance/test_collect_t02.py; scripts/acceptance/check_evidence.py; scripts/acceptance/test_check_evidence.py; scripts/acceptance/bootstrap_local_auth.py; scripts/acceptance/test_bootstrap_local_auth.py; .specs/web-delivery-acceptance/T02-PROGRESS.md</write_files>
  <action>先修正 T02-1 脚本和测试的批次/授权来源校验；同时修正校验器旧约束：公开索引核稳定代码内容标识，私有清单核最终执行 HEAD，接受 `W0 evidence checks: PASS` 但不把未核 AC 当 PASS；测试覆盖索引或其他 tracked 提交改变 HEAD、旧 SHA/缺件/错误来源、实例/端口/schema/批次不符及 T01 checker 非零或缺真实回执时写库前零副作用拒绝；公开索引仅标待验而受限绑定完整、T01 checker 退出 0 时应可继续。以 `python3.14 -m venv .specs/web-delivery-acceptance/.venv-t01` 建任务私有环境，安装 `backend/requirements.txt` 并核解释器为 3.14.6；新实现提交改变 HEAD 后，在新 HEAD 重采并运行 T01 的完整精确 verify，退出 0 后再重采并运行 T02-1 的完整精确 verify，退出 0 后才开始 T02 实时 I/B/C 分母；`01-env.md` 只在冻结前写稳定 handoff 定位、代码内容标识和待验状态；`02-1-auth.md` 的 tracked 更新也须在采集前提交。任何 tracked 提交均使旧 W0/W1a 原件和退出 0 回执作废：在新 HEAD 重采、重交接、重验后才能写库或计入 T02 批次。实际实例、端口、schema、批次、最终 SHA、逐件原件和 T01 checker 退出 0 只从受限 manifest/probe 与真实命令回执核验；公开索引不得作为最终运行值或 PASS 的依据。当前 SHA 缺可按 handoff 逐件核验的受限原件及独立清单时，在固定工作树重采；旧 SHA 的索引和通过记录不得抵扣。私有原件仅写入各任务既有获准且被 ignore 的目录，不公开原件。以 MALI-63 分支 agent/agent/mali-63、cf475fef 的 02-denominator.md 和既有 70 件受限原件清单为恢复起点；先核该提交与当前执行 HEAD 的差异，不覆盖已采的 275 个 I handler/owner 静态映射。只从本任务 checkout 启动同批本地 MySQL/API/前端；使用 T02-1 五个隔离会话对受控 OpenAPI 发请求，明确匿名 401 与已认证 200，不修改全局认证中间件或公开 OpenAPI。真实浏览器逐身份/状态采 B/C 可达分母，按路由/页面至多 5 ID 一批写持久检查点，记录命令、退出码、时间、身份、服务 SHA、输出索引与差异；B/C 功能动作未执行仍记 NOT_RUN。70 件旧原件若有独立受控来源，先逐件核相对路径/字节数/SHA-256，失败即重采，不从 Git blob 或其他 checkout 冒充；新增原件同样制清单。原件只存任务私有 0700 目录、0600 文件；`evidence/T02/raw` 属运行证据路径而非 Git 写集，恢复前先核本地 ignore 生效，禁止提交到 Git 或作为公开附件；扫描 Network/HAR、截图 OCR、响应和逐请求日志，公开证据仅留脱敏索引。相同提交的干净检出从独立清单恢复或重采后重跑精确 verify，失败保留原因与 stderr 摘要。全部批次完成后统一核附录 A/B/C、34 流程 I/241 独立 I 与 44 C 引用，冻结唯一 owner、资源分区、逐批确切用例文件及 I 前置；若实测分母变动，先修矩阵并重过 Task 门。登记远端始终 NOT_VERIFIED。</action>
  <verify>test "$(.specs/web-delivery-acceptance/.venv-t01/bin/python --version)" = "Python 3.14.6" &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_collect_t02.py' &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_check_evidence.py' &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/collect_t02.py --verify &amp;&amp; .specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/check_evidence.py --task T02 &amp;&amp; git diff --check</verify>
  <done>AC-1/4/8：同批受控 OpenAPI 已认证 200、匿名 401 和五身份浏览器会话实测；I/B/C 全部持久批次命令、退出码、输出、差异及唯一 owner 无漏无重；70 件旧原件或逐件重采替代均有独立来源与哈希核对，干净检出同 SHA 复验和敏感扫描通过。任一缺件、B/C 分母或批次缺失、命令失败均阻塞，不以静态 275/254/44 或历史 PASS 解锁 T03～T05。</done>
  <depends_on>T02-1</depends_on><auto>true</auto>
</task>

<task id="T03" parallel="true" status="pending">
  <name>身份、Agent、工具、工作流、编排路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/03-api.md; backend/tests/test_acceptance_03.py</write_files>
  <action>只执行 T02 分配给 T03 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；共享 fixture 不写。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T03 &amp;&amp; cd backend &amp;&amp; python3 -m pytest tests/test_acceptance_03.py</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；失败不抵扣。</done>
  <depends_on>T02</depends_on><auto>true</auto>
</task>

<task id="T04" parallel="true" status="pending">
  <name>项目、任务、执行、会话、指标、告警、审计路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/04-api.md; backend/tests/test_acceptance_04.py</write_files>
  <action>只执行 T02 分配给 T04 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；共享 fixture 不写。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T04 &amp;&amp; cd backend &amp;&amp; python3 -m pytest tests/test_acceptance_04.py</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；失败不抵扣。</done>
  <depends_on>T02</depends_on><auto>true</auto>
</task>

<task id="T05" parallel="true" status="pending">
  <name>其余非微调路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/05-api.md; backend/tests/test_acceptance_05.py</write_files>
  <action>只执行 T02 分配给 T05 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；微调批次接口排除。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T05 &amp;&amp; cd backend &amp;&amp; python3 -m pytest tests/test_acceptance_05.py</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；T03～T05 集合覆盖实时 I 分母。</done>
  <depends_on>T02</depends_on><auto>true</auto>
</task>

<task id="T06" parallel="true" status="pending">
  <name>P-01～P-13 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api,06-web}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/stores/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/06-web.md; scripts/e2e/cases/06-run.mjs</write_files>
  <action>按 T02 的不超过 5 ID 批次逐 B 行真实浏览器鼠标、键盘、关键读屏、反馈、Network 全链、适用库/日志及无权、空态、错误反馈、数据不变；B-008/B-207～231 的每个挂载请求单查，B-214 包含 I-113。无请求的本地操作明记。逐行实测 panel/chip 计算样式、对比度阈值与图表同源逐点替代数据；记录本组全部 .panel/.chip B-ID 回归集合。按 T01 契约扫描本组原始 Network/HAR、截图、响应、逐请求日志，疑似命中仅报位置/类别，扫描或脱敏失败即阻塞。</action>
  <verify>node scripts/e2e/cases/06-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T06</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态、受控原始证据的扫描结果、脱敏证据索引、失败/阻塞原因；扫描失败或未处置敏感命中不得通过，不以组级成功代替。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>true</auto>
</task>

<task id="T07" parallel="true" status="pending">
  <name>P-14～P-27 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api,07-web}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/components/*; frontend/src/stores/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/07-web.md; scripts/e2e/cases/07-run.mjs</write_files>
  <action>按 T02 的不超过 5 ID 批次逐 B 行真实浏览器操作与四层证据，核无权、空态、错误反馈和数据不变；ProjectDetail 和 EntityMonitor 每张图核同源标题、单位、范围、逐点可读替代内容、键盘/读屏、空态/失败/更新；panel/chip 计算样式、对比度阈值及全部使用 B-ID 回归集合逐行记录。按 T01 契约扫描本组原始 Network/HAR、截图、响应、逐请求日志，疑似命中仅报位置/类别，扫描或脱敏失败即阻塞。</action>
  <verify>node scripts/e2e/cases/07-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T07</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态、受控原始证据扫描结果与脱敏索引；扫描失败或未处置敏感命中不得通过，图表和共享样式缺口逐行判定。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>true</auto>
</task>

<task id="T08" parallel="true" status="pending">
  <name>P-28～P-38 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api,08-web}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/stores/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/08-web.md; scripts/e2e/cases/08-run.mjs</write_files>
  <action>按 T02 的不超过 5 ID 批次逐 B 行真实浏览器鼠标、键盘、关键读屏、反馈、Network 全链、适用库/日志及无权、空态、错误反馈、数据不变；panel/chip 计算样式、对比度阈值及全部使用 B-ID 回归集合逐行核对；无请求动作明记。按 T01 契约扫描本组原始 Network/HAR、截图、响应、逐请求日志，疑似命中仅报位置/类别，扫描或脱敏失败即阻塞。</action>
  <verify>node scripts/e2e/cases/08-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T08</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态、受控原始证据扫描结果与脱敏索引；扫描失败或未处置敏感命中不得通过，T06～T08 集合覆盖实时 B 分母。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>true</auto>
</task>

<task id="T09" parallel="false" status="pending">
  <name>复杂项目 44 个 C 行端到端验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{01-env,02-denominator,03-api,04-api,05-api,06-web,07-web,08-web,09-project}.md; backend/routes/*.py; frontend/src/pages/*; scripts/e2e/cases/09-run.mjs; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/09-project.md; scripts/e2e/cases/09-run.mjs</write_files>
  <action>在 T01 隔离环境、合成身份、只读库/日志权限和证据保留范围明确且核实后，独占合成资源，按同一真实项目链将 44 C 行切为每批至多 5 行的串行批次；每批运行定向浏览器命令，核退出码、同次 B/全部适用 I、页面反馈、适用库状态和逐请求日志，写持久检查点后释放 slot。逐行分别记录现有操作的单项判定与复杂项目贯通判定；真实失败或必需前置缺失才阻塞依赖批次，未依赖行仍继续取证，禁止跳行，超时缩批。按工具→工作流→Agent→编排→C3.9 真实 Agent↔工作流绑定→C1.2 项目 ID→C4.2 任务 ID→C5.1 执行状态、反馈及同次日志→C5.3 会话/空态、C5.4 所选任务回放/零运行空态、C6.2 指标/空态、C6.3 告警列表/空态、C6.4 审计事件/空态及各自查询范围核对现行契约。C5.1 无产品运行 ID 时记“无运行”，不单凭缺新增 ID 判现有执行失败或阻塞后续批次；C5.4 仅记录实际可见的平台 Agent 运行 ID，不充当产品运行 ID。WD-REQ-01 的真实绑定仍须核验，实际无绑定入口时阻塞 C3.9 及依赖它的完整配置链；WD-REQ-02/03 的新增告警/审计稳定归属记 MALI-13 静态缺口，不单凭该缺口阻塞现有列表/空态操作。逐行区分静态缺口、待运行取证、实际失败；无稳定产品归属只记“产品归属待独立 change”，不得以名称、owner、时间、全局列表或 acceptance_batch_id 冒充本项目贯通通过。</action>
  <verify>node scripts/e2e/cases/09-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T09</verify>
  <done>AC-6～9：44 C 行逐行有现行操作的四层适用证据、单项与贯通状态及静态缺口/待运行取证/实际失败分级；真实失败或必需前置缺失的依赖行标阻塞，缺 MALI-13 新增归属不冒充失败或通过；WD-REQ-01 真实绑定已核或如实阻塞，全局 B 行仍独立验收。</done>
  <depends_on>T01,T02,T03,T04,T05,T06,T07,T08 中相关前置行</depends_on><auto>true</auto>
</task>

<task id="T10" parallel="false" status="pending">
  <name>补齐前端 lint 验证门禁</name>
  <read_files>frontend/package.json; frontend/package-lock.json; frontend/eslint.config.js; frontend/tsconfig.json; frontend/src/*; scripts/ci.sh; .specs/web-delivery-acceptance/DESIGN.md; .specs/web-delivery-acceptance/evidence/10-supply-chain.md</read_files>
  <write_files>frontend/package.json; frontend/package-lock.json; frontend/eslint.config.js; scripts/ci.sh; .specs/web-delivery-acceptance/evidence/10-supply-chain.md</write_files>
  <action>当前 frontend/package.json 无 lint 脚本及 ESLint 直接依赖；以现有 npm lock 为唯一锁文件，用 npm 更新最小稳定版 ESLint 依赖及 lock，增加 lint 脚本和必要配置；scripts/ci.sh 增加同一 lint 门禁，并修正 Vitest 与生产构建经 tail 管道掩盖失败的退出码传播。对测试和构建分别做可控失败注入或等效验证，确认脚本返回非零，再恢复正常运行并记录命令、输出和退出码。合入前逐个新增依赖核官方 npm registry 来源、非 prerelease 的确定版本、lock 解析版本和 integrity 一致性、已知漏洞；将执行命令、结果、退出码及脱敏输出索引写入本任务供应链证据。来源、版本、lock、漏洞或安装检查失败即阻塞。实际执行 scripts/ci.sh 并记录命令、输出索引与退出码。不改业务代码、不全仓格式化；真实前端验证输出由 T11 归档。</action>
  <verify>cd frontend &amp;&amp; npm view eslint version dist.tarball --json --registry=https://registry.npmjs.org/ &amp;&amp; npm ci --ignore-scripts --dry-run &amp;&amp; npm ls eslint --depth=0 &amp;&amp; npm audit --audit-level=high &amp;&amp; pnpm typecheck &amp;&amp; pnpm lint &amp;&amp; pnpm test &amp;&amp; cd .. &amp;&amp; bash scripts/ci.sh</verify>
  <done>新增依赖的可信来源、确定稳定版本、lock 解析版本/integrity 和漏洞检查均有命令、结果与退出码且通过；Vitest 与构建失败均能使 scripts/ci.sh 非零退出，并保留两次失败注入或等效验证的命令、输出和退出码；前端验证及 scripts/ci.sh 正常实跑有真实命令、输出与退出码，任一失败不报通过。</done>
  <depends_on>T02</depends_on><auto>true</auto>
</task>

<task id="T11" parallel="false" status="pending">
  <name>最终 I/B/C 对账与验收报告</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN,TEST,UAT}.md; .specs/web-delivery-acceptance/evidence/*.md; frontend/package.json; backend/tests/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/TEST.md; .specs/web-delivery-acceptance/UAT.md</write_files>
  <action>按实时分母对 I/B/C 的通过、失败、阻塞、未测、排除做逐行集合核对；核资源 ID、证据索引、依赖扫描、AC 与剩余风险。TEST 写五轮金字塔状态，UAT 写逐 AC 判定；先复核 T10 对 Vitest 与构建失败退出码传播的失败注入或等效验证证据，缺证据即阻塞；再独占隔离环境在 T11 串行执行并归档后端全量 `python3 -m unittest discover -s tests`、前端 `pnpm typecheck &amp;&amp; pnpm lint &amp;&amp; pnpm test`、共享全量 `bash scripts/e2e/run_e2e.sh`，每项记运行批次、实际输出索引、退出码及失败/未运行原因。对全部原始 Network/HAR、截图、响应、逐请求日志复核扫描结果、受控路径和最小访问授权、保留期限与到期清理执行记录；疑似命中仅报位置/类别，扫描失败、越权可见或逾期未清理即阻塞。失败行须有已批准 T-FIX 及复验或保留失败。</action>
  <verify>bash scripts/ci.sh --with-e2e &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T11 &amp;&amp; git diff --check</verify>
  <done>AC-1～14、五轮 TEST/UAT、44 C 行与全部 I/B/C 分母分子集合无漏无重；T10 的测试与构建失败退出码传播证据已复核，后端、前端、共享全量 E2E 各有真实命令/批次/输出/退出码且通过，证据脱敏、受控访问和到期清理可核；未运行、失败、缺层或错误关联均非零且不得记通过。</done>
  <depends_on>T03,T04,T05,T06,T07,T08,T09,T10; 全部已批准 T-FIX</depends_on><auto>true</auto>
</task>

## 失败行修复准入

仅在 T03～T09 有可复现失败和单一根因后新建 `T-FIX-xx`：独立 `read_files`、具体且唯一的源文件 `write_files` 加独占 `evidence/fix-xx-retest.md`、原 I/B/C 行同条件复验命令与共享页面回归、`git diff --name-only` 边界核对；逐项重过 Task 门及自动化投票。公共契约/schema/鉴权改动另评估，不预授权。`.panel/.chip` 修复要列全使用页面和 B-ID；图表修复归失败行所在页面/组件，跨组共享文件串行锁定。未发现失败则不创建修复任务。

## 门禁与自检

- [x] MALI-97 本次修订仅在 T02 增加 tracked `T02-PROGRESS.md`；T02 的 7 字段、原有十文件、AC-1/4/8、精确 verify 和 W0→W1a→首批→全量依赖顺序保留。新增文件是可恢复检查点，属于 DESIGN §0.5.1 的验收证据范围，未触禁动清单；T03～T08 并行边与 T-FIX 准入不变。
- [x] 受限原件逐件来源/字节数/SHA-256/权限/同 SHA 校验、实际 `git check-ignore -v`、durable 交接与失败续跑判据已写明；`443abc70` 的 13/1 退出和 0 业务批次均不抵扣。本次 Task 门四席 4/4 通过，旧票不抵扣本次修订。

### MALI-97 受限交接与进度文件修订 Task 门（2026-11-09，基线 `3d873f71`）

- 🟫 工程效能专家 ✅：`TASK.md:27-33,59,83-90` 的 W0→W1a→首批→全量屏障、首批定向 verify、至多 5 ID 与全局至多 3 人可执行；`git show --format= --check 3d873f71` 退出 0。
- 🟦 架构师 ✅：`TASK.md:83-90,186` 将固定工作树、最终 HEAD、服务与证据同 SHA、T-FIX 隔离写明；`git show --format= --check 3d873f71` 退出 0。
- 🟩 研发负责人 ✅：`git diff --name-only 3d873f71^ 3d873f71` 仅列 TASK.md、STATE.md；`TASK.md:87` 保留原十文件且只增加 `T02-PROGRESS.md`，失败续跑与写集边界可核。
- 🔴 资深测试工程师 ✅：`TASK.md:59,84-90` 明确当前 SHA 原件、权限、脱敏、首批真实 B/C 动作及全量双 verify；13/1 退出与 0 批次仍 pending。
- 结果：4/4 ✅，无反对票或待二次确认的严重问题；任务计划进入 4-dev。此票只放行执行，不抵扣 W0/W1a/T02 运行时验收。T02 pending，T03～T11 锁定；先在固定工作树合入任务源，再按最终 HEAD 续跑。

### MALI-67 T02 修订依据与待复核

MALI-63 在 `agent/agent/mali-63` 的 `cf475fef` 留有 70 件受限原件恢复和哈希比对方法；其同 SHA 干净检出复验单测 11/11 通过、checker 退出 1、`git diff --check` 退出 0。checker 八项阻断归为：认证 OpenAPI 401、浏览器缺有效会话、B/C 实时分母缺失、B/C 批次缺失、ID 集合与计数无法对账。`backend/main.py:317-359` 显示 OpenAPI 经过认证中间件，现有 T02 写集仅证据与需求文档，无法落下 bootstrap/探针脚本。T02-1 因此只授权新验收脚本及测试；T02 扩写收集脚本和校验器测试的写集，不授权产品鉴权更改。旧 I=275 的静态 handler/owner 对账仅作候选，不能抵扣实时探针；B/C 功能未运行仍为 NOT_RUN，登记远端为 NOT_VERIFIED。

- [x] 本次修订的 T02-1/T02 均有 id/name/read_files/write_files/action/verify/done/depends_on/auto；新增写集属于 DESIGN §0.5.1 的验收工具范围，未触禁动清单。
- [x] 两项 verify 均为落盘实现后可执行命令；T02-1 → T02 → T03～T05 为无环串行屏障，不改变 T03～T08 的后续并行波次。
- [x] 本次修订的依赖分析与波次调度已回收：T01→T02-1→T02 为串行屏障，T03～T05 独立，B/C 按关联行检查点滚动且同项目串行；T10 无法证明运行资源隔离时用独立静默窗口。T02 冻结前的具体 I→B→C 批次、用例文件、资源前缀仍为待实测输入，不能据静态基线放行。
- [x] 本次修订的逐 task 自动化三票与 Task 门四席意见已按 `d3a225b8` 收齐；以下 2026-11-05 票仅证明旧版 TASK，不计本次票数。

- [x] 连续 T01～T11，每项含 id/name/read_files/write_files/action/verify/done/depends_on/auto；T03～T08 可并行，依赖图无环。
- [x] write_files 对齐 DESIGN §0.5.1 的验收与最小测试能力边界，未纳入禁动的微调、生产数据、历史 change；共享写入以独占 owner 和 T-FIX 单写锁约束。
- [x] verify 均为可执行命令；T01 创建校验器，4-dev 须实跑并核真实输出，计划文档不等于功能通过。
- [x] W0～W5、T10 首个空闲 slot、全局至多 3 slot、每批至多 5 ID、T11 独占全量 E2E 与资源冲突串行条件已列。
- [x] 本轮 `96014ce7` Task 门四票已收齐，3/4 赞成；工程效能专家反对意见已落实为 T10 退出码传播修复与 T11 证据复核。旧提交 `0c3002c2` 的 4/4 票不计入本轮。研发负责人、资深测试工程师、安全审计师对 T01～T11 逐项均投 👤，`<auto>true</auto>` 已定稿。

### 本轮 Task 门裁决（2026-11-05）

- 工程效能专家 ❌：`96014ce7:TASK.md:25-31,35,133-138` 的批次和并行成本可行；`scripts/ci.sh:54-63` 的 Vitest/构建经 `tail` 管道可能吞掉失败退出码。本版 T10 action/done 明确修复并实测，T11 复核失败证据。反对票照实保留，不改写为赞成。
- 架构师 ✅：`96014ce7:TASK.md:25-47,131-138,161-163` 的唯一 owner、C 行双判与变更边界符合 `DESIGN.md:65-79,108-121,127-130`；`git show --format= --check 96014ce7` 退出 0。
- 研发负责人 ✅：`96014ce7:TASK.md:25-35,51-170` 的写入边界、逐批证据及 T-FIX 准入可执行；`git show --format= --check 96014ce7` 退出 0。
- 资深测试工程师 ✅：`96014ce7:TASK.md:29-31,35-47,51-159` 的逐行证据、AC/五轮 TEST/UAT 与 verify/done 可核；当前票不代表功能已验收。
- 结果：3/4 ✅ 按 R13.2 进入 4-dev，工程效能反对意见及修复验收条件如上。逐 task 自动化三票一致：T01～T11 均 👤，故全部 `<auto>true</auto>`。本阶段只裁定任务计划，未执行功能验收。

### MALI-67 Task 门裁决（2026-11-07，基线 `d3a225b8`）

- 🟫 工程效能专家 ✅：`TASK.md:16-31,77-79,157-159` 的逐批 I→B→C 放行、全局 3 slot、同项目 B/C 串行、每批 ≤5 ID 与 T10 资源隔离/静默窗口可核；T02 须先冻结实时分母、用例文件和资源前缀并完成原件复验。此票只认可计划。
- 🟦 架构师 ✅：`TASK.md:27,29,37,43-49,66-80,143-150,175` 的身份脚本边界、真实 handler/page owner 与 C/B 行级依赖可行；共享契约 T-FIX 另审。`git show --format= --check d3a225b8` 退出 0。
- 🟩 研发负责人 ✅：`TASK.md:53-170,175` 的逐任务写集、verify/done 和修复准入明确；T01/T02 共享校验器串行，T02-1 不暗改产品鉴权或 schema。`git show --format= --name-only d3a225b8` 仅 TASK.md，`git show --format= --check d3a225b8` 退出 0。
- 🔴 资深测试工程师 ✅：`TASK.md:29-33,53-170` 的逐行证据、批次检查点、缺证非零及 T11 五轮 TEST/UAT 覆盖 `REQUIREMENT.md:19-116` 的 AC-1～14；实际探针与功能结果仍须实测。`git show --format= --check d3a225b8` 退出 0。
- 结果：4/4 ✅ 按 R13.2 放行到 4-dev；无反对票或待二次确认的严重问题。T02 未通过，W0→W1a→W1b 串行执行，T02 验收通过前 T03～T11 不释放；旧静态 275/254/44、MALI-63 checker 退出 1 和未运行探针均不得记通过。
- 逐 task 自动化票：T01、T02-1、T02、T03、T04、T05、T06、T07、T08、T09、T10、T11 均为研发负责人 🤖、资深测试工程师 👤、安全审计师 🤖，各 2/3 为 🤖。测试席要求人工核实真实环境、原件或语义，作为执行时必须提供的可核证据；工作区内任务依 multica-protocol R13 均维持 `<auto>true</auto>`，不把计划票当成 verify 通过。越过隔离环境、生产数据、凭据外发或危险配置边界须按实际动作另行裁决。

### MALI-67 W0 边界修订 Task 门（2026-11-07，基线 `7ef3357e`）

- 🟫 工程效能专家 ✅：`TASK.md:10-14,29-31,58-72` 将 W0 同 SHA 健康、只读库、受限日志与 W1a 五身份登录分开；T01 获 `.gitignore` 和校验器写权，`--task T01` 只核 W0 可取得的证据。`git diff-tree --no-commit-id --name-only -r 7ef3357e` 仅 TASK.md，`git show --format= --check 7ef3357e` 退出 0。
- 🟦 架构师 ✅：`TASK.md:29-31,55-72` 将 W0 限于执行 SHA 的服务健康与库归属、本任务隔离 schema 的只读主体读成功/写拒绝、受限日志读成功/写拒绝；登记 `./logs` 缺口保持 NOT_VERIFIED，五身份登录与认证 OpenAPI 留给 T02-1。
- 🟩 研发负责人 ✅：`TASK.md:55-72` 的 T01 写集含 `.gitignore`、校验器及 `01-env.md`；T02-1 独占 bootstrap 脚本、测试和 `02-1-auth.md`，沿用 T01 的 ignore，无重叠争写。`git show --stat 7ef3357e` 仅 TASK.md，`git show --format= --check 7ef3357e` 退出 0。
- 🔴 资深测试工程师 ✅：`TASK.md:31,55-72` 的同 SHA 健康、只读主体读成功/写拒绝及受限日志探针均有可核判据；`--task T01` 退出 0 才放行 W1a，登记入口仍为 NOT_VERIFIED。`git diff 7ef3357e^ 7ef3357e --check` 退出 0。
- 结果：4/4 ✅，无反对票或待二次确认的严重问题，按 R13.2 放行修订后的任务计划进入 4-dev。逐 task 复投：T01、T02-1 均为研发负责人 🤖／资深测试工程师 👤／安全审计师 🤖，各 2/3 🤖；维持 `<auto>true</auto>`。测试席要求的环境、原件、权限及会话真实性仍须执行时实测，不能以本票抵扣。
- 自检：T01/T02-1 的 7 字段、DESIGN 写集边界、可执行 verify、AC 对应及 W0→W1a→W1b 无环依赖已核；本轮修订未改变 T03～T11 的并行波次或写集。执行检出须先纳入本版 TASK，重验 W0/T01 的真实命令、输出和退出码；W0 尚未通过，W1a/W1b 与 T03～T11 继续锁定。既有 HTTP 200、`root@localhost`、缺失的 `./logs` 和旧 checker 退出 1 均不计通过。

### MALI-67 T01 原件恢复扩围复核（基线 `75c7fbde`）

- Task 门首轮 2/4：工程效能、架构赞成；研发负责人指出 T02-1 私有 `raw/**/*` 未列入写集，资深测试工程师指出 T01 校验器未要求将每件原件与独立受控清单核相对路径、字节数和 SHA-256。两项反对均按各自证据修入 T01/T02-1；旧票不抵扣修订版。
- T01/T02-1 自动化策略首轮三席均投 🤖，仅限本任务隔离环境与私有运行证据；生产、共享角色、凭据外发等越界动作仍须另行裁定。修订版需重过 Task 门；W0/T01 和 W1a/T02-1 当前均未通过，W1b/T02 及 T03～T11 继续锁定。

### MALI-79 合并回退修复 Task 门（2026-11-07，基线 `e2b6eebc`）

- 🟫 工程效能专家 ✅：`TASK.md:10-35,59-87` 的 W0→W1a→W1b 串行、全局 3 个执行者、T10 资源冲突时静默窗口，以及 T01/T02-1/T02 精确 verify 可执行；`git diff --exit-code c3321d67 e2b6eebc -- .specs/web-delivery-acceptance/TASK.md` 退出 0。运行时 verify 尚未执行。
- 🟦 架构师 ✅：`TASK.md:10-14,29,39,59-86` 的隔离环境→五身份认证→实时分母顺序及实际 handler/页面唯一 owner 符合 `DESIGN.md:22-25,45,65-69`；同一 TASK diff 命令退出 0。
- 🟩 研发负责人 ✅：`TASK.md:79-87` 恢复 T02-1 依赖、六文件写集和本 issue 精确 verify；同一 TASK diff、三项祖先检查及 `git show --format= --check e2b6eebc` 均退出 0；修订提交仅改 TASK.md/STATE.md。
- 🔴 资深测试工程师 ✅：`TASK.md:59-87` 的依赖、verify/done 对应 `REQUIREMENT.md:21-24,40-45,68-73,82-115`；同一 TASK diff 退出 0。T02 运行时及同 SHA 干净检出仍须实测。
- 结果：4/4 ✅，无反对票或待二次确认的严重问题；仅放行修复后的任务计划。T02 保持 pending，T03～T11 锁定；开发执行须先从可检出的修复提交依序复验 W0→W1a，再采集 T02。


### MALI-79 当前批次 schema 绑定修订 Task 门（2026-11-07，基线 `626efc0e`）

- T01 在 `80d2c72` 的干净检出重采并精确 verify 退出 0；T02-1 单测 4 项退出 0，但脚本当前从旧索引选中 `wda_t01_20261107_r2`，完整 verify 未执行。新批次为 `wda_t01_m79_20261107`，旧 schema 非本轮所有，禁止认证写入。
- 本轮只修 T02-1 的 read_files、action、done 与状态；原有脚本/测试/证据 write_files 及精确 verify 命令不变。W0→W1a→W1b 依赖不变；门禁通过后仍须运行时实测，T02-1 pending、T02 pending、T03～T11 锁定。
- 🟫 工程效能专家 ✅：`626efc0e:TASK.md:69-76,79-86` 将清单、端口、schema、SHA 与实际连接核对前置于写入；旧批次/歧义由原脚本及单测写集拒绝，W0→W1a→W1b 串行屏障和精确 verify 不变，新增一次前置核对及负例测试。
- 🟦 架构师 ✅：`626efc0e:TASK.md:69-76` 以本轮 W0 verify、T01 私有清单和脱敏索引锁定来源，并核 `DATABASE()`、服务 datasource 与授权范围；`git show --format= --check 626efc0e` 退出 0，符合 `DESIGN.md:22-24,48,65,75`。
- 🟩 研发负责人 ✅：`626efc0e:TASK.md:71-76` 维持 T02-1 原写集，旧批次/歧义须零写入拒绝；现有 `bootstrap_local_auth.py:169-180` 硬编码旧 schema，必须在执行阶段修复。`git diff-tree --no-commit-id --name-only -r 626efc0e` 仅列 TASK.md、STATE.md；`git show --format= --check 626efc0e` 退出 0。
- 🔴 资深测试工程师 ✅：`626efc0e:TASK.md:69-76` 要求覆盖旧批次在前、清单缺失/歧义及连接不匹配时零副作用拒绝；`TASK.md:74-75` 的精确 verify 和同 SHA 干净检出是可判定放行条件。
- 结果：4/4 ✅，无反对票或待二次确认的严重问题；本轮任务计划进入 4-dev。新 SHA 的 W0/W1a/W1b 运行时 verify 均未执行，T02-1/T02 保持 pending，T03～T11 继续锁定；开发执行须从 `626efc0e` 顺序实测 W0→W1a→W1b。

### MALI-79 固定工作树与首批交接修订 Task 门（2026-11-09，基线 `3a19ec29`）

- 🟫 工程效能专家 ✅：`TASK.md:81-82,84,86-88` 规定单一执行者、W0→W1a→首批串行、首批后非重叠批次及既有全量 verify；`git show --format= --check 3a19ec29` 退出 0。
- 🟦 架构师 ✅：`TASK.md:81-88` 要求合入实际执行分支后以最终 HEAD 绑定执行检出、API/前端及隔离 schema，拒绝旧 SHA/缺件；同一 `git show` 检查退出 0。
- 🟩 研发负责人 ✅：`TASK.md:81-88` 的十文件写集、失败分支、全量 verify/done 保持边界；`git diff --name-only 7f3c7ede 3a19ec29` 仅有 TASK.md/STATE.md，同一 `git show` 检查退出 0。
- 🔴 资深测试工程师 ❌：`TASK.md:82` 的首批 done 原缺独立可执行验证；`collect_t02.py:212-229` 仅有全量 `--verify`，`check_evidence.py:900-982` 要求完整分母，无法独立判定 1～5 ID 首批。已在 T02 增加 `<first_batch_verify>`，要求定向命令、逐 ID 原件/同 SHA/权限/脱敏核验以及至少一个真实 B/C 业务动作成功；`BLOCKED`/`NOT_RUN` 不算成功。此项须在执行写集内实现并实跑，未通过不得报首批 done。
- 结果：3/4 ✅，按 R13.2 放行任务计划；测试席反对意见与补验条件如上。T02 `<auto>true</auto>` 只适用于任务工作树内可逆实现及私有证据；运行时 W0/W1a/T02 尚未通过，T02 pending，T03～T11 锁定。执行前先将本修订合入固定工作树并按新的最终 HEAD 复核。
