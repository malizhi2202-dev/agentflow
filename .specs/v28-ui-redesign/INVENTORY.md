# 全站页面族与产品口径盘点

- 核对日期：2026-10-28（Asia/Shanghai，会话日期）。代码基线：`296a803b`；包含已提交的 v27 改动。
- 范围：Task 1，只盘点，不改产品口径、原型、React、parity 脚本或 `STATE.md`。本表供 Task 2–4 的规则、代表页与排期使用，不等于视觉验收。
- 判定顺序：[RULINGS](../platform-evolution/RULINGS.md) 现行结案/裁定 → [PRODUCT-DESIGN](../product-design/PRODUCT-DESIGN.html) §5/§6 → 原型形态；能力现状核源码，`STATE.md` 作线索。主档旧「冻结」「未实现」和旧计数不能覆盖后续裁定。
- 路径缩写：`P/` = `.specs/product-design/prototype/`；`pages/` = `frontend/src/pages/`；`components/`、`stores/` 同属 `frontend/src/`。矩阵 `prototype_variants` 的完整文件名见后文逐族清单。

## 1. 计数口径与可复跑证据

| 对象 | 本次结果 | 口径 |
|---|---:|---|
| 原型 HTML | **127** | `rg --files --hidden .specs/product-design/prototype -g '*.html'`；不计 JS/CSS |
| 原型族 | **35** | 文件 stem 在 `__` 前的名字；31 业务族 + 4 元页族 |
| 原型根页 / 详情等变体 | **34 / 93** | 不含 / 含 `__`；`squads` 只有详情变体，无 `squads.html`，不能按文件名拼造入口 |
| 原型业务 / 元页文件 | **122 / 5** | 元页族 index、discipline、relations 各 1，login 2；登录是用户流程，但沿用脚本的 meta 分类 |
| 原型索引菜单 | **34** | `index.html` 的 `data-frame`；它不是 React 侧栏数，也不是所有原型文件数 |
| React 页面文件 | **39** | `rg --files frontend/src/pages -g '*.tsx'`；不含组件、store、测试 |
| App 引用且有渲染路径的页面文件 | **37** | 28 个 nav 分支（编排分支有 3 个 owner，故 30 文件）+ 6 个覆盖态 owner + LoginPage |
| 未被当前入口引用的页面文件 | **2** | `AssemblyView.tsx`、`SecurityPage.tsx`；文件存在不代表用户可达 |
| React 侧栏分组 / 入口 | **6 / 27** | 仅提取 `NAV_GROUPS`；权限过滤后个人可见数可能更少 |
| App `case` 分支 | **28** | 27 侧栏入口 + 个人区 `profile`；不计 `default`、登录/强制改密、详情覆盖态 |
| 初始 URL 判定 | **7 个前缀 + 1 个兜底** | `getInitialNav` 不是完整路由器；侧栏 `navigate` 仅 setState，不更新 URL |
| 规范化 pathname 形态 | **12** | 编排 5 种 + 另 6 个已识别列表前缀 + `/` 兜底项目；只是计数规范，不声称任意详情 URL 可用 |

重新计数命令（仓库根执行；Python 只解析 `rg --files` 结果及 App 源码，不执行 UI）：

```bash
rg --files --hidden .specs/product-design/prototype -g '*.html'
rg --files frontend/src/pages -g '*.tsx'
python3 - <<'PY'
from pathlib import Path
from collections import Counter
import re, subprocess
p = subprocess.check_output(['rg', '--files', '--hidden', '.specs/product-design/prototype', '-g', '*.html'], text=True).splitlines()
f = subprocess.check_output(['rg', '--files', 'frontend/src/pages', '-g', '*.tsx'], text=True).splitlines()
a = Path('frontend/src/App.tsx').read_text()
n = a.split('const NAV_GROUPS:')[1].split('const PAGE_LABELS:')[0]
families = Counter(Path(x).stem.split('__')[0] for x in p)
nav = re.findall(r"\{\s*id:\s*'([^']+)'", n)
cases = re.findall(r"case '([^']+)':", a)
imports = re.findall(r"from './pages/([^']+)'", a)
print('html/families/roots/variants', len(p), len(families), sum('__' not in Path(x).stem for x in p), sum('__' in Path(x).stem for x in p))
print('pages/imported/orphans', len(f), len(imports), sorted({Path(x).stem for x in f} - set(imports)))
print('groups/nav/cases', len(re.findall(r"key: '[^']+', title:", n)), len(nav), len(cases))
print('nav', nav)
print('extra cases', sorted(set(cases) - set(nav)))
print('all-App id regex (parity)', len(re.findall(r"\{\s*id:\s*'([a-z0-9-]+)'", a)))
print('families', dict(sorted(families.items())))
PY
python3 scripts/proto_parity_check.py --strict
```

实测 parity：**exit 0**；127 页 / 35 族、原型导航 34；脚本报「独立页面页族 27、部分 0、缺失 0、App 导航 39」，并报 `agent-detail / runtime / squads / workbench` 四族未接路由。**这些是脚本输出，不能解释成全站已对齐。**

