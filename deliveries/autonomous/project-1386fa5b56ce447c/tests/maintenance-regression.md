# Task 45 · 交付后回归记录

日期：2026-12-10（Asia/Shanghai）  
范围：对任务 43 已验收的项目 8 托管问答进行一次小型交付后回归，并核对项目资料、记忆来源及运行追溯。所有 HTTP / 浏览器访问均指向本项目 loopback 托管地址。

## 1. 前置回执与核源资料

- AgentFlow `get_task(43)` 回执为 `done`，执行记录 `budget-98-c4bb8f7445644d92b4c1b2b7b4ec7954`（run 99）为 succeeded。回执引用了 API 测试输出（9 passed）、前端构建输出、真实推理输出、Chrome 浏览器 E2E 输出、持久托管 probe（前端和健康均 HTTP 200）、基线及 `TEST.md` / `TASK-43-SUMMARY.md`。该成功执行的追溯链显示实际执行 Agent 为 3；任务的名义负责人和实际执行者不同，按回执如实记录。
- `project_runtime(info)` 给出的持久服务端口为后端 8208、前端 4208。本轮前后 probe 都得到 `frontend=200, health=200`。健康路径返回健康状态，不触发推理。
- 实际调用 `list_knowledge(project_id=8)` 检索了需求、接口、部署和验收资料，并按返回的来源片段用于以下检查：
  - 项目元数据来源 `source_id=8` 中的项目要求：问答必须调用至少两个不同分析角色并独立汇总，禁止 mock 或预置答案。用于设定本轮问答断言。
  - `DESIGN.md`，知识来源 `source_id=165`、文档 `document_id=102`：`POST /api/ask` 的问题需 trim 后为 1–4000 字符；成功响应包含 `question`、角色 `agents[].role/analysis` 与 `answer`；两个角色分析应非空且角色不同；健康端点不调用推理。用于核对接口行为和解释健康检查边界。
  - `run 96` / Task 43 验收资料，知识来源 `source_id=170`、文档 `document_id=107`：要求持久启动 `backend.main:app`、probe 前端和健康、用隔离 Chrome 做真实问答，并检查至少两个 `agents.analysis` 与非空 `answer`。用于复用本项目既有 E2E 验收路径及核对本次托管环境。
  - 本次再次检索返回 `run 78` 来源 `source_id=172`、文档 `document_id=109`，以及 `run 96` 来源 `source_id=170`、文档 `document_id=107`。前者用于核对 Task 45 的回归范围与追溯要求，后者用于复核 Task 43 的托管问答验收路径；来源均来自本轮 `list_knowledge` 的 `source_manifest` 与 `retrieved_context`。

## 2. 真实回归执行

按顺序运行，避免浏览器问答与终端问答同时争用服务。使用现存项目脚本，没有改写测试代码：

1. `tests/browser_e2e.py`：通过项目内独立 Chrome profile `tests/.browser-profile-e2e` 启动已安装的 Chrome 158.0.8127.108，仅访问 `http://127.0.0.1:4208`。脚本真实提交问题，等待最多 600 秒，并检查角色不同、至少两份非空分析、非空综合答案以及刷新后的记录回看。
2. `tests/real_api_check.py`：向本项目托管 API 提交另一条真实问答，检查至少两个角色、非空分析和非空答案。
3. 再次调用 `project_runtime(probe)`：前端及健康仍为 HTTP 200。

浏览器命令真实退出码为 0，输出阶段记录：

```text
E2E stage 1/5: launch isolated Chrome
E2E stage 2/5: opened http://127.0.0.1:4208 in Chrome Chrome/158.0.8127.108
E2E stage 3/5: submitted real question; waiting up to 600 seconds
E2E stage 4/5: answer rendered; roles=[two distinct roles]; non-empty analyses=2
E2E stage 5/5: reload and history revisit passed
BROWSER_E2E_PASS
Exit code 0
```

浏览器输出另有 `websocket-client` context-manager deprecation warning，不影响断言或退出码。Windows 当前终端代码页使中文问题和角色名在控制台显示为乱码；脚本对角色唯一性、分析非空、答案非空和历史回看均实际断言通过，因此记录可确认数量与断言结果，乱码文本不作为角色名称证据。

真实 API 脚本退出码为 0，输出摘要：

```json
{
  "status": "PASS",
  "roles": ["two distinct roles"],
  "analysis_lengths": [989, 1305],
  "answer_length": 704
}
```

