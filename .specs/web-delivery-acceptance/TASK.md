# TASK：Web 端交付验收

- **Change ID**：`web-delivery-acceptance`
- **依据**：`CHANGE.md`、`REQUIREMENT.md` 附录 A/B/C/D、`DESIGN.md` §0/§2/§10、`UI-DESIGN.md` §4/§5；T09 已与 `4b9f95d2` 需求门批准版、当前 DESIGN 范围同步版核对。历史 Task 门仅证明旧任务计划可执行；范围同步后的门禁须另行裁决。
- **范围**：只拆验收、缺陷准入和对账；本阶段不执行功能测试或修复。275 I、254 B、44 C 是 2026-11-04 静态基线，不是运行时分母或通过数。

## 波次与依赖

```text
W0  T00[P] 静态测试用例首批（不依赖现场）；T01[P] 隔离环境与身份
 ↓
W1  T02 实时分母与唯一 owner 冻结（T01 实证通过后可启动；完成前须回收 T00 五行检查点）
 ↓
W2  T03[P] T04[P] T05[P]   接口逐行取证，至多 3 个并行
 ↓ 关联 I 行取证后可滚动释放页面组
W3  T06[P] T07[P] T08[P]   页面逐行取证，至多 3 个并行
 ↓
W4  T09 复杂项目 44 行
 ↓
W2 起空闲 slot  T10 验证门禁补齐；按失败证据另建 T-FIX-xx，逐项重过 Task 门
 ↓
W5  T11 最终对账
```

W2/W3/T10 滚动重叠时全局同时最多 3 个执行者。并行组各用独立合成身份、fixture 前缀、项目/记录集合和浏览器 profile；数据库写测试必须使用隔离库/事务或命名空间，否则冲突组串行。T09 独占复杂项目资源账本。`TEST.md`、`UAT.md` 只由 T11 写；`REQUIREMENT.md` 只由 T02 写。T-FIX 涉共享 `App.tsx`、stores、`ui.css`、`tokens.css`、Panel/Chip 时单一写锁。

T00 只编制附录 B 的首批静态用例，不运行服务、不取实时分母、不宣称任何 I/B/C 行通过。T00 的检查点是 `evidence/00-static-cases.md` 中 B-001～B-005 各有独立用例、AC/预期/拒绝与失败分支、候选 I-ID、待现场核验项及状态 `UNTESTED`；T02 启动只依赖 T01 实证，但 T02 完成前须回收 T00 检查点，按真实浏览器与 OpenAPI 对这五行逐一重映射并另记差异。T00 完成不释放 W1。现场接口、数据库前后态、业务日志、五类身份实际权限及复杂项目执行在 T01/T02/T03～T09 中继续 BLOCKED，不能用静态用例抵扣。

W0 的 T00 可立即编制；T01 须核实隔离库、五类合成身份、只读库/日志权限、证据保留和真实探针并通过 verify。T01 实证通过后释放 W1/T02；T02 冻结实时 OpenAPI、浏览器分母、唯一 owner、确切用例文件和资源分区，且回收 T00 五行检查点后释放 W2。W2 的 I 批次每批核验检查点后释放 slot；W3 的 B 批次仅在关联 I 行已取证且身份/fixture/profile 不冲突时滚动占位。T10 从 W2 起用首个空闲 slot，结果须在 T11 前收齐；T09 的 C 批次独占复杂项目账本，只有实际失败或必需前置缺失才停依赖行。T11 待 T03～T10 及全部已批准 T-FIX 结果收齐后独占环境执行。批次失败只停依赖批次，无依赖批次继续。

波次派发以独立子 issue 承载：W0=T00/T01，W1=T02，W2=T03～T05，W3=T06～T08，W4=T09，W5=T11；T10 自 W2 起占空闲位。每批至多 3 个子 issue，全局至多 3 个执行者。T00/T01 从同一已核任务基线在独立分支/工作树实施，按提交 SHA、实际写集和 verify 回收；若共用分支则串行提交。T00 五行检查点须在 T02 完成前进入 T02 的可读基线。同一共享脚本、数据库种子或 T-FIX 触及共享 UI 文件时单写锁；无法隔离的数据库、事务、命名空间冲突组串行。T11 的全量 `run_e2e.sh` 不与定向批次同时运行。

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

