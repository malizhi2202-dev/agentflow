# TASK：Web 端交付验收

- **Change ID**：`web-delivery-acceptance`
- **依据**：`CHANGE.md`、`REQUIREMENT.md` 附录 A/B/C/D、`DESIGN.md` §0/§2、`UI-DESIGN.md` §4/§5；G1、需求门、G2、G2a 均已通过。
- **范围**：只拆验收、缺陷准入和对账；本阶段不执行功能测试或修复。275 I、254 B、44 C 是 2026-11-04 静态基线，不是运行时分母或通过数。

## 波次与依赖

```text
W0  T01 隔离环境与身份
 ↓
W1  T02 实时分母与唯一 owner 冻结
 ↓
W2  T03[P] T04[P] T05[P]   接口逐行取证，至多 3 个并行
 ↓ 关联 I 行取证后可滚动释放页面组
W3  T06[P] T07[P] T08[P]   页面逐行取证，至多 3 个并行
 ↓
W4  T09 复杂项目 44 行
 ↓
W2 起空闲 slot  T10 验证门禁补齐；按失败证据另建 T-FIX-xx，逐项重过 Task 门
 ↓
W6  T11 最终对账
```

W2/W3/T10 滚动重叠时全局同时最多 3 个执行者。并行组各用独立合成身份、fixture 前缀、项目/记录集合和浏览器 profile；数据库写测试必须使用隔离库/事务或命名空间，否则冲突组串行。T09 独占复杂项目资源账本。`TEST.md`、`UAT.md` 只由 T11 写；`REQUIREMENT.md` 只由 T02 写。T-FIX 涉共享 `App.tsx`、stores、`ui.css`、`tokens.css`、Panel/Chip 时单一写锁。

**T01 已确认边界（2026-11-05）**：用户确认 `192.168.36.129` 为自己的非线上环境，批准现存 `agentflow` schema 用于本次隔离测试，并指定项目内 `.logs/` 存业务日志；此前只读核查未创建账号或测试数据。`.logs/` 当前不存在，由 T01 在其 `write_files` 范围内建立本次业务日志目录；不得把 `.logs/` 误当验收工件或删除其中非本次生成的记录。T01 原始 HAR/Network、截图、响应只可写入项目内独立的 `.acceptance-raw/web-delivery-acceptance/T01-<本次唯一批次>/`；批次名前缀必须是 `T01-`，目录权限 0700、文件 0600，仅本次获授权执行者可访问。T01 在 `.gitignore` 加入该原始材料根目录的忽略规则并以 `git check-ignore` 核验；原始材料不得提交、上传附件或写入公开工件。正式 `REQUIREMENT.md` 附录 B/C/D 的五类操作身份固定为：`guest`→访客（未登录，不创建账号）、`admin`→管理员、`owner`→负责人、`participant`→获授权参与者、`operator`→Agent/运行时操作者。后四类仅创建带本次唯一前缀的合成账号；实际系统角色及项目授权必须在 T01 探针前逐一核对并记录，不能以这些标签代替权限证明。库仅限已授权的 `agentflow` schema，不触及其他 schema、生产数据或未归属服务。脱敏的验收结论、命令与索引保留在 `.specs/web-delivery-acceptance/evidence/`；本次生成的原始材料、临时业务日志与合成测试数据在各自产生任务结束时按可核对清单清理，T11 复核全局清理。先在原始件存在时逐件扫描，记录文件相对路径、类型、扫描工具/版本、扫描时间、退出码、脱敏结果索引及疑似命中处置，再仅按本次前缀清理；脱敏扫描记录另保存清理清单、清理命令/退出码及清理后不存在性检查命令/退出码。清理后 T01/T11 依据这些记录复核，不要求原始件继续存在；清理前缺件、扫描失败、未处置命中或清理后仍存在均阻塞。保留脱敏工件及既有日志，清理仅限本项目和获授权 schema；涉及项目外文件或无法判明归属时先停。T01 边界落盘及 Task 门复核完成前保持在探针前。