控制台对中文问题及角色名同样有代码页乱码；上述长度和脚本断言为实际输出。两次实际推理均通过托管服务完成，没有使用 mock 或预置答案。

## 3. 记忆来源与批准状态

- 实际调用 `search_project_memory(project_id=8, query="418", limit=10)`，没有返回记忆 418（无可检索记忆结果）。对本轮问答、浏览器及 Task 43 相关主题的记忆检索返回了若干候选记忆，均标为 `confounded` / `reference_only_verify_source`，因此没有将其当作已批准事实。
- 按任务给出的线索调用 `inspect_project_evidence(project_id=8, view="memory", source_id=418)`。记录 418 的实际状态为 `L2 / confounded`，上游有 12 个 L1 项；`source_run_id` 和 `source_conversation_id` 均为 `null`，下游为空。它没有可定位的原始会话或运行，也没有批准状态，故仅作为待核源候选，不用于支持本次验收结论。没有手工创建或提升记忆。

## 4. 任务链、调度及运行用量

- Task 43 最新成功链：trace `753d074593215e398a958a0ebcdf64ba`，run `budget-98-c4bb8f7445644d92b4c1b2b7b4ec7954`。实际用量记录为模型 `gpt-6-luna`，prompt 151,230 tokens、completion 1,695 tokens、total 152,925 tokens；执行耗时 215,520 ms。另有实际 `waiting_for_executor` 队列等待 562,000 ms，随后 `task_admitted` 状态为 `ok`。这些用量仅归属于该 Task 43 成功运行。
- Task 45 Agent 5 执行 `task-45-20261210060322260272`（conversation 48）已完成；`inspect_project_evidence(view="task_chain", task_id=45)` 返回的实际执行用量为模型 `gpt-6-luna`，prompt 633,026 tokens、completion 4,827 tokens、total 637,853 tokens，执行耗时 498,576 ms，状态 `ok`。其调度记录为 `task_admitted=ok`，实际 `waiting_for_executor` 11,563,000 ms。现有证据没有提供更细的文件、变量或资源键级互斥锁明细，因此具体锁粒度及冲突键保持未知，不作推断。
- 后续总控续跑 `leader-comment-107-3`（Agent 3，span 2430）在本次核验时仍为 `running`，`duration_ms=0`、usage 为 `null`；该续跑自身的 Token 和最终耗时未知。它不覆盖上面 Agent 5 已完成执行的实际用量。组合 trace 中其他路由/群聊节点和项目级累计遥测均不归属给这两次具体执行，本报告不作归属或填零。该续跑队列等待为 27,000 ms，准入状态 `ok`。

## 5. 结果

本轮托管健康、前端、隔离浏览器真实问答、真实 API 问答均通过；浏览器和 API 各自验证了至少两种不同角色的非空分析及非空综合答案。资料用于检查的具体契约已在上文标明。记忆 418 仍为来源不可定位的候选，不作为批准证据。Agent 5 已完成 Task 45 执行的用量与耗时已由 trace 核实；当前总控续跑用量/耗时及更细互斥粒度仍未知，已交总控复核归档。

# Task 46 · 自动沉淀召回与回归核源补验

日期：2026-12-10（Asia/Shanghai）  
项目：8 · 协作问答分析·分发互斥验收·1210  
范围：接续 Task 45，仅复核记忆来源、需求/测试资料召回及既有 Task 43 浏览器/API 回归证据；不重跑浏览器/API。

## 1. 记忆检索与派生链核验

- 已调用 `search_project_memory(project_id=8, query="自动沉淀召回、Task 43、418")`。结果包含近期任务记忆（如 658、616、611、599、650、646），均标记为待核验/混杂来源；检索未发现可用于批准本轮结论的已批准记忆。
- 已调用 `inspect_project_evidence(view="memory", source_id=418)`。418 的等级为 L2、状态为 `confounded`；其直接来源为空，平台列出的上游候选包括 397/398/399。故 418 仍是**未批准候选**，本报告不将其当作已批准事实或晋升记忆。
- 分别检查 397、398、399 后，三条均为 L1 `confounded`，真实来源引用均指向 `conversation:25`，其下游包含 418。随后读取会话 25 原始消息 184、186：
  - 消息 184（需求原文）要求 FastAPI 的 `POST /api/ask` 至少调用两个不同角色进行独立真实 inference，再执行独立汇总。
  - 消息 186（执行原文）进一步明确：两次角色调用相互独立，成功后再作第三次汇总；真实推理需在 Task 43 托管凭据环境验收，本任务本身未调用真实推理。