<task id="T00" parallel="true" status="pending">
  <name>编制首批五条页面静态测试用例</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; frontend/src/App.tsx; frontend/src/pages/*; .specs/web-delivery-acceptance/evidence/00-static-cases.md</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/00-static-cases.md</write_files>
  <action>仅从 REQUIREMENT 附录 B 的 B-001～B-005 和对应 AC 编制五条独立用例；以固定九列表格 `| B-ID | AC | 身份与前置 | 单步操作 | 预期可见结果 | 候选 I-ID | 拒绝/异常/数据不变判据 | 现场待核项 | 状态 |` 逐行写满，状态逐行精确写 `UNTESTED`。引用现有页面代码只核可编制性，候选请求不得当作实测调用；记录本批检查点、源工件版本与 T02 重映射回收点。不读凭据、不连接服务或数据库、不写产品代码。</action>
  <verify>python3 -c 'from pathlib import Path; import re; s=Path(".specs/web-delivery-acceptance/evidence/00-static-cases.md").read_text(); header="| B-ID | AC | 身份与前置 | 单步操作 | 预期可见结果 | 候选 I-ID | 拒绝/异常/数据不变判据 | 现场待核项 | 状态 |"; rows=[[c.strip() for c in line.strip().strip("|").split("|")] for line in s.splitlines() if re.match(r"^\|\s*B-00[1-5]\s*\|", line)]; assert header in s; assert len(rows)==5 and {r[0] for r in rows}=={f"B-{i:03d}" for i in range(1,6)}; assert all(len(r)==9 and all(r[:8]) and r[8]=="UNTESTED" for r in rows)' &amp;&amp; git diff --check</verify>
  <done>AC-4/5/11/12 的 B-001～B-005 静态用例齐备、命令通过；仅完成用例编制，五行均 UNTESTED，T02 按运行时分母重映射后才可交给页面执行者。</done>
  <depends_on></depends_on><auto>true</auto>
</task>

<task id="T01" parallel="true" status="pending">
  <name>隔离验收环境和五类合成身份</name>
  <read_files>.specs/web-delivery-acceptance/{CHANGE,REQUIREMENT,DESIGN}.md; scripts/e2e/README.md; backend/database.py; backend/main.py; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/01-env.md; scripts/acceptance/check_evidence.py</write_files>
  <action>锁定提交、服务/依赖/浏览器版本、隔离 MySQL、五类合成身份、只读库与日志探查权限及原始证据保留期限；真实运行健康/权限探针，逐项记命令、退出码、批次、输出索引与失败/未运行原因。建立上述最小校验器，逐件扫描原始 Network/HAR、截图（含图中文字）、响应及逐请求日志中的凭据/个人数据，核原始件受控路径和最小权限、公开工件仅存脱敏索引；缺件、无法扫描、疑似命中未处置、脱敏失败或原始件公开均非零并阻塞，诊断仅报位置与类别、不打印值。不可用项写阻塞，不接触生产数据。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T01 &amp;&amp; git diff --check</verify>
  <done>AC-10～14 的环境、身份、权限、期限及实时探针均有实际命令、批次、退出码、脱敏结果；原始 Network/HAR、截图、响应、逐请求日志的凭据/个人数据扫描成功且无未处置命中，缺项、扫描/脱敏失败或原始件越权可见均阻塞 W1。</done>
  <depends_on></depends_on><auto>true</auto>
</task>

<task id="T02" parallel="false" status="pending">
  <name>重取实时 I/B/C 分母并冻结唯一归属</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/00-static-cases.md; backend/main.py; frontend/src/App.tsx; frontend/src/pages/*; scripts/e2e/README.md; scripts/acceptance/check_evidence.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/02-denominator.md; .specs/web-delivery-acceptance/REQUIREMENT.md</write_files>
  <action>运行中服务 OpenAPI 逐方法+路径、真实浏览器逐身份/状态可达控件重取分母；按路由/页面至多 5 ID 一批写持久检查点，记录探针命令、退出码、批次、实测输出、身份与差异，每批核验后释放 slot，超时缩批、失败阻塞续接。T00 不是启动前置；完成前必须读取其五行 UNTESTED 检查点，按实测结果逐行重映射 B-001～B-005，记录差异，缺失则不得完成 T02。全部批次完成后才统一核对附录 A/B/C、34 流程 I/241 独立 I 与 44 C 引用，冻结唯一 owner、资源分区、逐批确切用例文件名及对应 I 前置；新增文件须先更新对应 task 的 write_files 并重过 Task 门后写入；有分母差异同样重过 Task 门。</action>
  <verify>python3 scripts/acceptance/check_evidence.py --task T02 &amp;&amp; git diff --check</verify>
  <done>AC-1/4/8：全部持久批次的实时探针命令、退出码、输出与差异可核；T00 五行检查点逐行回收并重映射；最后统一冻结 I/B/C 唯一 owner、无漏无重；缺 T00 检查点或未对齐项阻塞后续分子。</done>
  <depends_on>T01</depends_on><auto>true</auto>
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

- [ ] 本轮 T00/T01 并行、W1 锁定的修订已获依赖分析与波次调度回帖；`50c64896` 首轮四票 2/2，T00 verify 已按反对意见修订，待四位专家复核；旧票不折算新票。
- [x] T00 七字段齐备，`write_files` 只含独立用例工件，验证命令可执行；T00 与 T01 无共享写入，T02 仍单向依赖 T01 的现场实证。
- [x] 连续 T00～T11，每项含 id/name/read_files/write_files/action/verify/done/depends_on/auto；T00/T01 与 T03～T08 可并行，依赖图无环。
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

### T00 静态用例 verify 复核（2026-11-05）

- `50c64896` 的本轮 Task 门首轮为工程效能、架构 ✅；研发负责人、资深测试工程师 ❌，合计 2/2。后两者独立指出 `TASK.md:59-61` 的全文 `UNTESTED` 计数无法保证五行逐行完整，构成同一问题的二次确认；不把首轮票折算为修订版通过票。
- 修订 T00 为固定九列表格；verify 解析 B-001～B-005 五个唯一数据行，逐行要求九列、前八列非空及末列精确为 `UNTESTED`。对有效、单行错误状态、单行空字段、重复 ID 四种内存样例执行同一断言，结果 4/4 符合预期。T00 的现场测试仍未执行，五行仍只能记 `UNTESTED`；T01 既有 verify exit 2，W1 仍锁定。
