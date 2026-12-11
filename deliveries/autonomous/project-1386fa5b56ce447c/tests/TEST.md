# TEST.md — Task 43 五轮测试与集成验收

日期：2026-12-10（Asia/Shanghai）  
依据：`REQUIREMENTS.md`、`DESIGN.md`、`TASK.md`。当前代码快照的 SHA-256 文件清单见 [`baseline-task43.txt`](baseline-task43.txt)。该清单是本次评审基线，不代表历史 Git diff 或审查票据。

## 本次测试范围声明

| 轮次 | 状态 | 范围 | 跳过理由 / 限制 |
|---|---|---|---|
| 第 1 轮 · 功能 | ✅ 必跑 | 全部 6 条 AC：输入/处理中/防重复、推理调用契约、分析与汇总、浏览器历史、无效输入和上游失败、构建托管与真实 E2E | — |
| 第 2 轮 · 性能 | ⚠️ 部分 | 生产构建产物大小与构建耗时；真实 API 和浏览器请求完成 | 未定义性能 SLO；未执行负载压测或采集请求延迟分位数，不能据此判定容量或性能达标 |
| 第 3 轮 · 安全 | ⚠️ 部分 | 输入边界、无效输入不触发推理、上游错误不生成假答案；真实 E2E 只访问 loopback 且使用独立 Chrome profile | 本任务范围限制为 `tests/**`；无正式依赖漏洞扫描、渗透测试或完整 OWASP 验收结果。测试证据不打印推理凭据 |
| 第 4 轮 · 兼容 | ⚠️ 部分 | 已安装 Google Chrome 158.0.8127.108 的真实浏览器端到端 | 未运行 Firefox、Safari 或移动端矩阵；结论仅适用于本次 Chrome 环境 |
| 第 5 轮 · 可观测 | ⚠️ 部分 | `/health` 合约、托管平台前端/健康探针及脚本阶段进度、退出码 | 未验收结构化日志、指标、追踪、告警或生产诊断关联能力 |

## AC 到测试证据映射

| AC | 验收点 | 测试与证据 | 结果 |
|---|---|---|---|
| AC1 | 非空问题提交、处理中、防重复 | `browser_e2e.py` 使用真实 Chrome 输入并提交，等待实际结果；脚本验证按钮启用条件和交互 | 通过；详见浏览器输出阶段 1–4 |
| AC2 | 两种不同角色调用及独立第三次汇总，使用真实平台推理 | `test_api.py::test_ask_uses_two_distinct_role_calls_then_separate_synthesis` 验证调用次序/提示职责；`real_api_check.py` 与 Chrome E2E 实际请求托管后端 | API 合约测试通过；真实调用返回两个不同角色分析和非空 answer。真实日志仅证明至少两个角色及答案，调用阶段由契约测试约束 |
| AC3 | 至少两个非空角色分析及非空答案 | API 合约断言 + 真实 `/api/ask` 检查 + Chrome 页面断言 | 通过；本轮真实输出分析长度为 878、822，答案长度 957 |
| AC4 | 页面显示结果，尝试记录可刷新后回看 | `browser_e2e.py` 检查结果渲染、localStorage 和记载后 reload/revisit | 通过；输出 `reload and history revisit passed` |
| AC5 | 输入错误 422；上游失败不造答案；UI 显示失败并保留历史 | `test_api.py` 覆盖缺失、空白、超长、额外字段，以及 503/502/504；失败响应断言不含 `answer`。完整浏览器真实失败路径没有单独执行 | API 失败契约通过；UI 真实失败可视验收未覆盖 |
| AC6 | 前端 build、健康、持久托管探针、真实 API、浏览器 E2E | 构建日志、当前轮 `project_runtime` start/status/probe 回执、真实 API 日志、Chrome E2E 日志 | 通过；本轮 probe 返回 frontend=200、health=200，真实服务持续运行 |

## 执行证据

以下项目内输出记录来自本轮复核（2026-12-10）；`baseline-task43.txt` 的 SHA-256 清单经逐项复核均匹配（13 项 OK），覆盖当前测试及实现输入文件。未发现基线后应用源文件变化。

- API：`tests/api-test-output-current.txt` — `9 passed in 0.33s`, exit code 0。本轮重跑的 `tests/test_api.py` 覆盖健康、三阶段角色汇总、输入边界和上游错误用例。mock 仅用于隔离错误/契约单测；真实推理由后续集成检查与浏览器操作执行。
- 后端：本轮未单独保存编译命令输出；FastAPI 应用由托管服务启动，且实际后端通过 API 单测、健康探针、真实 `/api/ask` 与浏览器请求验证。
- 前端构建：`tests/frontend-build-output-current.txt` — TypeScript/Vite 构建成功；Vite 8.4.2、2211 modules、377 ms；JS 233.11 kB（gzip 73.99 kB），CSS 9.47 kB（gzip 2.88 kB）。
- 持久服务：本轮 `project_runtime` 回执显示 backend PID 47440、frontend PID 46280，端口 8208/4208；status 显示两者 running。probe 返回前端 HTTP 200、健康 HTTP 200。
- 真实 API：`tests/real-api-output-current.txt` — status PASS，两个不同角色，analysis lengths 878/822，answer length 957。日志中的中文因终端编码显示为乱码，但 JSON 结构和长度值完整，检查脚本以实际响应字段断言。
- 真实浏览器：`tests/browser-e2e-output-current.txt` — Chrome/158.0.8127.108，访问 `http://127.0.0.1:4208`，隔离 profile 中真实提交并等待，渲染两个非空角色分析和答案，reload/revisit 通过，输出 `BROWSER_E2E_PASS`。脚本退出码 0。运行另有 `websockets` API 弃用警告，不影响通过结果。

## 门禁结论

- 功能/API 门：通过（9 项 API 测试通过，真实 API 与成功 UI 路径均通过）。
- 构建/托管门：通过（前端 build 成功；持久服务回执存在；本轮 probe 两项 HTTP 200）。
- 真实问答门：通过（真实推理应答、两个角色分析、独立汇总答案均非空；Chrome 成功提交和刷新回看）。
- 五轮总体：第 1 轮及指定集成 AC 通过；第 2–5 轮按上表部分覆盖，不能扩展为未执行的压力、浏览器矩阵或安全审计结论。
- 代码评审/投票：本测试任务未伪造 G3/G4 历史投票、旧 diff 或提交记录。项目资料声明这是新项目且没有旧 Git/审查票据；实际当前基线见哈希清单。
- 环境/日志限制：真实输出中文在 PowerShell 捕获记录中乱码；依靠机器检查的响应字段、长度、浏览器断言及退出码判定。E2E 的 websocket 弃用警告建议后续更新测试客户端 API，但当前无失败。

## 来源与追溯

项目知识检索未发现已批准记忆；仅有未批准/原始项目文档候选来源，本报告不将其称作已批准记忆。项目自动 trace 中 token 与耗时未知，不填 0。Task 43 本轮 `task_chain` 实际回执含 `task_admitted`、`queue_wait: waiting_for_executor (status=ok)` 与 `agent_call`；没有等待时长或用量数据。资源策略声明测试写入 `tests/**`、实现代码分别位于 `backend/**` 和 `frontend/**`；未取得共享目录锁粒度回执，不推断互斥细节。