- 这两条原文与既有 API/浏览器实测要求一致；它们支持本轮回归核对，但因 418 仍为 `confounded`，不构成记忆批准依据。

## 2. 知识召回及实际用途

本轮定向调用 `list_knowledge(project_id=8, query="REQUIREMENTS.md 实际项目需求 验收条件 AC tests/test_api.py tests/browser_e2e.py maintenance regression")`。返回的 `source_manifest`：

- `project_metadata`, source 8, SHA-256 `b38343e064e40ee3cb72c24728594ba7b165688d0898fa222c35760ff3c5da21`；召回项目需求片段“后端真实调用至少两个不同分析角色，再执行独立汇总；禁止预置答案或 mock 模型”。用途：确定回归判定要求。它是项目元数据，不是 `REQUIREMENTS.md` 文件来源。
- `memory_space_document_chunk`, source 175 / document 112, SHA-256 `866467b9c697279414b23e9cca8af8faa759ef1a7a85a998f8a4c712922d60dc`；返回实际文件 `tests/maintenance-regression.md` 的既有内容，含 Task 45 的托管服务、API、浏览器回归记录。用途：定位可复用的既有证据及其限制。
- `memory_space_document_chunk`, source 166 / document 103, SHA-256 `419de2acffbe677ae27a74d62f7c57e2d923c59be67683776d62c02f753947de`；返回实际归档文档 `run-80.md` 片段，明确记录项目内 `tests/test_api.py`、`tests/browser_e2e.py` 和 Task 43 真实验收范围。用途：确认可追溯的测试文件与原验收范围。
- 前序定向检索还召回了实际 `tests/TEST.md` 文档片段（manifest source 179/document 114 与 178/document 113），含五轮测试范围和测试报告正文。用途：核对测试门声明及既有回归结论。

召回结果的 `sources` 数组为空，实际内容通过 `retrieved_context` 与上述 manifest 返回。项目需求仅以 `project_metadata` 被发现，未召回到 `REQUIREMENTS.md` 的文件级来源；`tests/test_api.py` 与 `tests/browser_e2e.py` 也未以文件内容/文件级 source manifest 返回。之前已扩大查询并在本轮再次精确查询，仍未得到这些文件级来源。平台 overview 显示项目记忆提取预算已达当日 200/200 上限且处于暂停状态；目前无权限在本任务内改索引状态。具体缺口是项目需求文件与测试源码尚无可证实的自动文件召回来源。请总控继续跟进自动索引/异步沉淀恢复，并在索引恢复后复查；不得用元数据或运行摘要代称文件召回。

## 3. 复用既有真实回归证据

未重跑浏览器/API：Task 45 报告记录任务 43 为 done、执行 run 99 succeeded；本轮可读取的原始输出文件为：

- `tests/maintenance-real-api-output.txt`：`status=PASS`，两个不同角色“工程师”“实践者”，分析长度分别 989、1305，综合答案长度 704；Task 45 报告记录 API 自动化 9 passed。
- `tests/maintenance-browser-e2e-output.txt`：阶段输出到 5/5，实际提交问题，确认两个不同角色有非空分析；刷新后问答历史仍可回看；末行为 `BROWSER_E2E_PASS`。使用独立临时 Chrome 配置，访问项目 loopback。
- Task 45 记录托管 probe 的前端与健康 HTTP 200；健康探针不触发推理。

将以上结果与消息 184/186 的要求逐项比对：角色数量与差异满足；两份分析及最终答案非空；存在单独的汇总答案；真实问答在托管环境执行；浏览器覆盖提交、结果展示与刷新后历史。现有材料支持沿用这些验收结果，无需重复昂贵的托管推理。限制：日志摘要能证明角色/内容非空及端到端结果，但本任务未重新取证推理服务端 trace，因此不额外声称已验证本轮每个 inference 请求的时序或平台 token 用量。

## 4. 结果与后续