T02～T09 是固定文件 owner 的执行容器；T02 按路由或页面把 I/B-ID 切成每批至多 5 行，T09 按同一真实项目链把 C-ID 切成每批至多 5 行。每批只占一个 slot，完成命令和证据校验后写入持久检查点并释放 slot；下一批从已核验检查点续接。每批目标 2～10 分钟，超时缩到更小批次，失败/阻塞写原因并停止依赖批次，禁止跳行或把整组交给单次上下文。每批记录 batch_id、ID 集合、身份、资源前缀、浏览器 profile、对应 I 前置、命令原文、退出码、运行版本/时间、脱敏输出索引和失败/未运行原因；校验器检查每项存在且命令输出属于该批，不接受手写“通过”。T02 冻结批次时逐批列出确切用例文件名及唯一 owner；当前 T06/T07/T08 各只可写下列固定 `06-run.mjs`/`07-run.mjs`/`08-run.mjs`，若需新增文件，先修订对应 task 的 `write_files` 清单并重过 Task 门，再写文件。W2/W3 仅跑定向用例；会在默认 5173/8000 和同一 MySQL 库写种子的 `scripts/e2e/run_e2e.sh` 只由 T11 独占环境串行执行。

`scripts/acceptance/check_evidence.py` 由 T01 创建，CLI 固定为 `--task TNN`，读取该任务证据和 T02 冻结清单。T01/T02 的健康、权限、OpenAPI 与逐身份浏览器实时探针均核命令、退出码、批次、实际输出/差异和失败/未运行原因；T03～T08 对每个分配 ID 核定向运行命令与退出码、有效及适用拒绝/异常分支、请求/响应、页面反馈、适用的权威库前后态、逐请求日志、读屏/键盘/计算样式证据和状态；无请求例外须明确标记且不得伪造库/日志。T09 逐 C-ID 核运行命令/退出码、同批 B 与完整 I 链、真实 project_id/task_id/产品 run_id 及阻塞传播。T11 逐项核后端、前端与共享全量 E2E 的命令原文、退出码、运行批次、真实输出索引和失败/未运行原因，并核 AC-1～14、五轮 TEST/UAT、I/B/C 集合。任何缺行、缺层、命令失败、输出不匹配、错误关联或失败/阻塞误计通过均非零退出。校验器在清理前逐件扫描原始 Network/HAR、截图（含图中文字）、响应和逐请求日志中的凭据、令牌、个人数据；清理后的 T01/T11 校验改核可复核的脱敏扫描记录、访问权限记录、清理清单/命令/退出码与清理后不存在性，原始件仅在清理前必须存在。无法扫描、疑似命中未处置、脱敏失败、原始件进入公开附件、清理记录缺失或应清理项仍存在均非零退出并阻塞；诊断仅报文件位置和类别，不打印值。T11 再核授权记录、保留期限与到期清理记录，缺项或逾期未清理同样阻塞。

## 分母与 owner 规则

T02 在 `evidence/02-denominator.md` 列出**每个实际 I-ID 与 B-ID 的唯一 owner**、对应方法+路径或页面+身份+状态+动作、实测源和差异。I-ID 按实际 OpenAPI handler 所在路由文件归 T03（身份/Agent/工具/工作流/编排）、T04（项目/任务/执行/会话/指标/告警/审计）、T05（其余）；跨文件以真实 handler 唯一归属。B-ID 按实际所属页面归 T06（P-01～P-13，P-04 的 B-008/B-207～B-231 均归此组）、T07（P-14～P-27）、T08（P-28～P-38）。B-214 必核 I-113；跨组 C 引用不转移 B 结果 owner。页面 P-ID 和 B-ID 的异常映射以附录 B 所列实际 P-ID 为准，T02 明记冲突行。T02 完成前各组不得把旧 275/254/44 计为通过；新增/缺失/重复/多请求先修矩阵并重过 Task 门。逐行 owner 集合必须无漏无重；C 行全归 T09。

## 任务清单

