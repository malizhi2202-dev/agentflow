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
W5  T10 验证门禁补齐；按失败证据另建 T-FIX-xx，逐项重过 Task 门
 ↓
W6  T11 最终对账
```

W2/W3/W5 滚动重叠时全局同时最多 3 个执行者。并行组各用独立合成身份、fixture 前缀、项目/记录集合和浏览器 profile；数据库写测试必须使用隔离库/事务或命名空间，否则冲突组串行。T09 独占复杂项目资源账本。`TEST.md`、`UAT.md` 只由 T11 写；`REQUIREMENT.md` 只由 T02 写。T-FIX 涉共享 `App.tsx`、stores、`ui.css`、`tokens.css`、Panel/Chip 时单一写锁。

## 分母与 owner 规则

T02 在 `evidence/02-denominator.md` 列出**每个实际 I-ID 与 B-ID 的唯一 owner**、对应方法+路径或页面+身份+状态+动作、实测源和差异。I-ID 按实际 OpenAPI handler 所在路由文件归 T03（身份/Agent/工具/工作流/编排）、T04（项目/任务/执行/会话/指标/告警/审计）、T05（其余）；跨文件以真实 handler 唯一归属。B-ID 按实际所属页面归 T06（P-01～P-13，P-04 的 B-008/B-207～B-231 均归此组）、T07（P-14～P-27）、T08（P-28～P-38）。B-214 必核 I-113；跨组 C 引用不转移 B 结果 owner。页面 P-ID 和 B-ID 的异常映射以附录 B 所列实际 P-ID 为准，T02 明记冲突行。T02 完成前各组不得把旧 275/254/44 计为通过；新增/缺失/重复/多请求先修矩阵并重过 Task 门。逐行 owner 集合必须无漏无重；C 行全归 T09。

## 任务清单

<task id="T01" parallel="false" status="pending">
  <name>隔离验收环境和五类合成身份</name>
  <read_files>.specs/web-delivery-acceptance/{CHANGE,REQUIREMENT,DESIGN}.md; scripts/e2e/README.md; backend/database.py; backend/main.py</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/01-env.md</write_files>
  <action>锁定提交、服务/依赖/浏览器版本、隔离 MySQL、负责人/参与者/操作者/管理员/无权身份、只读库与日志探查权限及原始证据保留期限；健康/权限探针真实运行，输出脱敏。不可用项写阻塞，不接触生产数据。</action>
  <verify>git rev-parse HEAD &amp;&amp; test -s .specs/web-delivery-acceptance/evidence/01-env.md &amp;&amp; git diff --check</verify>
  <done>AC-10～14 的环境、身份、权限、期限均有命令/退出码/脱敏结果；缺项明确阻塞 W1。</done>
  <depends_on></depends_on><auto>待投票</auto>
</task>

<task id="T02" parallel="false" status="pending">
  <name>重取实时 I/B/C 分母并冻结唯一归属</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; backend/main.py; frontend/src/App.tsx; frontend/src/pages/*; scripts/e2e/README.md</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/02-denominator.md; .specs/web-delivery-acceptance/REQUIREMENT.md</write_files>
  <action>运行中服务 OpenAPI 逐方法+路径、真实浏览器逐身份/状态可达控件重取分母；核对附录 A/B/C、34 流程 I/241 独立 I 与 44 C 引用。差异逐行登记并最小修订矩阵，冻结每个实际 I/B-ID 到 T03～T08 的唯一 owner；有差异则重过 Task 门。</action>
  <verify>test -s .specs/web-delivery-acceptance/evidence/02-denominator.md &amp;&amp; git diff --check</verify>
  <done>AC-2/4/5：实际分母、差异及 I/B/C 无漏无重的 owner 清单有运行证据；未对齐项阻塞后续分子。</done>
  <depends_on>T01</depends_on><auto>待投票</auto>
</task>

<task id="T03" parallel="true" status="pending">
  <name>身份、Agent、工具、工作流、编排路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/03-api.md; backend/tests/test_acceptance_03.py</write_files>
  <action>只执行 T02 分配给 T03 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；共享 fixture 不写。</action>
  <verify>cd backend &amp;&amp; python3 -m pytest tests</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；失败不抵扣。</done>
  <depends_on>T02</depends_on><auto>待投票</auto>
</task>

<task id="T04" parallel="true" status="pending">
  <name>项目、任务、执行、会话、指标、告警、审计路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/04-api.md; backend/tests/test_acceptance_04.py</write_files>
  <action>只执行 T02 分配给 T04 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；共享 fixture 不写。</action>
  <verify>cd backend &amp;&amp; python3 -m pytest tests</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；失败不抵扣。</done>
  <depends_on>T02</depends_on><auto>待投票</auto>
</task>

<task id="T05" parallel="true" status="pending">
  <name>其余非微调路由 I 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN}.md; .specs/web-delivery-acceptance/evidence/02-denominator.md; backend/routes/*.py; backend/tests/*</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/05-api.md; backend/tests/test_acceptance_05.py</write_files>
  <action>只执行 T02 分配给 T05 的 I-ID；逐行有效及适用拒绝/异常请求，记录响应、权威库前后态、每请求日志、身份与脱敏索引；微调批次接口排除。</action>
  <verify>cd backend &amp;&amp; python3 -m pytest tests</verify>
  <done>AC-2/3/11～13：本组每个 I-ID 各有通过/失败/阻塞和四层证据；T03～T05 集合覆盖实时 I 分母。</done>
  <depends_on>T02</depends_on><auto>待投票</auto>
</task>

<task id="T06" parallel="true" status="pending">
  <name>P-01～P-13 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/stores/*; scripts/e2e/*</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/06-web.md; scripts/e2e/cases/06-*</write_files>
  <action>按 T02 owner 清单逐 B 行真实浏览器鼠标、键盘、关键读屏、反馈、Network 全链、适用库/日志；B-008/B-207～231 的每个挂载请求单查，B-214 包含 I-113。无请求的本地操作明记。逐行实测 panel/chip 样式、对比度与图表替代数据。</action>
  <verify>cd frontend &amp;&amp; pnpm typecheck &amp;&amp; pnpm test &amp;&amp; pnpm build &amp;&amp; pnpm e2e</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态、脱敏证据索引、失败/阻塞原因；不以组级成功代替。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>待投票</auto>
</task>

<task id="T07" parallel="true" status="pending">
  <name>P-14～P-27 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/components/*; frontend/src/stores/*; scripts/e2e/*</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/07-web.md; scripts/e2e/cases/07-*</write_files>
  <action>按 T02 owner 清单逐 B 行真实浏览器操作与四层证据；ProjectDetail 和 EntityMonitor 每张图核同源标题、单位、范围、逐点可读替代内容、键盘/读屏、空态/失败/更新；panel/chip 逐 B 实测。</action>
  <verify>cd frontend &amp;&amp; pnpm typecheck &amp;&amp; pnpm test &amp;&amp; pnpm build &amp;&amp; pnpm e2e</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态与证据；图表和共享样式缺口逐行判定。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>待投票</auto>
</task>

<task id="T08" parallel="true" status="pending">
  <name>P-28～P-38 页面 B 行验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{02-denominator,03-api,04-api,05-api}.md; frontend/src/App.tsx; frontend/src/pages/*; frontend/src/stores/*; scripts/e2e/*</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/08-web.md; scripts/e2e/cases/08-*</write_files>
  <action>按 T02 owner 清单逐 B 行真实浏览器鼠标、键盘、关键读屏、反馈、Network 全链、适用库/日志；panel/chip 计算样式和对比度逐行核对；无请求动作明记。</action>
  <verify>cd frontend &amp;&amp; pnpm typecheck &amp;&amp; pnpm test &amp;&amp; pnpm build &amp;&amp; pnpm e2e</verify>
  <done>AC-4/5：本组每个 B-ID 有独立状态和证据；T06～T08 集合覆盖实时 B 分母。</done>
  <depends_on>T02; 对应 I 行已取证</depends_on><auto>待投票</auto>
</task>

<task id="T09" parallel="false" status="pending">
  <name>复杂项目 44 个 C 行端到端验收</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/{01-env,02-denominator,03-api,04-api,05-api,06-web,07-web,08-web}.md; backend/routes/*.py; frontend/src/pages/*</read_files>
  <write_files>.specs/web-delivery-acceptance/evidence/09-project.md</write_files>
  <action>独占合成资源按 44 C 行顺序运行；逐步留同次 B、全部 I、库状态和逐请求日志。工具→工作流→Agent→编排→C3.9 真绑定→C1.2 project_id→C4.2 task_id→C5.1 产品 run_id→C5.3/C5.4/C6.2/C6.3/C6.4 关联结果。C5.4 独立运行记自身 run_id；WD-REQ-01/02/03 缺关联即阻塞，不以名称、时间、全局列表或 acceptance_batch_id 冒充。</action>
  <verify>test -s .specs/web-delivery-acceptance/evidence/09-project.md &amp;&amp; git diff --check</verify>
  <done>AC-6～9：44 C 行逐行有真实四层证据和状态；链失败的下游标阻塞，全局 B 行仍独立验收。</done>
  <depends_on>T01,T02,T03,T04,T05,T06,T07,T08 中相关前置行</depends_on><auto>待投票</auto>
</task>

<task id="T10" parallel="false" status="pending">
  <name>补齐前端 lint 验证门禁</name>
  <read_files>frontend/package.json; frontend/tsconfig.json; frontend/src/*; scripts/ci.sh; .specs/web-delivery-acceptance/DESIGN.md</read_files>
  <write_files>frontend/package.json; frontend/eslint.config.js; .specs/web-delivery-acceptance/evidence/10-lint.md</write_files>
  <action>当前 frontend/package.json 无 lint 脚本；以现有依赖和配置为据补最小 lint 命令及所需配置，不扩为全仓格式化。若需新依赖或无法在隔离环境安装，记录阻塞并交 leader 裁定，不能用 typecheck/test 冒充 lint。</action>
  <verify>cd frontend &amp;&amp; pnpm typecheck &amp;&amp; pnpm lint &amp;&amp; pnpm test</verify>
  <done>前端规定验证命令有真实退出码及输出；未配置/失败不报通过。</done>
  <depends_on>T02</depends_on><auto>待投票</auto>
</task>

<task id="T11" parallel="false" status="pending">
  <name>最终 I/B/C 对账与验收报告</name>
  <read_files>.specs/web-delivery-acceptance/{REQUIREMENT,DESIGN,UI-DESIGN}.md; .specs/web-delivery-acceptance/evidence/*.md; frontend/package.json; backend/tests/*; scripts/e2e/*</read_files>
  <write_files>.specs/web-delivery-acceptance/TEST.md; .specs/web-delivery-acceptance/UAT.md</write_files>
  <action>按实时分母对 I/B/C 的通过、失败、阻塞、未测、排除做逐行集合核对；核资源 ID、证据索引、依赖扫描、AC 与剩余风险。归档实际运行的后端、前端、E2E 命令与输出；未运行写原因。失败行须有已批准 T-FIX 及复验或保留失败。</action>
  <verify>test -s .specs/web-delivery-acceptance/TEST.md &amp;&amp; test -s .specs/web-delivery-acceptance/UAT.md &amp;&amp; git diff --check</verify>
  <done>AC-1～14 每条有证据/失败/阻塞；实际分母与分子集合无漏无重，不把旧基线当通过数。</done>
  <depends_on>T03,T04,T05,T06,T07,T08,T09,T10; 全部已批准 T-FIX</depends_on><auto>待投票</auto>
</task>

## 失败行修复准入

仅在 T03～T09 有可复现失败和单一根因后新建 `T-FIX-xx`：独立 `read_files`、具体且唯一的源文件 `write_files` 加独占 `evidence/fix-xx-retest.md`、原 I/B/C 行同条件复验命令与共享页面回归、`git diff --name-only` 边界核对；逐项重过 Task 门及自动化投票。公共契约/schema/鉴权改动另评估，不预授权。`.panel/.chip` 修复要列全使用页面和 B-ID；图表修复归失败行所在页面/组件，跨组共享文件串行锁定。未发现失败则不创建修复任务。

## 门禁与自检

- [x] 连续 T01～T11，包含可并行 T03～T08；依赖图无反向边。
- [x] 每项列 `id/name/read_files/write_files/action/verify/done/depends_on/auto`；`auto` 待三位专家逐项投票后定稿。
- [x] `write_files` 限于 DESIGN §0.5.1 的验收文件或有证据后最小测试能力；未列禁动的微调/生产数据/历史 change。
- [x] verify 均为可执行命令；浏览器和隔离环境的人工观察必须在证据中记真实命令与结果，环境缺失标阻塞。
- [ ] 逐 task 自动化三票及 Task 门四票待召集；未通过前不得进入 4-dev。