- 回归核源：通过；原文要求与既有真实 API/浏览器证据对齐。
- 候选 418：仍为未批准的 `confounded` 候选。
- 项目资料召回：部分通过；项目需求以元数据召回，实际维护报告、Task 43 归档和 TEST 文档片段可召回；需求文件与测试源码的文件级召回未证实，已记录给总控推进索引复查。
- 本报告不修改需求、不写入或批准记忆、不编造推理用量，也未重跑浏览器/API。
- 供总控复核 Task 40 / 项目闭环的证据引用：`inspect_project_evidence(project_id=8, view="memory", source_id=418)`；`inspect_project_evidence(project_id=8, view="conversation", source_id=25)`（原始消息 184、186）；`list_knowledge(project_id=8, query="REQUIREMENTS.md 实际项目需求 验收条件 AC tests/test_api.py tests/browser_e2e.py maintenance regression")`；以及本报告和 Task 45 所引 Task 43 run 99 / 两份实际回归输出。

# Task 48 · Task 46 报告修订与失败复核

日期：2026-12-10（Asia/Shanghai）  
范围：只修订本报告；直接核对 Task 46 run 101/102、Task 43 既有真实运行证据、项目资料与测试源码。未修改需求、设计、接口、部署资料或测试源码；未重跑浏览器/API。

## 1. 项目材料与测试源码核验

按工作区实际路径核对 `REQUIREMENTS.md`、`DESIGN.md`、`TASK.md`、`tests/TEST.md`、`tests/test_api.py`、`tests/browser_e2e.py`、`tests/real_api_check.py` 及本报告引用的两份输出日志。接口和部署说明实际写在 `DESIGN.md`、`tests/TEST.md` 与任务归档中；没有找到独立的 API 规格文件或 `DEPLOY.md`，不将静态索引/记忆摘要当作这类文件。

需求/设计对应关系：

| 原文要求 / AC | 实际源码断言或操作 | 可复用的既有运行证据 | 核验结果与边界 |
|---|---|---|---|
| 会话25消息184：`POST /api/ask` 至少两个不同角色独立真实 inference，再独立汇总；禁止 mock/预置答案/读取凭据。AC2/AC3 | `tests/test_api.py::test_ask_uses_two_distinct_role_calls_then_separate_synthesis` 检查请求被 trim、前三次调用顺序为两个不同角色后接独立 synthesis，并断言响应有不同角色及非空分析/答案。该测试用 monkeypatch 验证编排逻辑，**自身不是实时模型证据**。 | `tests/maintenance-real-api-output.txt` 记录托管 API 实问答 PASS、两个不同角色的分析长度989/1305、答案长度704；Task 45 报告记录 Task 43 run 99 succeeded、API 9 passed。浏览器日志也记录真实问答通过。 | 真实 API 与浏览器路径证据可沿用；本轮没有重新观察模型调用 trace，日志不能证明每个请求的时序或本轮 token。API 日志角色名存在终端编码异常，故仅依据可读回执中的角色数量/长度，不以损坏文本证明角色名称。 |
| 消息184及 AC1/AC5：输入校验、健康检查、上游失败不得生成假答案。 | `tests/test_api.py::test_health_does_not_call_inference` 断言健康端点200且不调用 inference；`test_invalid_input_is_422_and_never_calls_inference` 检查缺失、空白、超长和额外字段均422且不调用 inference；`test_upstream_failure_is_propagated_without_synthetic_answer` 检查503/502/504映射及响应不含答案。异常路径在这些 API 单测中通过 monkeypatch 注入。 | Task 45 的托管 probe 记录前端与 `/health` 均200；Task 43/45的真实成功运行覆盖成功路径。 | 健康和成功路径有既有运行回执；上游异常的真实服务故障路径没有本轮实测回执，当前证据仅为可执行源码断言，不把 mock 单测表述成真实上游故障演练。 |
| 消息186：后端实现范围 `backend/**`，共享 API 契约并行；输入校验、超时/上游错误映射、`/health`；真实 inference 延至托管验收。 | 该消息是执行范围/验收来源，不是测试。实际 API 单测覆盖上述响应契约；`tests/real_api_check.py` POST `127.0.0.1:8208/api/ask`，等待最长600秒，断言 HTTP 200、至少两个不同角色、每个分析非空和综合答案非空。 | Task 43 run 99（见 Task 45 记录）及两份输出日志；健康/前端 probe 记录在 Task 45 报告。 | 与原执行消息所说“本任务阶段未实调、托管验收后补”相符。现有输出是 Task 43/45 阶段的后续证据，不回写成消息186当时已完成真实推理。 |
| AC4/AC6：浏览器展示角色分析和综合答案，历史刷新后可回看；托管运行可用。 | `tests/browser_e2e.py` 使用项目独立 profile `tests/.browser-profile-e2e`，在 `127.0.0.1:4208` 输入并提交问题，等待最多600秒，断言答案非空、至少两个不同角色及至少两个非空分析写入历史；刷新后恢复并重新打开历史条目。脚本输出 `BROWSER_E2E_PASS`。失败 UI 未由该成功路径覆盖。 | `tests/maintenance-browser-e2e-output.txt` 记载阶段1–5完成、刷新和历史回看通过、`BROWSER_E2E_PASS`、退出码0；Task 45 报告记录托管 probe 前端及健康200。 | 成功问答/历史路径通过。失败反馈的浏览器可视行为仍缺端到端断言；不影响源码 API 异常契约单测结论。 |