<task id="T01" parallel="false" status="pending">
  <name>隔离验收环境和五类合成身份</name>
  <read_files>.specs/web-delivery-acceptance/{CHANGE,REQUIREMENT,DESIGN}.md; scripts/e2e/README.md; backend/database.py; backend/main.py; scripts/acceptance/check_evidence.py; .logs/; .acceptance-raw/web-delivery-acceptance/T01-*/; .gitignore</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/01-env.md; scripts/acceptance/check_evidence.py; .logs/; .acceptance-raw/web-delivery-acceptance/T01-*/; .gitignore</write_files>
  <action>按上述已确认边界锁定提交、服务/依赖/浏览器版本和获授权的 `agentflow` schema；建立 `.logs/` 本次业务日志目录及独立的 `T01-<本次唯一批次>` 原始材料目录，核目录/文件权限及忽略规则，核实五类身份标签与实际权限映射，其中访客保持未登录，后四类使用本次前缀合成账号。先只读核对实例、账号/项目授权、日志可见范围与原始证据位置，再真实运行健康/权限探针，逐项记命令、退出码、批次、输出索引与失败/未运行原因。建立上述最小校验器；清理前逐件扫描原始 Network/HAR、截图（含图中文字）、响应及逐请求日志中的凭据/个人数据，保存可复核的脱敏扫描记录；缺件、无法扫描、疑似命中未处置、脱敏失败或原始件公开均非零并阻塞，诊断仅报位置与类别、不打印值。T01 结束时按清单仅清理其可归属的原始证据和临时业务日志，记录清理命令/退出码及清理后不存在性；合成账号/测试数据如供后续波次使用，登记归属并留至最后使用任务清理，由 T11 核对。保留脱敏工件和既有日志；不可用项写阻塞，不接触生产数据或其他 schema。</action>
  <verify>git check-ignore -q .acceptance-raw/web-delivery-acceptance/T01-probe/file.har &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T01 &amp;&amp; git diff --check</verify>
  <done>AC-10～14 的环境、`agentflow` schema 授权、五类身份/实际权限、`.logs/` 与 `T01-` 原始材料边界、期限及实时探针均有实际命令、批次、退出码、脱敏结果；清理前原始件扫描记录、权限/忽略规则检查、清理清单/命令/退出码与清理后不存在性可核，后续仍需合成数据的归属清单已记录；任何缺项或原始件越权可见均阻塞 W1。</done>
  <depends_on></depends_on><auto>false</auto>
</task>