原因在 `scripts/proto_parity_check.py`：`app_views()` 对整个 App 匹配 `{ id: ... }`，误收 `builtinTemplates` 的 **12** 个角色模板，所以 **27 + 12 = 39**；`FAMILY_VIEW` 是手填映射，`--strict` 只因 `kind is None` 退出 1，不因 `declared_but_not_routed`、语义偏差或变体缺失失败。模板 ID 为 architect、senior-pm、user-evaluator、security-auditor、domain-expert、ui-designer、ux-officer、frontend-architect、a11y-expert、eng-efficiency、dev-lead、test-engineer。

原型另作静态文件引用图检查：从 `index.html` 递归扫描本目录 HTML 文件名字面引用，**127/127 被引用可达**。这覆盖 data-frame / data-go / href 等静态引用，不是浏览器点击验收，也不证明动态脚本、hash 参数和每个按钮可用。扫描代码：

```python
from pathlib import Path
import re
files = {p.name: p for p in Path('.specs/product-design/prototype').glob('*.html')}
graph = {n: set(re.findall(r'(?<![\w/-])([a-z0-9_-]+\.html)', p.read_text())) & files.keys() for n, p in files.items()}
seen, todo = set(), ['index.html']
while todo:
    name = todo.pop()
    if name in seen:
        continue
    seen.add(name)
    todo.extend(graph[name] - seen)
print(len(seen), len(files), sorted(files.keys() - seen))  # 127 127 []
```

## 2. 当前可达入口账

`S:id` 表示登录后侧栏状态入口，**不是** `/id` 深链。`O:` 表示 App 详情/创建覆盖态。表中可达是源码可达，受权限、数据和服务端鉴权约束。

| 组 | 真实 NAV_GROUPS id（27 项） | App 的内容权限 |
|---|---|---|
| 构建（7） | tools、workflows、roles-page、agents、stage-model、decision-models、finetune | workflows/stage-model 要 project:write；其余 project:read |
| 运行（8） | orchestration、control-plane、runtimes、replay、automations、isolation、integration、env-advisor | orchestration 要 project:write；control-plane 无 App 内容权限门；其余 project:read |
| 协作（5） | projects、tasks、inbox、teams、chat | inbox 无 App 内容权限门；其余 project:read |
| 知识（2） | knowledge、memory | project:read |
| 观测（2） | monitor、alerts | monitor 要 project:read；alerts 无 App 内容权限门 |
| 治理（3） | approvals、users、audit | project:read / user:manage / audit:view；后两项还在侧栏过滤 |

第 **28** 个 `case` 为 `profile`（用户区点击 → UserCenter，无额外 App 权限门）。`default` 同样显示 ProjectManager，不是第 29 个业务入口。上述「无 App 门」不代表后端无鉴权。

| 非侧栏入口/变体 | 实际解析或触发 | Owner |
|---|---|---|
| 登录 / 首登改密 | `!currentUser` / `mustChangePassword`，与 pathname 无关 | LoginPage / components/ForcePasswordChange |
| 项目详情 | ProjectManager.onSelect → `projectDetailId` | ProjectDetail |
| Agent 创建/详情 | AgentBuilder.onSelect，或 ProjectDetail.onNavigateAgent → `agentDetail` | AgentDetail（同草稿骨架） |
| 工具创建/详情 | ToolMarket.onSelect → `toolDetail` | ToolDetail |
| 角色创建/详情 | RoleMarket.onSelectRole → `roleDetail` | RoleDetail |
| 工作流创建 / 详情 | `showWorkflowCreate` / `workflowDetailId` | WorkflowCreate / WorkflowDetail |
| 编排列表 / 新建 / 编辑 | `/orchestration` / `/orchestration/new` / `/orchestration/:数字/edit` | OrchestrationListPage / OrchestrationPage |
| 编排文档 MD / YAML | `/orchestration/:数字/md` / `/orchestration/:数字/yaml` | OrchDocPage（两个格式，同一文件） |
| 列表 pathname 前缀（6） | `/agents`、`/workflows`、`/tasks`、`/inbox`、`/teams`、`/memory` | 对应列表；`/agents/1` 也只选 agents，不解析详情 ID |
| `/` 及其余 pathname | `getInitialNav` 兜底 projects | ProjectManager；`/monitor`、`/automations` 等不能据名宣称可直达 |
| 管理员资料链接 | `/prototype/index.html`，新标签；只向 isAdmin 渲染 | 静态原型壳与主档链接（非 React 页面） |

补充入口均纳入矩阵：页面内的模态、抽屉、页签不按每个 data row 虚增「路由数」。App 覆盖态优先于 switch；切侧栏只 setNav，未清掉已有详情状态，属于全局返回/上下文问题（M01）。

## 3. 页面族矩阵

`capability_state` 仅描述核实到的能力，不作全功能通过声明。`priority_inputs` 依次为 **偏差 D / 任务价值 F / 复用 R / 风险或依赖 K**；高/中/低是基于任务位置的设计判断，**F 不是线上频率统计**。共用 M01、M02 适用于全站，逐行列出主要差异。无原型的补充行也必须参与后续全站设计。