`tests/test_api.py` 中的 mock 限定在确定性 API 合约单测；浏览器脚本和 `real_api_check.py` 请求真实托管服务，不能混为一类证据。源文件的上述断言按当前源码核对；本任务的写入范围仅为本报告，因此沿用先前真实回归日志，不声称本轮重新执行或重新测量。

## 2. 资料召回 manifest 与声明索引边界

本轮实际 `list_knowledge(project_id=8, query="REQUIREMENTS.md 实际项目需求 验收条件 AC tests/test_api.py tests/browser_e2e.py maintenance regression")` 返回的来源清单用于定位项目上下文与报告片段：

- `project_metadata`，source 8，SHA-256 `b38343e064e40ee3cb72c24728594ba7b165688d0898fa222c35760ff3c5da21`：项目需求元数据摘要；不是 `REQUIREMENTS.md` 文件内容来源。
- `memory_space`，source 8，SHA-256 `515239f7686ceafb159ab993f0889c29c59487bcf2e31bdf4ce7ee89fc84b405`：项目空间信息；不是独立测试源码证据。
- 本次 `list_knowledge` 实际返回的 `memory_space_document_chunk`：source 140 / document 89，SHA-256 `cabed56dfaa898ee3fba62116e85fb6137174208bf2ed0a49df7175acd61f762`；source 187 / document 116，SHA-256 `f635f95ab79851514a8478e5d145903283c82fa0234b9c37fb4dad1f4793dabf`。它们用于本轮检索返回的项目空间文档片段；不是 `tests/test_api.py` 或其他源码文件的 source manifest。
- 之前检索中曾返回 `memory_space_document_chunk` source 181 / document 112（SHA-256 `866467b9c697279414b23e9cca8af8faa759ef1a7a85a998f8a4c712922d60dc`）及 source 175 / document 112（同一 SHA）：属既有维护报告文档片段；不作为本次最新检索 manifest，也不是测试源码来源。

本次知识检索 `sources` 数组为空，manifest/正文通过 `retrieved_context` 返回。另有一份标为 **“Static declaration/API index (not an LLM summary)”** 的 `tests/test_api.py` 静态声明索引，只列出测试名/关键词；它不是源码、测试执行结果或 source manifest 文件来源。本节测试方法来自对工作区实际 `.py` 文件的直接读取，不能以该索引替代。需求与测试源码的文件级自动召回仍未证实；没有独立接口/部署文档也仍是文档缺口。已捕获的本地文件哈希不能补足缺失的 source manifest。

两份复用日志的本地 SHA-256：`tests/maintenance-real-api-output.txt` 为 `77BE6801F878ABA9F1F7C8AE73975BB550DDC000F0C29A10FAF7EBE407CFED02`；`tests/maintenance-browser-e2e-output.txt` 为 `9BD3A87D1D5200A106FA3B93739B58B012094EFC19DA55E9325F23821DC665B3`。这只标识当前工作区的证据文件；未以此声称不同运行文件之间相同。由于本任务未改测试或运行日志，复用原报告中的成功结果；未补跑任何测试。

## 3. 候选418的原始来源与批准状态

重新核验平台记忆派生链：候选418为 L2 `confounded`，直接 `source_run_id` / `source_conversation_id` 为空；其 memory lineage ref 指向包含397/398/399的派生链。397、398、399均为 L1 `confounded`，来源引用 `conversation:25`。逐条打开会话25的原始消息184与186后，才能将其作为待核验原文与上述测试断言/运行回执逐项对照。派生关系表明的是候选来源链，不代表记忆内容已批准；项目记忆检索没有发现可据以批准418的条目。因此418继续保持**未批准候选**，没有写入、提升或作为批准记忆引用。

## 4. Task 46运行101/102与本次执行回执

