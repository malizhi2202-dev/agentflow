# WS-28 后端实现记录

## 文件边界

本任务实际写入：`backend/main.py`、`backend/__init__.py`、`backend/tests/test_main.py`、`requirements.txt`、`.specs/backend-28-SUMMARY.md`。未修改前端文件。

## 接口契约

- `GET /api/health`：返回 `{"status":"ok"}`。
- `POST /api/ask`：请求 `{ "question": "..." }`，拒绝空白、超长（>4000）及额外字段；成功返回 `id`、规范化的 `question`、两个不同角色的 `agents[{role,analysis}]` 和独立汇总 `answer`。
- `GET /api/history`：返回 `{ "items": [...] }`，新记录优先，进程内最多保留 100 条。
- 推理端点及 Bearer token 仅从 `AF_PROJECT_INFERENCE_URL` / `AF_PROJECT_INFERENCE_TOKEN` 读取；每个角色与汇总分别发起一次 POST。上游错误/空结果响应经脱敏，失败问答不写历史。

## 验证

- 命令：`python.exe -c ... TestClient smoke ...`，实际输出：`smoke ok: health, validation, two role records, synthesis response, history`。
- `python.exe -m py_compile backend/main.py backend/tests/test_main.py`：退出码 0。
- `python.exe -m pytest -q backend/tests/test_main.py`：未运行，当前工具链未安装 pytest（`No module named pytest`）。测试材料已写入，尚未执行。
- 真实平台推理、推理超时/异常端到端、持久托管和前端联调：待平台托管注入项目凭据并与 WS-27/WS-29/WS-30 集成后验证；不能把上述本地 smoke 视为真实推理验收。

## 自查

- 采用 Python 标准库 `urllib`、`asyncio.to_thread` 与 FastAPI/Pydantic；未新增 HTTP 客户端依赖。
- 6 维检查：模块职责集中于 API/推理/历史；仅改任务边界内后端文件；无重复 prompt 调用路径；没有预留扩展层；无反向依赖；领域字段使用 question/analysis/answer。
- 沿用抽象 grep：空白新项目，未发现既有后端 API、Repository、客户端或错误处理抽象；沿用既定 FastAPI 栈。
- 数据库/schema：未引入数据库或 schema 变更，历史按要求保存在服务进程内存中。
- 越界检查：仅上述 5 个文件；前端及共享配置未触碰。

## WS-35 G3 复审补证（2026-12-10）

### 基线与逐文件边界对照

- 复核依据：WS-35 描述指定的 WS-28 评论 #54；该评论在当前项目资料中未随任务/评论摘录提供正文，无法把声明内容独立归因至原始评论。WS-27 当前可见评论 #68/#69/#70/#71 与 `.specs/integration-31-DELIVERY.md` 可作交付上下文，不能替代 #54 的原始声明。
- Git：当前 checkout 的 `git ls-files backend/main.py backend/__init__.py backend/tests/test_main.py requirements.txt .specs/backend-28-SUMMARY.md` 无输出；`git status --short` 对这五个文件均为未跟踪。故没有可归因的 WS-28 Git 基线、可信逐行 diff 或 Critical 修复提交引用。实际替代证据是本文件列出的任务声明文件清单、当前五个文件内容、`tests/e2e` 集成测试记录和下方本轮命令回执。其限制是不能证明文件具体由哪个执行者/提交写入，也不能将旧文件状态与本轮修改做差异比较。
- 文件对照：`backend/main.py` 为 API、推理和历史实现；`backend/__init__.py` 为包标记；`backend/tests/test_main.py` 为后端单元测试；`requirements.txt` 为 FastAPI/Pydantic 依赖；本摘要为证据记录。当前树中这些文件均处在 WS-28 声明清单内。未发现可读的 backend-28 写入边界独立文件；故逐文件“实际差异”无法从 Git 核验。没有报告的 Critical 项或已实施 Critical 修复，修复提交引用：N/A（无可归因基线且无 Critical 修复记录）。

### R1–R6 实质自查