<task id="T02" parallel="false" status="pending">
  <name>重取实时 I/B/C 分母并冻结唯一归属</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; backend/main.py; frontend/src/App.tsx; frontend/src/pages/*; scripts/e2e/README.md; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/02-denominator.md; .specs/web-delivery-acceptance/REQUIREMENT.md</write_files>
  <action>运行中服务 OpenAPI 逐方法+路径、真实浏览器逐身份/状态可达控件重取分母；按路由/页面至多 5 ID 一批写持久检查点，记录探针命令、退出码、批次、实测输出、身份与差异，每批核验后释放 slot，超时缩批、失败阻塞续接。全部批次完成后才统一核对附录 A/B/C、34 流程 I/241 独立 I 与 44 C 引用，冻结唯一 owner、资源分区、逐批确切用例文件名及对应 I 前置；新增文件须先更新对应 task 的 write_files 并重过 Task 门后写入；有分母差异同样重过 Task 门。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T02 &amp;&amp; git diff --check</verify>
  <done>AC-1/4/8：全部持久批次的实时探针命令、退出码、输出与差异可核；最后统一冻结 I/B/C 唯一 owner、无漏无重；未对齐项阻塞后续分子。</done>
  <depends_on>T01</depends_on><auto>false</auto>
</task>

<task id="T03" parallel="true" status="pending">
  <name>身份、Agent、工具、工作流、编排路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/03-api.md; backend/tests/test_acceptance_03.py</write_files>
  <action>只执行 T02 分配给 T03 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；共享 fixture 不写。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T03 &amp;&amp; cd backend &amp;&amp; python3 -m pytest tests/test_acceptance_03.py</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；失败不抵扣。</done>
  <depends_on>T02</depends_on><auto>false</auto>
</task>

<task id="T04" parallel="true" status="pending">
  <name>项目、任务、执行、会话、指标、告警、审计路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/04-api.md; backend/tests/test_acceptance_04.py</write_files>
  <action>只执行 T02 分配给 T04 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；共享 fixture 不写。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T04 &amp;&amp; cd backend &amp;&amp; python3 -m pytest tests/test_acceptance_04.py</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；失败不抵扣。</done>
  <depends_on>T02</depends_on><auto>false</auto>
</task>

<task id="T05" parallel="true" status="pending">
  <name>其余非微调路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/05-api.md; backend/tests/test_acceptance_05.py</write_files>
  <action>只执行 T02 分配给 T05 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；微调批次接口排除。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T05 &amp;&amp; cd backend &amp;&amp; python3 -m pytest tests/test_acceptance_05.py</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；T03～T05 集合覆盖实时 I 分母。</done>
  <depends_on>T02</depends_on><auto>false</auto>
</task>

<task id="T06" parallel="true" status="pending">
  <name>P-01～P-13 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api,06-web}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/stores/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/06-web.md; scripts/e2e/cases/06-run.mjs</write_files>
  <action>按 T02 的不超过 5 ID 批次逐 B 行真实浏览器鼠标、键盘、关键读屏、反馈、Network 全链、适用库/日志及无权、空态、错误反馈、数据不变；B-008/B-207～231 的每个挂载请求单查，B-214 包含 I-113。无请求的本地操作明记。逐行实测 panel/chip 计算样式、对比度阈值与图表同源逐点替代数据；记录本组全部 .panel/.chip B-ID 回归集合。按 T01 契约扫描本组原始 Network/HAR、截图、响应、逐请求日志，疑似命中仅报位置/类别，扫描或脱敏失败即阻塞。</action>
  <verify>node scripts/e2e/cases/06-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T06</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态、受控原始证据的扫描结果、脱敏证据索引、失败/阻塞原因；扫描失败或未处置敏感命中不得通过，不以组级成功代替。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>false</auto>
</task>

<task id="T07" parallel="true" status="pending">
  <name>P-14～P-27 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api,07-web}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/components/*; frontend/src/stores/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/07-web.md; scripts/e2e/cases/07-run.mjs</write_files>
  <action>按 T02 的不超过 5 ID 批次逐 B 行真实浏览器操作与四层证据，核无权、空态、错误反馈和数据不变；ProjectDetail 和 EntityMonitor 每张图核同源标题、单位、范围、逐点可读替代内容、键盘/读屏、空态/失败/更新；panel/chip 计算样式、对比度阈值及全部使用 B-ID 回归集合逐行记录。按 T01 契约扫描本组原始 Network/HAR、截图、响应、逐请求日志，疑似命中仅报位置/类别，扫描或脱敏失败即阻塞。</action>
  <verify>node scripts/e2e/cases/07-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T07</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态、受控原始证据扫描结果与脱敏索引；扫描失败或未处置敏感命中不得通过，图表和共享样式缺口逐行判定。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>false</auto>
</task>

<task id="T08" parallel="true" status="pending">
  <name>P-28～P-38 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api,08-web}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/stores/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/08-web.md; scripts/e2e/cases/08-run.mjs</write_files>
  <action>按 T02 的不超过 5 ID 批次逐 B 行真实浏览器鼠标、键盘、关键读屏、反馈、Network 全链、适用库/日志及无权、空态、错误反馈、数据不变；panel/chip 计算样式、对比度阈值及全部使用 B-ID 回归集合逐行核对；无请求动作明记。按 T01 契约扫描本组原始 Network/HAR、截图、响应、逐请求日志，疑似命中仅报位置/类别，扫描或脱敏失败即阻塞。</action>
  <verify>node scripts/e2e/cases/08-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T08</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态、受控原始证据扫描结果与脱敏索引；扫描失败或未处置敏感命中不得通过，T06～T08 集合覆盖实时 B 分母。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>false</auto>
</task>

<task id="T09" parallel="false" status="pending">
  <name>复杂项目 44 个 C 行端到端验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{01-env,02-denominator,03-api,04-api,05-api,06-web,07-web,08-web,09-project}.md; backend/routes/*.py; frontend/src/pages/*; scripts/e2e/cases/09-run.mjs; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/09-project.md; scripts/e2e/cases/09-run.mjs</write_files>
  <action>独占合成资源按同一真实项目链将 44 C 行切为至多 5 行的串行批次；每批运行定向浏览器命令，核退出码、同次 B/全部 I/库/逐请求日志并写持久检查点，释放 slot 后续接。失败或缺资源 ID 阻塞依赖批次，禁止跳行；超时缩批。工具→工作流→Agent→编排→C3.9 真绑定→C1.2 project_id→C4.2 task_id→C5.1 产品 run_id→C5.3/C5.4/C6.2/C6.3/C6.4 关联结果。C5.4 独立运行记自身 run_id；WD-REQ-01/02/03 缺关联即阻塞，不以名称、时间、全局列表或 acceptance_batch_id 冒充。</action>
  <verify>node scripts/e2e/cases/09-run.mjs &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T09</verify>
  <done>AC-6～9：44 C 行逐行有真实四层证据和状态；链失败的下游标阻塞，全局 B 行仍独立验收。</done>
  <depends_on>T01,T02,T03,T04,T05,T06,T07,T08 中相关前置行</depends_on><auto>false</auto>
</task>

<task id="T10" parallel="false" status="pending">
  <name>补齐前端 lint 验证门禁</name>
  <read_files>frontend/package.json; frontend/package-lock.json; frontend/eslint.config.js; frontend/tsconfig.json; frontend/src/*; scripts/ci.sh; .specs/web-delivery-acceptance/DESIGN.md; .specs/web-delivery-acceptance/evidence/10-supply-chain.md</read_files>
  <write_files>frontend/package.json; frontend/package-lock.json; frontend/eslint.config.js; scripts/ci.sh; .specs/web-delivery-acceptance/evidence/10-supply-chain.md</write_files>
  <action>当前 frontend/package.json 无 lint 脚本及 ESLint 直接依赖；以现有 npm lock 为唯一锁文件，用 npm 更新最小稳定版 ESLint 依赖及 lock，增加 lint 脚本和必要配置；scripts/ci.sh 增加同一 lint 门禁。合入前逐个新增依赖核官方 npm registry 来源、非 prerelease 的确定版本、lock 解析版本和 integrity 一致性、已知漏洞；将执行命令、结果、退出码及脱敏输出索引写入本任务供应链证据。来源、版本、lock、漏洞或安装检查失败即阻塞。实际执行 scripts/ci.sh 并记录命令、输出索引与退出码。不改业务代码、不全仓格式化；真实前端验证输出由 T11 归档。</action>
  <verify>cd frontend &amp;&amp; npm view eslint version dist.tarball --json --registry=https://registry.npmjs.org/ &amp;&amp; npm ci --ignore-scripts --dry-run &amp;&amp; npm ls eslint --depth=0 &amp;&amp; npm audit --audit-level=high &amp;&amp; pnpm typecheck &amp;&amp; pnpm lint &amp;&amp; pnpm test &amp;&amp; cd .. &amp;&amp; bash scripts/ci.sh</verify>
  <done>新增依赖的可信来源、确定稳定版本、lock 解析版本/integrity 和漏洞检查均有命令、结果与退出码且通过；前端验证及 scripts/ci.sh 实跑有真实命令、输出与退出码，任一失败不报通过。</done>
  <depends_on>T02</depends_on><auto>false</auto>
</task>

<task id="T11" parallel="false" status="pending">
  <name>最终 I/B/C 对账与验收报告</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN,TEST,UAT}.md; .specs/web-delivery-acceptance/evidence/*.md; frontend/package.json; backend/tests/*; scripts/e2e/*; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/TEST.md; .specs/web-delivery-acceptance/UAT.md</write_files>
  <action>按实时分母对 I/B/C 的通过、失败、阻塞、未测、排除做逐行集合核对；核资源 ID、证据索引、依赖扫描、AC 与剩余风险。TEST 写五轮金字塔状态，UAT 写逐 AC 判定；独占隔离环境在 T11 串行执行并归档后端全量 `python3 -m unittest discover -s tests`、前端 `pnpm typecheck &amp;&amp; pnpm lint &amp;&amp; pnpm test`、共享全量 `bash scripts/e2e/run_e2e.sh`，每项记运行批次、实际输出索引、退出码及失败/未运行原因。对全部原始 Network/HAR、截图、响应、逐请求日志复核清理前脱敏扫描记录、受控路径和最小访问授权、保留期限、清理清单/命令/退出码及清理后不存在性；已清理原始件不再要求存在，未到期限的原始件仍须按受控路径和权限现场核验；疑似命中仅报位置/类别，扫描失败、越权可见、清理记录缺失或逾期未清理即阻塞。失败行须有已批准 T-FIX 及复验或保留失败。</action>
  <verify>bash scripts/ci.sh --with-e2e &amp;&amp; python3 scripts/acceptance/check_evidence.py --task T11 &amp;&amp; git diff --check</verify>
  <done>AC-1～14、五轮 TEST/UAT、44 C 行与全部 I/B/C 分母分子集合无漏无重；后端、前端、共享全量 E2E 各有真实命令/批次/输出/退出码且通过，证据脱敏、受控访问和到期清理可核；未运行、失败、缺层或错误关联均非零且不得记通过。</done>
  <depends_on>T03,T04,T05,T06,T07,T08,T09,T10; 全部已批准 T-FIX</depends_on><auto>false</auto>
</task>

## 失败行修复准入

仅在 T03～T09 有可复现失败和单一根因后新建 `T-FIX-xx`：独立 `read_files`、具体且唯一的源文件 `write_files` 加独占 `evidence/fix-xx-retest.md`、原 I/B/C 行同条件复验命令与共享页面回归、`git diff --name-only` 边界核对；逐项重过 Task 门及自动化投票。公共契约/schema/鉴权改动另评估，不预授权。`.panel/.chip` 修复要列全使用页面和 B-ID；图表修复归失败行所在页面/组件，跨组共享文件串行锁定。未发现失败则不创建修复任务。

## 门禁与自检

- [x] 连续 T01～T11，包含可并行 T03～T08；依赖图无反向边。
- [x] 每项列 `id/name/read_files/write_files/action/verify/done/depends_on/auto`；三位专家逐项投票均为 👤，T01～T11 的 `auto` 已定稿为 `false`。
- [x] `write_files` 限于 DESIGN §0.5.1 的验收文件或有证据后最小测试能力；未列禁动的微调/生产数据/历史 change。
- [x] verify 均为可执行命令；T01 规划的校验器核探针、逐行浏览器命令/退出码、四层证据、敏感扫描及最终全量命令输出；实现和功能验收仍待 4-dev，本文未声称已通过。
- [x] 共享全量 E2E 只在 T11 串行运行；T02～T09 按至多 5 ID 的持久批次、失败阻塞续接与释放 slot 滚动验收；T10 提前到 T02 后首个空闲 slot，限定配置文件及供应链证据文件。
- [x] 逐 task 自动化三票已收齐：研发负责人、资深测试工程师、安全审计师对 T01～T11 均投 👤。第三轮修订版 `0c3002c2` 的 Task 门四票已收齐：工程效能专家、架构师、研发负责人、资深测试工程师均 ✅，4/4 通过，可进入 4-dev。

### 第三轮 Task 门裁决（2026-11-04）

- 工程效能专家 ✅：`TASK.md:25-27,33,51,60,70,80,90,100,110,120,157` 核实独占文件、≤5 ID 批次、3 slot 与 T11 独占全量 E2E；`git show --format= --check 0c3002c2` 退出码 0。
- 架构师 ✅：`TASK.md:27-29,33,90-114,119-124,141-144` 核实 T01 单向共用校验依赖及无共享写入冲突；同一提交检查退出码 0。
- 研发负责人 ✅：新版 `TASK.md:90,100,110,131-133` 已把确切用例文件和 T10 CI 实跑补入；详见第三轮复投评论。
- 资深测试工程师 ✅：`TASK.md:29,41-43,91-113,131-133,141-143` 核实原始证据失败条件、定向/全量验证和真实输出；同一提交检查退出码 0。
- 安全审计师逐项自动化票均 👤：`TASK.md:29,41-43,91-113,127-133,141-143` 涉隔离身份、原始证据访问与供应链人工核对；本轮安全计划复核亦 ✅。
- 结果：Task 门 4/4 ✅，T01～T11 的 `<auto>false</auto>`（三位逐项投票全为 👤）。本裁决只证明任务计划可执行；校验器、浏览器用例和功能验收尚待 4-dev 实现与实跑。

### T01/T11 证据生命周期修订复核（2026-11-05）

- 🟫 工程效能专家 ✅：`TASK.md:27,31,41-46,143-146` 的先扫描后清理及 T11 记录复核可行；T01→T02、关联 I 行放行、全局三槽与 T11 串行全量验证未冲突。
- 🟦 架构师 ✅：`TASK.md:27,41-46,143-146` 限定受控原始目录、权限与单向依赖；实际身份权限由 T01 探针前核验。
- 🟩 研发负责人 ✅：`TASK.md:27,41-46` 已把 `T01-*` 原始目录和 `.gitignore` 纳入 `write_files`，限定前缀及清理后不存在性。
- 🔴 资深测试工程师 ✅：`TASK.md:27,31,43-45,143-145` 的清理前逐件扫描、脱敏记录及清理后核验条件消除了前次冲突；`verify` 可执行。
- 结果：4/4 ✅，可进入 4-dev。T01～T11 仍为 `<auto>false</auto>`；本票只确认任务计划，不代表探针、清理或功能验收已执行。修订提交 `118f0153` 经 `git show --format= --check` 检查退出码 0，仅含 `TASK.md`、`STATE.md`。