- Task 46成功 run 101：平台实际执行记录 `task-46-20261210093257408389`，Agent 5，conversation 50，状态 success，耗时282,647 ms；模型 `gpt-6-luna`，prompt 350,605、completion 5,185、total 355,790 tokens，cache_read 286,336，cache_write 与 cost 未提供。其执行前等待1,000 ms，随后 admission 为 `ok`。这些数值仅归属于 run 101。
- 总控复核 run 102：CLI 返回 `RuntimeError: Codex app-server 单次协议缓冲超过 1 MB`，因此该次复核失败。到本次可读证据为止，没有找到修复后成功 run 的实际完成回执；是否已有其他渠道完成修复复核仍未知，不能写成已修复/已通过。
- 本任务 run 104（`task-48-20261210095806769624`，trace `995432a6b31f5195b315718136c65d6d`）：评论 #112 记录其当时仍为 `running`，Agent call span 2587、conversation 52，排队等待817,000 ms、准入 `ok`；后续 overview 显示因当日预算上限暂停。未见完成回执或 execution usage，完成时间、最终耗时和 Token 用量均未知。创建/路由工具节点记录的耗时不是本任务模型执行用量，不作替代。消息来源为 conversation 22 / message 323。
- 派发、等待与准入均只按平台返回的事件记录。CLI 写入边界只按已证实的项目共享目录粒度验收；没有文件、变量或更细资源键互斥锁的记录，细粒度仍未知。

## 5. 本次修订结论

- 已按消息184/186的原文补全“原始要求 → 实际源码断言/操作 → 既有真实运行证据 → 检查结果/缺口”映射，补正此前把418描述为无可追溯来源的说法：其候选派生链可追至会话25消息184/186，但候选本身仍无直接 source run/conversation，且仍未批准。
- 可复用 Task 43/45 既有成功 API、浏览器和健康/前端 probe 项；测试源码及真实日志均未由本任务修改，因此没有重复运行。异常上游浏览器路径、实时故障演练和细粒度互斥证据仍缺。
- Task 46 run 101 是已成功的报告运行；run 102 的 CLI 缓冲错误仍未见修复后重放成功的真实回执。Task 48 run 104 后续被预算上限暂停，报告修订总控 run 105（trace `ef59226e2da35183a67976f90770b290`，conversation 53）在最后核验时仍无完成回执，usage 为空；run 105 是本次报告修订调用链，不是 CLI 修复重放。Task 48 完成时间、最终耗时和 Token 用量均未知，交由总控依据后续平台回执复核。本报告不虚构完成状态、运行用量、历史 diff 或评审票据。
- 供总控复核 Task 40 / 项目8闭环：`inspect_project_evidence(project_id=8, view="task_chain", task_id=46)`（run101/102链）；`inspect_project_evidence(project_id=8, view="task_chain", task_id=48)`（本次派发/等待/调用链）；`inspect_project_evidence(project_id=8, view="memory", source_id=418)`；`inspect_project_evidence(project_id=8, view="memory", source_id=397|398|399)`；`inspect_project_evidence(project_id=8, view="conversation", source_id=25)`（消息184、186）；以及上述知识检索和两份本地回归输出。

## 6. 本轮复核回执补正（以本节覆盖第4–5节中过时的运行状态）

在本次继续执行时重新读取了 Task 48 与 Task 46 的平台任务链及总控评论。以下状态按本次可读平台回执更新；此前第4–5节关于 run104/105/当前运行状态的记录保留为历史快照，不再作为最新状态：