<!-- FAMILY_MATRIX_START -->
| family | user_job | product_section | prototype_variants | route | React_owner | capability_state | mismatch | priority_inputs |
|---|---|---|---|---|---|---|---|---|
| agent-detail | 配置 Agent、看工作与证据 | §5.4/§6.4；R5-1、R26-1…4 | 6 文件；见 `agent-detail` 清单 | O:agentDetail（创建/详情） | AgentDetail.tsx；components/agent-detail/；AgentConfigEditor | 可达，六顶栏、能力5/设置7、共享草稿真保存 | M03；原型四栏与16节不能覆盖 R26 六栏现状；M01 | 高/高/高/高：草稿与权限 |
| agents | 找到身份、创建并绑定运行时 | §6.3b/§6.4；R5-1 | 2 文件；见 `agents` 清单 | S:agents；/agents 前缀 | AgentBuilder.tsx；AgentDetail.tsx | 可达，列表及新建覆盖态 | M03、M01；凭据留运行时，不恢复 Provider/API Key 字段 | 中/高/高/中：运行时目录 |
| alerts | 定位故障并确认、追查根因 | §5.11/§6.11；R4-3 | 5 文件；见 `alerts` 清单 | S:alerts | AlertsPage.tsx | 可达，真实列表/类型过滤/单个与全部确认 | M01；P/alerts__* 升格详情没有独立 URL，确认不等于修复 | 中/高/中/中：关联对象深链 |
| approvals | 据上下文批准或驳回 | §5.17/§6.17；R6-3 | 1 文件；见 `approvals` 清单 | S:approvals | ApprovalPage.tsx | 可达，选择审批、响应及刷新 | M01；P/approvals.html 作为上下文工作台对照，未把回应等同自动发布 | 中/高/高/高：决策与审计 |
| audit | 按人、动作、目标追溯事件 | §5.15/§6.15；裁⑦ | 7 文件；见 `audit` 清单 | S:audit（audit:view） | AuditLog.tsx | 可达，查询/统计/事件数据 | M11、M01；旧 audit.jsonl 权威文案过期 | 中/中/高/高：敏感字段 |
| automations | 建立触发规则、管理版本并查投递 | §6.31；R25-4/5/11 | 1 文件；见 `automations` 清单 | S:automations；列表选择→页签 | Automations.tsx；stores/automations.ts | 可达，v27 标签化；触发器、规则版本只读 diff、账本 | M04；Run now/Replay 执行器未接、回滚未接，不能把演示按钮变真承诺 | 高/高/高/高：双权限账与执行能力 |
| board | 创建、指派、受理和完成任务 | §6.20；R0-2/3、R25-8 | 5 文件；见 `board` 清单 | S:tasks；/tasks 前缀 | Tasks.tsx；components/task/ | 可达，看板、筛选、新建、完成、三轨指派确认 | M05、M01；受理门未接入，done 证据为建议；工作流选择缺口同 M06 | 高/高/高/高：停车闸与执行时机 |
| canvas | 编排固定流程、校验并 Apply | §5.5/§6.5/§6.30；R6-3、R5-4 | 6 文件；见 `canvas` 清单 | S:orchestration；5 个 pathname 形态 | OrchestrationListPage.tsx；OrchestrationPage.tsx；OrchDocPage.tsx | 可达，列表/画布/MD/YAML；子视图落到组件 | M12；原型节点/边/diff 变体不等于单独 URL；文档保存反馈风险 | 高/高/高/高：发布人批及已有实例 |
| chat | 和指定 Agent 私密对话 | §5.8/§6.8；RULINGS §四私密会话 | 1 文件；见 `chat` 清单 | S:chat | ConversationCenter.tsx；components/ChatWindow.tsx | 可达，会话与 Agent 选择；项目上下文选择仅本页 | M07、M08；设计登录即可用，App 要 project:read；项目上下文未持久接入 | 高/高/高/高：私密性与运行归属 |
| control-plane | 看域/队列/调和并治理运行 | §5.3/§6.3/§6.30；R4-1、R6/7、R25-3/7 | 6 文件；见 `control-plane` 清单 | S:control-plane | AgentControlPlane.tsx；components/control/ | 可达，域树/队列/调和、策略、总闸、金标集 | M09；exec_ledgers 只建不写，Domain 非安全边界，不伪造预算恒等式 | 高/高/高/高：危险操作与单副本承诺 |
| decision-models | 登记模型、绑定用途、看探测结果 | §5.19/§6.23 | 4 文件；见 `decision-models` 清单 | S:decision-models | DecisionModels.tsx | 可达，真目录/绑定/重探接口 | M01；登记不等于在用，未配置适配器可为 unprobed（页首契约）；详情变体合在列表 | 中/中/中/高：探测与用途授权 |
| discipline | 理解全站公共交互纪律 | §6.0；R3-1 | 1 文件；见 `discipline` 清单 | 静态资料 P/discipline.html | 无业务 owner；App 静态资料入口 | 元页，设计说明 | M02、M16；标题12条而正文含⑬，按条款核对，不按标题计能力 | 中/低/高/低：规则先行 |
| env-advisor | 看本机画像、比较部署方案 | §6.25；R6-2 | 5 文件；见 `env-advisor` 清单 | S:env-advisor | EnvAdvisor.tsx | 可达，真实画像/方案；平台零代执行 | M01；P/env-advisor__* 为方案/画像变体；步骤确认框 disabled（页面代码），非安装向导 | 中/低/中/中：本机数据与出域边界 |
| finetune | 建批次并查看自测门禁结论 | §5.19/§6.24 | 3 文件；见 `finetune` 清单 | S:finetune | Finetune.tsx | 可达，真批次接口与服务端 verdict | M01；原型 new/cmd 合在页面，不能将批次登记/命令预览宣称平台已训练模型 | 中/中/中/高：硬件与外部训练 |
| inbox | 处理需我拍板的通知 | §6.21/§6.0⑫ | 2 文件；见 `inbox` 清单 | S:inbox；/inbox 前缀 | Inbox.tsx；stores/collab.ts | 可达，真实通知和已读/归档动作 | M01；P/inbox__af-116 的上下文详情不是独立 pathname | 中/高/高/中：通知关联任务 |
| index | 定位功能与设计资料 | §2.10a/§5.1/§6.0；R9-1 | 1 文件；见 `index` 清单 | App 壳；管理员 /prototype/index.html | App.tsx；components/ui/AppTopBar.tsx | 元页；React 六组壳与静态原型索引并存 | M01、M02、M07；静态34项≠侧栏27项，资料入口仅管理员 | 高/高/高/高：全站导航与权限 |
| integration | 看 AgentCard、通道与协议边界 | §6.27；R4-2、R8-3、R25-11 | 5 文件；见 `integration` 清单 | S:integration | Integration.tsx | 可达，M0 卡片/渠道读取；配置写入在 Agent 能力页 | M10；M2 冻结、扩展同意契约预留、im_bindings 写侧挂账 | 中/中/中/高：凭据与外部协议 |
| isolation | 看执行档位、验证可用能力 | §6.26；R4-1 | 6 文件；见 `isolation` 清单 | S:isolation | Isolation.tsx | 可达，契约/validate；不支持档位明示拒绝 | M10；容器/微虚拟机执行体未开，Domain 不等同隔离 | 中/中/高/高：fail-closed |
| knowledge | 管理知识资产、空间和外部源 | §5.9/§6.9；R6-1、R7-4 | 2 文件；见 `knowledge` 清单 | S:knowledge | KnowledgeBase.tsx；components/knowledge/ | 部分：公共知识/项目空间映射/真实源及晋升说明 | M08；源↔空间/源级授权无端点、成员/文档数等不造数 | 高/高/高/高：资产归属与预览 |
| login | 登录与首次改密 | §5.1/§6.1；R0-4、裁⑦ | 2 文件；见 `login` 清单 | 未登录/强制改密门，无独立路由要求 | LoginPage.tsx；components/ForcePasswordChange.tsx | 元页流程可达，服务端会话、失败及改密表单 | M11；原型旧登录/节流描述不能覆盖现行认证；完整异常态待浏览器验收 | 中/高/高/高：身份门 |
| memory | 浏览、晋升、撤回记忆并查看评估 | §6.30/§6.9；R6/7、R25-1/6/7 | 1 文件；见 `memory` 清单 | S:memory；/memory 前缀 | Memory.tsx；stores/rsi.ts | 可达，层/内容域/生命周期、评审、可改面与金标选择 | M09、M15；L0原文≠memories行，自报与平台验证须分标 | 高/高/高/高：晋升及治理门 |
| metrics | 理解消耗、延迟与实体分布 | §5.12/§6.12 | 1 文件；见 `metrics` 清单 | S:monitor | MonitoringDashboard.tsx；components/EntityBreakdownPanel.tsx（各详情复用） | 可达，真实 breakdown/rankings/sessions/stats，30s刷新 | M13；当前24h聚合+7d延迟不同窗；静默失败与原型7d面需对账 | 高/高/高/中：指标真源与时间窗 |
| projects | 建项目、理解关联对象、查看文件 | §5.13/§6.13/§6.13b | 4 文件；见 `projects` 清单 | S:projects；/ 兜底；O:projectDetailId | ProjectManager.tsx；ProjectDetail.tsx | 部分：创建/执行/停止/详情六栏可达；文件 tab 无实现 | M06；创建从 Agent 自动取首工作流≠项目多选绑定；history 仍占位 | 高/高/高/高：项目→任务→工作流 |
| relations | 理解实体关系与权限归属 | §2/§3.3/§6.29；R5-2…6 | 1 文件；见 `relations` 清单 | 静态资料 P/relations.html | 无业务 owner；App 静态资料入口 | 元页，关系说明 | M02；不把关系图变成新的资源管理入口；Team≠Squad≠Domain | 中/低/高/低：统一术语 |
| replay | 回看任务运行证据 | §6.22/§6.0⑪ | 3 文件；见 `replay` 清单 | S:replay；页面内选任务 | Replay.tsx；stores/replay.ts | 可达，任务→runs 只读时间线 | M14；原型 run/rerun 不代表已实现逐事件转录、恢复上下文、重跑按钮 | 高/中/高/高：证据链与重跑边界 |
| roles | 引用或派生 Agent 人设 | §5.14/§6.14；术语 CustomRole | 5 文件；见 `roles` 清单 | S:roles-page；O:roleDetail | RoleMarket.tsx；RoleDetail.tsx | 可达，内置参考、自定义与编辑 | M12、M01；保存未等成功即显示已保存；人设不授予 RBAC 权限 | 中/中/高/中：表单与草稿 |
| runtime | 观测会话、定位失败并重试 | §5.10/§6.10；§6.0③⑪ | 5 文件；见 `runtime` 清单 | S:runtimes 会话区 + S:monitor；无 S:runtime | Runtimes.tsx；MonitoringDashboard.tsx；stores/runtimes.ts | 部分但真实：runtime summary/stats/sessions/retry + metrics 会话/延迟 | M13；非缺失功能；原型会话详情/探针限流/SSE 不等同当前两个 owner | 高/高/高/高：会话与运行实体区分 |
| runtimes | 发现机器CLI模型、控制可见性 | §6.28；RULINGS §四凭据裁撤 | 1 文件；见 `runtimes` 清单 | S:runtimes 注册表区 | Runtimes.tsx；stores/runtimes.ts | 可达，daemon 注册表、心跳、模型目录、owner 可见性 | M13；状态UI仅online/非online二态，不能声称四态；与 runtime 共页须区分任务 | 中/高/高/高：凭据留本机 |
| squads | 管理 leader、成员与指派 | §6.29；R5-4/6、R8-4 | 1 文件；见 `squads` 清单 | S:teams → squads tab → 详情；无 S:squads | Teams.tsx（SquadDetailPanel 等）；stores/teams.ts | 部分但可达，成员/指令/指派真实 | M17；协议12节点时间线未接入；不得因脚本缺 case 新增独立侧栏 | 高/高/高/高：归档/指派/Team区别 |
| stage-model | 维护阶段名称和生命周期定义 | §6.19；R0-1 | 8 文件；见 `stage-model` 清单 | S:stage-model | StageModel.tsx；stores/stageConfig.ts | 部分：目录读取/改名/ETag保存；四语义锚未做 | M05；原型 stage-new/anchor-* 不能当可操作现状；代码文案与 R0-1 存差 | 高/中/中/高：全站阶段真源 |
| teams | 管理组织成员、资产与配额 | §6.29；R5-3/5/6、R8-4 | 2 文件；见 `teams` 清单 | S:teams；/teams 前缀；teams tab/详情 | Teams.tsx；stores/teams.ts | 可达，Team 与 Squad 双栏实体分开 | M17、M01；详情变体无深链；模板次批不假装落地，归档不停在跑 run | 中/高/高/高：组织权限 |
| tools | 发现、注册与编辑工具技能 | §5.7/§6.7；R5-2 | 7 文件；见 `tools` 清单 | S:tools；O:toolDetail | ToolMarket.tsx；ToolDetail.tsx | 可达，三类目录、详情、技能多文件包 | M12、M01；保存成功反馈未等待结果；快照上传不叫同步 | 中/高/高/中：共享表单与引用 |
| users | 管理用户、权限与项目分配 | §5.16/§6.16/§7；裁⑦、R0-4 | 7 文件；见 `users` 清单 | S:users（user:manage） | UserManagement.tsx | 可达，真实用户接口、权限/项目管理 | M11、M07；users.json 不是权威；零权限可见性与旧原型不同 | 中/中/高/高：身份及授权 |
| workbench | 查看变更阶段、风险和产物进度 | §5.2/§6.2 | 7 文件；见 `workbench` 清单 | 无当前 App 入口；/ 实际 projects | 无可达 page owner；stores/changes.ts 及旧组件仍在仓库 | 未接入口，不等于已裁撤 | M18；脚本 home/Home.tsx 注释过期；需挂账决定去向，不能自动复活导航 | 高/待定/中/高：变更与项目概念 |
| workflows | 创建流程、查看步骤与执行 | §5.6/§6.6 | 3 文件；见 `workflows` 清单 | S:workflows；/workflows 前缀；O:create/detail | WorkflowList.tsx；WorkflowCreate.tsx；WorkflowDetail.tsx | 可达，列表、创建、详情/步骤编辑与运行数据 | M01；原型详情/new 的 URL 与覆盖态不同；后续核不可变发布与保存状态 | 中/高/高/高：编排及项目引用 |
| profile（补充） | 管理个人资料与口令 | §5.1/§5.16/§7 身份 | 0，需补原型覆盖 | 用户区 → case profile | UserCenter.tsx | 可达，个人资料/改密 | M01；35 原型族无专属个人中心文件 | 中/中/高/高：身份 |
| legacy-assembly（孤立） | 历史装配视图 | §5.5/§6.5（概念参照） | 0 | 无 App 导入/渲染入口 | AssemblyView.tsx | 文件存在、用户不可达 | 不计当前站点入口；不能仅凭文件恢复页面 | 低/待定/低/中：先定归属 |
| legacy-security（孤立） | 历史安全设置 | §5.16/§6.16（概念参照） | 0 | 无 App 导入/渲染入口 | SecurityPage.tsx | 文件存在、用户不可达 | 不计已实现部署安全卡；不能误称已裁撤 | 低/待定/中/高：身份安全 |
| artifact-editor（裁撤） | 历史产物文档编辑 | §5.18/§6.18（2026-10-15裁撤）→§6.13b | 0；保留 projects__files 查看变体 | 无现行独立入口 | 无可达 page owner；components/ArtifactTab.tsx 为遗留 | 编辑入口已裁撤；查看应只读 | M19；不要恢复 .specs 产物编辑，不混同 OrchDocPage 的编排配置 | 排除编辑/查看高/查看高/边界高 |
<!-- FAMILY_MATRIX_END -->