- R1 范围：按 WS-28 摘要声明核对五个文件，只涉及后端 API、依赖、测试和总结；未改前端、部署或平台服务代码。Git 未跟踪状态使作者/改动时间无法验证。
- R2 行为：`/api/health`、`/api/ask`、`/api/history` 实现与上方契约一致；请求模型拒绝额外字段，空白字符串在路由层拒绝；成功需两个角色及汇总推理成功后才写历史。
- R3 异常：HTTP 上游错误转换为不含上游正文的通用异常；空答案拒绝；超时分支映射 504，其他异常映射 502，异常内容不返回；失败路径在历史写入之前结束。现有测试覆盖异常/空结果；超时测试缺失。
- R4 安全/凭据：URL 与 token 只从环境变量读取；Bearer 仅加入上游请求头；错误响应未拼接异常消息。检查路径未发现主动打印/返回 token 的代码。未执行专用静态扫描或真实凭据泄漏扫描。
- R5 可维护性/依赖：使用 FastAPI/Pydantic、标准库 urllib 与 `asyncio.to_thread`；无数据库/schema/迁移变更。推理调用顺序串行，每问三次，连接等待上限 600 秒；历史是进程内存且最多 100 项，进程重启会清空。
- R6 验证/交接：记录当前实际命令、退出码和限制如下；真实推理端到端以 WS-30/32/集成报告历史结果为证据，本轮没有调用真实推理。

### 测试实测与处置

- `D:\ai\agentflow\backend\data\toolchains\python\python.exe -m pytest -q backend/tests/test_main.py`：退出码 1，pytest 未安装（`No module named pytest`），现有 pytest 用例未执行，不能判为通过。
- `D:\ai\agentflow\backend\data\toolchains\python\python.exe -c "import sys;sys.path.insert(0,'.');from fastapi.testclient import TestClient;from backend import main;c=TestClient(main.app);print(c.get('/api/health').status_code,c.post('/api/ask',json={'question':'  '}).status_code)"`：退出码 0，输出 `200 422`。确认健康及空白输入拒绝。
- 额外异常路径内联验证尝试：命令因 PowerShell/Python 引号转义产生 SyntaxError，退出码 1；未执行，不作为测试结果。
- 因 pytest 不可用，本轮无法执行已有测试中成功三次推理、秘密字符串脱敏、历史写入/空结果的完整测试。推理超时和错误映射仅代码检查，不能报实测通过。没有安装依赖或改写实现，避免引入边界外变更；无已证实缺陷需修复。
- Major 处置：Major 项未见独立审查记录；pytest 缺失及不可归因 Git 基线列为 G3 重大证据缺口，未宣称修复。建议总控据此保留条件/不通过裁决，补齐可执行测试工具链及原始评论/差异来源后再判。

### WS-27 交接

可核查路径：`.specs/backend-28-SUMMARY.md`、`backend/main.py`、`backend/tests/test_main.py`、`.specs/integration-30-TEST.md`、`.specs/integration-31-DELIVERY.md`、`.specs/integration-32-REGRESSION.md`。本轮回执：pytest exit 1（未运行）；健康/空白输入 smoke exit 0；真实推理未重跑。未通过/限制：pytest 缺失、超时/异常/空结果/凭据保护未完成运行时验证、WS-28 评论 #54 正文不可独立核对、无可归因 Git 基线和逐文件 diff、无 Critical/Major 原始审查票据。真实托管推理历史证据见 WS-30/32 报告，不等价于本轮异常路径测试。

## WS-38 当前基线与复验（2026-12-10）

### 来源与修复归属

- `get_comment_source_context(task_id=28, comment_id=54)` 实际返回 #54 正文：WS-28 声明 `backend/main.py`、`backend/__init__.py`、`requirements.txt`、`backend/tests/test_main.py`、本摘要五个文件；禁止前端/共享设计/前端依赖。本摘要按此声明核对。
- WS-35 摘要及 WS-27 #72 记载此前 pytest 不可执行、故障脚本因命令语法错误未执行。
- `get_comment_source_context(task_id=36, comment_id=74)` 实际返回 WS-36 声明：空白推理结果修复在 `backend/main.py` 异步返回路径；脚本覆盖超时/异常/空结果、不写历史和测试凭据不泄漏。当前源文件可见 `_infer` 对 `_request_inference` 返回值重新验证非空并 strip；归属与范围均为 WS-36 在 WS-28 后端边界内的最小修复，非本轮新修复。

### 当前工作区基线（SHA-256）

当前 checkout 中以下文件均为 Git 未跟踪，`git ls-files` 无条目；因此这里仅建立当前快照，不声称历史 diff、作者归属或旧基线。SHA-256 由项目 Python 工具链对当前字节计算：