- Task 46 run 101 与 run 102 的事实不变：run101成功；总控复核 run102 的 CLI 调用因单次协议缓冲超过 1 MB 失败。当前读取的 Task 46 链仍没有显示 run102 路径修复后的成功重放，因此“CLI 复核已修复并通过”仍未证实。
- 总控评论 #114 报告 run104 与 run105 均成功：run104 耗时469,218 ms、total 579,592 tokens、trace `995432a6b31f5195b315718136c65d6d` / span 2633；run105 耗时565,522 ms、total 662,781 tokens、trace `ef59226e2da35183a67976f90770b290` / span 2661。两者是 Task 48 的执行回执，未证明它们重放或修复了 run102 的 CLI 路径。评论没有给出 cache_write 或 cost，保持未知。
- 最新任务对象读取显示 Task 48 当前运行 `budget-106-f08a551cdc174916877f8be1ef9d036d`（run107）处于 `running`；其最终状态、完成时间、耗时及真实模型用量在本次读取时尚无完成回执，均保持未知。此前 run107 之外的 dispatch/wait/start 事件只能按 task chain 中实际记录引用；不以任务状态推算 token 或完成时间。Task 48 仍未可据此标成完成。
- 最新直接可读的 Task 46 调用链再次确认 run101成功、run102失败；候选来源复核直接读取到 memory 399 为 L1 `confounded`，source 指向 conversation 25，downstream 包含候选418；conversation 25 原文 message 184 已再次读到。message 186、397/398/418 的逐项原文和关系记录见上文此前核验快照，本次没有新的可读回执覆盖它们。候选418仍是未批准状态。
- 本节对第4节中“run104因预算暂停、run105尚无完成回执”的旧状态作废；第5节中把 run105称为仍运行的旧描述也作废。以评论 #114 的104/105成功回执及本段run107尚在运行的最新任务对象为准。评论回执与 task 对象都不改变“run102 CLI 修复重放尚未证实”的结论。

CLI 的写边界仍仅按已证实的项目共享目录粒度描述；未发现可证明更细文件/变量级互斥范围的证据。由于本轮仅修订本报告，代码、测试源码、测试日志未变，沿用已记录的浏览器/API通过项，不重复构建或测试。任务链或评论未提供的计量项继续记为未知。

## Task 48 补验修订（2026-12-10，控制器复核）

本节是对前文运行状态的增量校正；较早记录中“run107仍运行”仅是当时快照，不能代表当前最终回执。此次核验只读取既有证据，没有改业务代码或测试源码，也没有重跑浏览器/API测试；沿用报告前文已经记录的实际浏览器与API通过结果。

### 实际文件、资料索引与断言核对

直接核对的项目资料为 REQUIREMENTS.md、DESIGN.md、TASK.md、tests/TEST.md、tests/test_api.py、tests/browser_e2e.py、tests/real_api_check.py，以及报告前文引用的 tests/maintenance-real-api-output.txt、浏览器输出和API测试输出。需求要求真实多角色问答、两个不同分析角色后独立汇总、真实运行时推理、前端反馈/历史和部署验收。DESIGN.md 给出 FastAPI 与 React/Vite 结构、POST /api/ask、/health、1–4000 字符问题校验、运行时环境变量、错误映射和部署/验收路径；未发现独立 API spec 或独立 DEPLOY.md，本次以设计及 TEST 文档中的接口/部署约定核对，不把缺失文件当作已核验产物。

实际断言对应关系：
- tests/test_api.py：health 返回 200 且不调用推理；问答请求先裁剪输入，再作两次不同角色调用并进行第三次独立汇总；验证角色不同、分析与答案非空；空白/超长/多字段输入返回 422 且不推理；上游错误按 503/502/504 映射，不能返回伪造答案。
- tests/real_api_check.py：向 127.0.0.1:8208/api/ask 发真实请求，断言 HTTP 200、至少两个不同角色、分析非空及综合答案非空。
- tests/browser_e2e.py：在隔离 Chrome 配置和本机前端上实际输入问题，检查结果、两个角色的分析、记录持久化以及刷新后恢复。该脚本未覆盖真实失败 UI 分支。
- 已有运行输出 tests/maintenance-real-api-output.txt 记录实际成功样本：角色分析长度 989/1305，综合答案长度 704；对应浏览器记录含 BROWSER_E2E_PASS。这是已有运行输出，不等同于 tests/TEST.md 中另一轮样本（878/822/957）或 api-test-output-current.txt 的 9 项单测结果。错误映射覆盖来自 mock 合约测试，不证明托管真实模型的故障 UI 已端到端验收。报告未记录模型调用的真实耗时/token，输出长度不能代替计量。

静态知识索引另行核对：对报告路径的 list_knowledge 返回 source_manifest 中 source 214/document 112（hash 866467b9…）及 source 224/document 121（hash c7ac…）；查询“run 101”返回 source 218/document 112（hash 421c…）及 source 224/document 121（hash c7ac…）。该查询的 sources 数组为空；manifest 是记忆空间文档块/静态声明索引，不是本地源码字节、测试执行或部署运行证明。需求、设计和两份测试源码的结论以上述实际路径正文与断言为准；不存在可据此声称源码文件级 source_manifest 的证据。

### 候选 418 来源与要求逐项核对

