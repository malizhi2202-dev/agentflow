# WS-36 当前版本复验记录

日期：2026-12-10（Asia/Shanghai）

## 来源核对

| 来源 | ID / 路径 | 用途与可读性 |
|---|---|---|
| WS-27 评论 | #70，原文已由 `get_comment_source_context(task_id=27, comment_id=70)` 读取 | 了解此前回归和证据限制；其中历史 Chrome 结果只作背景，不计入本轮通过。 |
| WS-27 评论 | #71，同上 comment_id=71 | 了解前端改动、审计风险与无 Git 基线限制。 |
| WS-27 评论 | #72，同上 comment_id=72 | 确认 pytest 缺失、后端异常分支未运行的待验项。 |
| 前端摘要 | `.specs/frontend-29-SUMMARY.md` | 已读取；页面交互/API 契约、依赖审计发现及既有证据限制。 |
| 后端摘要 | `.specs/backend-28-SUMMARY.md` | 已读取；推理异常映射、历史写入和既有测试缺口。 |
| 项目知识 | `list_knowledge(project_id=7, query="frontend-29 backend-28 当前代码复验 Chrome 异常路径")` | 平台返回“结果超过 20 KB，已拒绝返回”；本轮无法核验 retrieved_context/source_manifest，不能引用其正文。 |
| 项目记忆 | `search_project_memory(project_id=7, query="Chrome 当前版回归 后端异常路径 WS-27 评论 70 71 72", limit=10)` | 可见候选记忆 179、178、175、168、165、132、181、180、171、164；全部 `status=confounded`、`use_policy=reference_only_verify_source`，仅作核对线索，不视作批准规则。manifest 给出 conversation 20、run 47/48 及 lineage 哈希；未验证完整派生链。 |

## 当前运行证据

- `project_runtime(action=probe, project_id=7)`：`{"frontend":200,"health":200}`，托管地址 `http://127.0.0.1:4207`、`http://127.0.0.1:8207`。
- 缺陷修复：`backend/main.py` 的 `_infer` 现在对异步推理返回再次校验非空并去除首尾空白。此前本地运行时注入空白 `_infer` 得到 HTTP 200，且写入含空白分析及答案的历史；修复后空结果被映射为 502，历史不写入。
- 构建：`npm run build`（`frontend/`）exit 0；Vite 5.4.21，JS 147.54 kB / gzip 48.07 kB，CSS 6.04 kB / gzip 2.03 kB。
- 重启：`project_runtime(action=start, project_id=7, backend_module="backend.main:app")` 返回 backend/frontend running，PID 42212/43048；重启后 probe 两项均 200。
- 当前版 Chrome 浏览器：`node tests/e2e/real-browser.mjs` exit 0，使用项目专用配置 `tests/.browser-profile` 和安装版 Chrome（非用户配置），仅访问 loopback。实测真实问答 pending、成功结果（2 个非空角色分析，汇总 267 字符）、历史选择、模拟 502 失败反馈/重试入口和控制台/页面错误检查；通过。此测试覆盖的失败反馈为浏览器路由合成 502，不代表真实模型故障。
- 独立真实 API：`D:\ai\agentflow\backend\data\toolchains\python\python.exe tests/e2e/real-api.py` exit 0；真实平台推理耗时 45.0 秒，HTTP 200，角色 `analyst`/`critic` 分析各 305/321 字符，answer 316 字符，history_items=2；record ID `6afa1140-fe5e-4e80-98e2-e51b189fc7df`。
- 后端异常分支：`D:\ai\agentflow\backend\data\toolchains\python\python.exe tests/e2e/backend-fault-paths.py` exit 0。TestClient 对本地应用注入超时、异常和空上游结果，不调用真实模型；分别得到 504/502/502，耗时 0.014/0.003/0 秒，均未写历史且响应不含测试凭据标记。注意这证明路由异常映射和无泄漏，不证明真实网络超时 600 秒后端到端行为。
- 编译：`python.exe -m py_compile backend/main.py tests/e2e/backend-fault-paths.py` exit 0。
- pytest 仍未安装；本轮未运行 `pytest`，没有声称 pytest 测试通过。前述专用故障路径脚本是项目内可执行替代验证，未替代其余 pytest 用例。

## 范围和限制

- 本轮覆盖 Chrome 当前安装版本，不覆盖 Firefox、Safari、移动端、负载/并发、性能基准或专用静态安全扫描。npm 依赖审计风险及修复前摘要限制仍以 WS-34 摘要为准。
- 回归失败 UI 使用合成 502；没有对生产推理端点人为制造故障。凭据保护验证使用测试标记并检查错误响应无标记，未读取或打印真实平台 token。
- 当前工具可见托管服务状态、HTTP 结果、终端耗时及记录 ID；本轮没有取得 Agent/模型调用明细、Token 用量、完整原始会话或可核验完整记忆派生 lineage，因此这些平台追溯项仍不可见/未证实。
- Git 工作树没有可归因的历史基线（摘要已记录相关限制）；本轮仅报告可实际检查的代码修复，不伪造提交或 Git diff 证据。