| 文件 | SHA-256 | 与 #54 边界关系 |
|---|---|---|
| `backend/main.py` | `551c41ea919a35386136c9c865a2a9df231457cf444f6c976831fb68a19eb905` | 声明内；含 WS-36 空结果修复 |
| `backend/__init__.py` | `7eb70257593da06f682a3ddda54a9d260d4fc514f645237f5ca74b08f8da61a6` | 声明内；包标记 |
| `backend/tests/test_main.py` | `ab6fc337deb4d9e23f35eaa3a428d9beaaac72dbac098cda2ea98454d04d34d5` | 声明内；4 个 pytest 用例 |
| `requirements.txt` | `7eea2a0a766525736dfa88821c886744d979a6daf6a1a823e9f713e82b794993` | 声明内；FastAPI/Uvicorn 依赖 |
| `.specs/backend-28-SUMMARY.md` | `c38670aeb1ffc33a7ad7a2352f46f19874b79f2881a0abe44d004803e448b1d1` | 声明内；本次记录前快照 |
| `tests/e2e/backend-fault-paths.py` | `fb95cb02745b9e6e59605fd68004c04ebc03f9a2cbb9fe81d4e585d03fca704f` | WS-36 验证材料，非 #54 初始五文件声明；本轮未修改 |

### WS-38 测试回执

项目 Python：`D:\ai\agentflow\backend\data\toolchains\python\python.exe`，Python 3.13.14，pytest 9.2.0 已安装。

- `python.exe -m pytest -q backend/tests/test_main.py`：exit 1，收集错误 `ModuleNotFoundError: No module named 'backend'`，未计为用例通过。
- `python.exe -m pytest -q -o pythonpath=. backend/tests/test_main.py`：exit 0，`4 passed in 0.23s`。覆盖健康/非法输入（空白、额外字段）、两个角色后独立汇总及成功历史写入、推理异常凭据不泄漏且失败不写历史、底层空答案拒绝。
- `python.exe tests/e2e/backend-fault-paths.py`：exit 0。实测 timeout→504（0.013s）、异常→502（0.003s）、空结果→502（0s）；三项均历史数为 0；timeout/异常响应不含 `TEST-CREDENTIAL-DO-NOT-LEAK`。这是本地注入路由验证，不模拟 600 秒真实网络超时或泄漏真实 token。

WS-38 未改后端实现；未发生需修复的功能失败。重大问题处置：先前 pytest 收集失败已通过显式 `pythonpath=.` 解决并复跑通过；不存在可核验的 Critical 修复提交或原始 Major 审查票据，均记为不可归因/未提供，不能伪造。无数据库/schema 变更。未重启共享服务，未调用真实推理。

### R1–R6 与逐文件边界复核

- R1 范围：#54 五文件声明已由评论来源原文核验；代码/依赖/单测/摘要落在声明内。故障路径脚本为 WS-36 后续验证材料，不是本轮改写项。无前端或服务配置改动。
- R2 行为：接口仍符合上文契约；本轮 pytest 实证输入验证、双角色顺序、独立汇总与成功写历史。
- R3 异常：故障脚本实证超时、一般异常、空结果分别 504/502/502，失败均不写历史；覆盖的是本地注入，不含真实网络等待。
- R4 安全：测试标记凭据未进入错误响应；源码只从环境读取真实凭据并放入上游 Authorization 请求头，本轮未读取真实 token，也未做专用静态扫描。
- R5 维护/数据：FastAPI/Pydantic 与标准库 urllib/asyncio；单进程内存最多 100 条历史；无 DB/schema/迁移。
- R6 验证/交接：本节命令、退出码、用例和限制为本轮真实证据。WS-36 当前版真实 API/Chrome 证据仍见 `.specs/ws-36-RETEST.md`，本轮未重做；不将历史真实问答冒充本轮执行。

项目资料检索：本轮 `list_knowledge(project_id=7, query="WS-28 评论 54 WS-35 摘要 WS-36 评论 74 后端 pytest 异常路径 报告")` 返回来源空列表；`retrieved_context` 含项目记忆空间文档 78/片段 112（run 54/56 摘录），manifest source_id=112、document_id=78、版本 SHA-256 `b4d1c32ca950d89fe320033141f1daa88d33d17170744e99a6ff82b828e05414`，用于定位 WS-35/36 历史证据，已与评论原文及本地报告核对。`search_project_memory(project_id=7, query="WS-28 WS-35 WS-36 后端异常路径 空结果 main.py", limit=10)` 返回候选 179、175、132 等，均 confounded/reference_only_verify_source；只用作定位线索，未当作批准规则，也未抽取/晋升记忆或改变预算。

### WS-27 回写

本轮任务评论回写：#54 边界原文已核验；pytest 初次收集失败 exit 1，修正 `pythonpath=.` 后 4/4 通过；WS-36 故障脚本 exit 0 覆盖超时/异常/空结果、失败无历史及凭据标记保护；空结果修复归属 WS-36；当前哈希清单是快照而非历史 diff；本轮未改代码、未重启、未重跑真实推理。供 WS-37 后整体验收/G3 裁决。