inspect_project_evidence(view=memory, source_id=418) 将 418 标为 L2 候选/待核验，直接来源字段为空；其来源链指向 397、398、399，再到 conversation 25。conversation 25 的消息 184、186 已直接读取。消息 184 原文要求：FastAPI POST /api/ask 接收 question，至少两个不同角色的独立真实 inference 后再独立汇总；运行时使用 AF_PROJECT_INFERENCE_URL / AF_PROJECT_INFERENCE_TOKEN；禁止 mock、预置答案或读凭据；实现输入校验、超时、上游错误映射及 /health；写范围仅 backend/**；读取设计/需求；与前端共享契约后并行。消息 186 原文记录任务41审查通过、指定 Python 语法解析、TestClient 的 /health 200 与空白/超长/额外字段 422，实际写入 backend/**，并明确真实推理留待任务43托管环境验收。

| 原文要求/记录 | 对应回归断言或核对 | 既有真实运行证据 | 本次结论 |
|---|---|---|---|
| 两个不同角色真实分析，再独立汇总 | 单测检查三次调用及角色差异；real_api_check.py 检查真实响应至少两个不同角色、分析和答案非空 | 任务46 run101 成功回执；报告前文真实 API 输出 989/1305/704 | 合约断言和已有真实成功样本相符；未重跑 |
| 运行时凭据、无 mock/预置答案 | 设计和源码读取运行时环境配置；真实 API 输出是托管端实际请求记录 | run101 成功，但本地日志不含凭据或逐次推理 trace | 未发现源码与设计矛盾；逐次模型调用/凭据注入细节不可从本报告材料独立计量 |
| 输入校验、超时、上游错误、health | 单测覆盖 422、错误映射和 health 不触发推理；真实检查覆盖成功路径 | run101/API成功；错误路径为 mock 合约测试 | 成功路径有运行证据；真实上游失败及失败 UI 未端到端覆盖 |
| backend/** 写入边界、与前端并行 | 按既有任务记录核对目录粒度；未知更细 CLI 写边界不扩大推断 | 项目记录能支持共享目录级互斥保护 | 仅接受已证实的共享目录粒度；不声称 CLI 已证明文件/符号级边界 |

418 及 397/398/399 均保持候选/待核验状态；来源追溯不等同批准，未将其晋升为已批准记忆。

### 派发、运行、调用链和计量回执

- 任务46 的真实 run101：task execution span 2477 为 ok，耗时 282647 ms；dispatch span 2474；queue/wait span 2476 为 1000 ms。真实用量记录 id 1029，模型 gpt-6-luna，prompt 350605、completion 5185、total 355790、cache read 286336；cache write 与 cost 未知。关联运行文档为 document 115 “run 101”。
- 总控 run102 的真实执行 span 2540 为 errored，耗时 156884 ms；错误为 RuntimeError: Codex app-server 单次协议缓冲超过 1 MB，无用量回执。此前后续运行104/105 的成功消息只能证明对应后续运行成功，不能单独证明 run102 已修复并成功重放。控制器评论#114报称 run104/105 成功，并给出 run104 span 2633、469218 ms、579592 tokens，以及 run105 span 2661、565522 ms、662781 tokens；run105 的任务48执行成功记录与 trace ef59226e2da35183a67976f90770b290 已在既有记录中关联。run104 的 trace 与任务链关联未能在本轮预算内再次直接确认，token 数保留为评论所报，不作为独立核实的用量；缓存写入与费用仍未知。
- 本轮新触发 run108（leader-comment-115-3）在最后一次已读取的任务记录中处于 in_progress，执行 span 2774、wait span 2773、dispatch span 2770，未带 usage。工具预算用尽后无法再读取其最终状态；因此 run108 的完成/失败、最终耗时和用量都记为未知。先前 run107 的“仍运行”是被新运行取代的旧快照，不再作为最新回执。
- list_knowledge 中的 run101/run107 文档块是静态索引；运行状态、trace 和用量以上述真实 trace/任务记录为准。缺失调用链、cost、cache write、当前 run108 最终状态均未填零或猜测。

### 结果

本次只修订本报告。既有源码与可验证测试证据未变，沿用此前真实浏览器/API通过项；没有重跑。CLI 写边界按共享目录粒度验收。剩余缺口是：run102 没有已证实的修复后成功重放；run108 最终回执不可读；真实错误 UI 未做 E2E；部分运行计量和更细 CLI 写范围未知。总控可据此复核任务40及项目8闭环。