## 4. 已核实偏差与能力边界

下面是发现登记，不是新裁定。每项同时给出设计条款和实现落点；已由 R26/R25 认可的差异须继承，不能再次当作未经允许的错误。矩阵中仅引 M01 的族，本次核到入口/能力骨架及公共深链差异，**没有逐项验完所有字段、按钮和异常变体**。

| ID | 依据与代码证据 | 对下一批的约束 |
|---|---|---|
| M01 全站状态路由 | R3-1、主档 §6.0①②⑦；`frontend/src/App.tsx` 的 `getInitialNav` 仅7前缀、`navigate` 仅 `setNav(id)`，六种覆盖态均在 switch 前；页面筛选/页签没有读写浏览器 query/hash 的实现（stores 中 URLSearchParams 是 API query，不是页面深链）。 | 统一导航/返回/草稿/滚动先定规则；当前 `/agents/1` 不进详情、详情中点其他侧栏仍可能被覆盖态挡住。不能把 pathname 文案当已接路由。 |
| M02 原型壳滞后 | R9-1 已明确取代「工作区/管理」两组；`P/agent-detail.html` 仍有两处 `nav-grp`，`P/index.html` 是34项设计索引；`App.tsx` 为6组27项。 | 原型改为现行6组导航规则；设计资料索引保留其元页面身份，不能直接拿34项替换27项侧栏。 |
| M03 Agent 批准差异 | R26-1…4；`components/agent-detail/panes.ts`、`OverviewPane.tsx`、`WorkPane.tsx`、`components/agent-config/AgentConfigEditor.tsx`、`components/agent-config/useAgentDraft.ts`；主档 §6.4 已有 v26 注，`P/agent-detail.html` 与 `P/agent-detail__config.html` 仍保四栏/16节形态。 | 继承六顶栏及创建两栏；监控在概览。无 per-agent runs 就显示24h模型会话且标代替口径；Cost/来源/30d/转录/Access 两轴等11条不造数。记忆/对话合并满足 R26-2 退役条件后才收回四栏。 |
| M04 自动化已落地与未接面 | §6.31；R25-4/5/11；`pages/Automations.tsx` 的 `PAGE_TABS`、`RuleVersionSection`、禁用 Run now 和 Replay 说明，`stores/automations.ts` 读取真账本；`P/automations.html` 演示回滚不可当生产能力。 | v27 已标签化，不再把它写成九节全量平铺现状。保留只读版本 diff、无回滚；执行器未接给原因。HMAC/token 双通道仍是现行，不自行退役 token；concurrency_policy 表有列不等于 replace 引擎已做。 |
| M05 任务与阶段门 | §6.19/§6.20、R0-1/2、R25-8；`pages/Tasks.tsx:65` 为 `triageGateWired=false`；`components/task/MarkDoneForm.tsx` 为建议式证据；`components/task/AssigneePicker.tsx` 含 AssignConfirm；`pages/StageModel.tsx` 的 save 只改 name，页面文字却陈述固定语义锚。 | 不把 done 建成硬门；指派确认层和停车闸已接，不重复判缺。四语义锚尚未实现，重画原型的 anchor/new 变体须明确能力边界；不能靠一段解释文字宣称后端门已具备。 |
| M06 项目主任务断点 | §6.13(a–e)、§6.13b；`pages/ProjectManager.tsx:29` 创建时取 Agent 的首个 workflow_id，没有项目多选绑定控件；`pages/ProjectDetail.tsx:12` 六个 tab 不含 files，history 分支只显示「执行历史将在 Agent 运行后自动记录」。`components/task/NewTaskForm.tsx` 没有工作流选择器。 | 项目多选工作流/任务显式选流程/Default 兜底不可用 Agent 关联工作流替代；只读文件查看仍缺，不能误报裁撤。后续需确认所需 API 与数据契约，再决定实施范围。v27 六栏键盘和对话挂载改进保留。 |
| M07 权限显示与设计冲突 | §5.8/§6.8 写「登录即可用」，§6.16 写零权限用户仅见对话；`App.tsx` chat 分支却要求 project:read，侧栏仅 users/audit 按 perm 过滤，其余通常显示后进入 EmptyPerm；profile/inbox/alerts/control-plane 仍有入口。 | 记录可见性与内容授权两层差异，不擅自放宽后端或为对话绕鉴权；Task 2 定能力反馈表现，权限语义若要改变须走裁定。 |
| M08 对话与知识能力缺口 | §6.8/§6.9、R6-1；`pages/ConversationCenter.tsx` 项目背景选择只在本页；`pages/KnowledgeBase.tsx` 页首与 `components/knowledge/KnowledgeSpacesSection.tsx`、`ExternalSourcesSection.tsx` 明示项目空间映射、源关联/授权缺接口。 | 对话私密、不自动建任务；挂背景不能假装已入运行上下文。空间人数、文档数、关联授权不能补演示值。知识=资产域，记忆=唯一加工管道。 |
| M09 治理证据不能伪造 | §6.3/§6.30；R25-3/6/7 结案；`pages/AgentControlPlane.tsx` 挂 `GoldenSetsCard`、`RsiSwitchesCard` 等真组件；`pages/Memory.tsx`/`stores/rsi.ts` 支持 frozen 集选择和 self_declared 分路。 | 总闸真行、金标集管理已做；`exec_ledgers` 明确只建不写。没有预算帽上游就不画已成立的 expected=actual；Domain 不是安全边界，集群卡仍如实表达单副本承诺。 |
| M10 执行/集成的保守边界 | §6.26/§6.27、R4-1/2、R8-3、R25-11；`pages/Isolation.tsx` 对不可用档位 disabled，文案明确未实现；`pages/Integration.tsx` 只读卡片/渠道，凭据配置归 Agent 详情。 | 契约先行≠容器可用；A2A 仅M0，M2冻结，外部扩展同意契约是预留；im_bindings 入站身份解析写侧未接，不据表存在画成连通。 |
| M11 身份/审计历史文字 | 裁⑦、R0-4；主档 §6.15/§6.16 嵌图仍写 audit.jsonl/users.json，`P/login.html` 节流抽屉仍写进程内计数；现行代码入口 `backend/routes/auth_api.py`、`backend/services/user_store.py`、`backend/services/audit_service.py` 与 App 会话/强制改密分支。 | MySQL 权威档/SQLite体验档、服务端会话、落库节流优先；原型改文案但不抄生产账号/密钥。用户管理与个人中心必须区分。此处不声称全部认证异常已浏览器验证。 |
| M12 保存反馈与对象边界 | §6.0①④、§6.5/§6.7/§6.14；`ToolDetail.handleSave`/`RoleDetail.handleSave` 调 `onSave` 后立即 `setSaved(true)`，App 对应 fetch `.then` 未检查 res.ok；`OrchDocPage.handleSave` 未检查状态即标已保存，且 MD/YAML 分支都提交 `yaml_raw: content`。 | 后续表单规则须区分保存中/已存/失败，不能丢弃失败草稿。MD保存内容契约需另核，不在盘点直接修。编排配置文档编辑不是已裁撤的 .specs 产物编辑。 |
| M13 观测分散与时间窗 | §6.10/§6.12/§6.28、§6.0③⑪；`pages/Runtimes.tsx` + `stores/runtimes.ts` 是真 runtime 概览/会话/retry 与注册表，`statusCell` 仅 online/非online；`MonitoringDashboard.tsx` 使用 minutes=1440 聚合、days=7 延迟、30s定时刷新，fetchAll 的最终 catch 为空。 | runtime 不能记作完全缺失，也不能与 runtimes 发现混为一种任务；四态健康、SSE、可分享会话详情未从当前页面得到完整实现证据。失败不能在重画时被空/0伪装，窗口和来源要逐指标标注。 |
| M14 回放深度 | §6.22/§6.0⑪；`pages/Replay.tsx` 与 `stores/replay.ts` 选 task、读取 `/api/tasks/{id}/runs`，只展示 status/时间/summary/error；`P/replay__run.html`、`P/replay__rerun.html` 承载更细执行与重跑流程。 | 现状是只读任务运行时间线；不宣称逐事件 seq、工具调用、上下文恢复或从该页重跑已实现。重试在 Runtimes，是不同动作。 |
| M15 记忆词义与旧状态表 | R6-1、R25-1/6 及 §五点五·三结案优于旧挂账表；`stores/rsi.ts` 的 MEMORY_DOMAINS/MEMORY_LIFE_STATUSES 和 `pages/Memory.tsx` 已接线。 | L0是对话原文管道；不能虚造 memories 中 L0 行。层级/内容域/生命周期/晋升态分开；不要把已完成的前端四字段接线再列为待做。 |
| M16 纪律标题数与正文 | R3-1、主档 §6.0 标题「12条」，正文有①…⑬（⑬身份修复前冻结外写）；本轮未改该主档。 | 逐条引用；冻结身份条件要读当前 R0-4 已修复事实，不把旧阶段门当永久禁令。标题数字不是已实现功能数。 |
| M17 Team/Squad 合页而非消失 | §6.29、R5-3…6/R8-4；`pages/Teams.tsx` 的 TABS=['teams','squads']、详情分支与 PlanningNotice 明示协议12节点时间线未接入。 | 两实体并列，Team不可指派、Squad不拥有资产且无Team外键；归档只阻未来指派不取消在跑run。无 squads case 是合页落点，不新增冗余侧栏；模板次批仍按 R5-5 保留边界。 |
| M18 工作台入口断开 | §5.2/§6.2 仍定义工作台/变更总览；`App.tsx` 无 home/workbench case、无 Home 导入，根路径返回 projects；`scripts/proto_parity_check.py` 仍注 workbench→home/Home.tsx；仓库有 stores/changes 和旧 ArtifactTab 等不构成入口。 | 这是未接入口的设计族，未找到裁撤该业务的现行条款，不能归为已删除功能，也不能借本盘点恢复工作台。由后续规则/排期明确项目与变更工作台的承载关系。 |
| M19 裁撤面与保留面 | 主档 §5.18/§6.18 明确2026-10-15裁撤产物编辑，§6.13b保留只读文件查看；R26-1明确删除 Agent 详情侧栏及 AgentDetailPage；RULINGS §四撤销 Provider/Base URL/Agent级API Key。 | 不能复活这三类入口。主档版本链记载删除的8张孤儿原型（approvals__ap-17/18/19/22/23、metrics__role-frontend/role-review/tpl-pipeline-v3）不在127内，不补回。不可达 AssemblyView/SecurityPage 只有代码证据，未据此推断已裁撤。 |

首批代表页输入已具备：**项目/任务**（M05/M06）、**Agent 详情**（M03）、**自动化**（M04）、**监控或管控面**（M09/M13）。Task 4 才据四项输入确定批次，本盘点不擅自固定完整实施顺序。所有族都要在实施批覆盖正常、加载、空、错误、无权限、只读/危险操作、窄屏与键盘状态；本次未跑浏览器，不用静态计数代替这些验收。

## 5. 原型文件逐族覆盖清单（127 个，零省略）

| family | 文件（目录均为 P/） |
|---|---|
| agent-detail | `agent-detail.html`、`agent-detail__config.html`、`agent-detail__delete-agent.html`、`agent-detail__probe-refused.html`、`agent-detail__probe-timeout.html`、`agent-detail__run-failed.html` |
| agents | `agents.html`、`agents__new.html` |
| alerts | `alerts.html`、`alerts__agent-dead.html`、`alerts__exec-fail.html`、`alerts__selfheal.html`、`alerts__token.html` |
| approvals | `approvals.html` |
| audit | `audit.html`、`audit__evt-403-roles.html`、`audit__evt-cp-schedule.html`、`audit__evt-create-agent12.html`、`audit__evt-del-domain.html`、`audit__evt-upd-agent1.html`、`audit__evt-user-zhangsan.html` |
| automations | `automations.html` |
| board | `board.html`、`board__af-109.html`、`board__af-116.html`、`board__mark-done.html`、`board__task-new.html` |
| canvas | `canvas.html`、`canvas__apply-diff.html`、`canvas__edge-review-frontend.html`、`canvas__node-legacy.html`、`canvas__node-review.html`、`canvas__strategies-versions.html` |
| chat | `chat.html` |
| control-plane | `control-plane.html`、`control-plane__domain-default.html`、`control-plane__domain-prod.html`、`control-plane__domain-test.html`、`control-plane__group-code-review.html`、`control-plane__task-frontend.html` |
| decision-models | `decision-models.html`、`decision-models__bind.html`、`decision-models__jev.html`、`decision-models__register.html` |
| discipline | `discipline.html` |
| env-advisor | `env-advisor.html`、`env-advisor__plan-l1.html`、`env-advisor__plan-l2.html`、`env-advisor__plan-l3.html`、`env-advisor__profile-l4.html` |
| finetune | `finetune.html`、`finetune__cmd.html`、`finetune__new.html` |
| inbox | `inbox.html`、`inbox__af-116.html` |
| index | `index.html` |
| integration | `integration.html`、`integration__card.html`、`integration__etag.html`、`integration__obs.html`、`integration__watch.html` |
| isolation | `isolation.html`、`isolation__downgrade.html`、`isolation__egress.html`、`isolation__runsc.html`、`isolation__t2.html`、`isolation__t3.html` |
| knowledge | `knowledge.html`、`knowledge__notion-source.html` |
| login | `login.html`、`login__pwd-change.html` |
| memory | `memory.html` |
| metrics | `metrics.html` |
| projects | `projects.html`、`projects__agentflow.html`、`projects__files.html`、`projects__new.html` |
| relations | `relations.html` |
| replay | `replay.html`、`replay__rerun.html`、`replay__run.html` |
| roles | `roles.html`、`roles__derive.html`、`roles__derived.html`、`roles__recon.html`、`roles__reviewer.html` |
| runtime | `runtime.html`、`runtime__probes-ratelimit.html`、`runtime__rt-1-1783346200.html`、`runtime__rt-1-1783349487.html`、`runtime__session-filters.html` |
| runtimes | `runtimes.html` |
| squads | `squads__code-review.html` |
| stage-model | `stage-model.html`、`stage-model__anchor-done.html`、`stage-model__anchor-started.html`、`stage-model__anchor-unstarted.html`、`stage-model__save-preview.html`、`stage-model__stage-0-change.html`、`stage-model__stage-edit.html`、`stage-model__stage-new.html` |
| teams | `teams.html`、`teams__agentflow.html` |
| tools | `tools.html`、`tools__code-review-skill.html`、`tools__fs-read-write.html`、`tools__mcp-fetch.html`、`tools__mcp-filesystem.html`、`tools__new.html`、`tools__skill-browser.html` |
| users | `users.html`、`users__admin.html`、`users__lisi.html`、`users__newbie.html`、`users__testuser.html`、`users__user-new.html`、`users__wangwu.html` |
| workbench | `workbench.html`、`workbench__change-agent-control-plane.html`、`workbench__change-agent-domains.html`、`workbench__change-capability-groups.html`、`workbench__change-k8s-final.html`、`workbench__change-knowledge-plus.html`、`workbench__change-multi-provider.html` |
| workflows | `workflows.html`、`workflows__new.html`、`workflows__review-pipeline.html` |
