# WS-30 测试记录：持久运行与真实问答

## 写入边界

本任务新增 `.specs/integration-30-TEST.md` 与 `tests/e2e/` 下的浏览器验收代码；不改动 `backend/`、前端实现文件或依赖清单。若发现实现缺陷，记录并交回对应开发任务修复，测试侧只调整自身测试脚本。

## 本次测试范围声明

| 轮次 | 状态 | 范围 | 跳过理由 |
|---|---|---|---|
| 第 1 轮 · 功能 | ✅ 必跑 | 处理中、角色分析、汇总答案、历史、失败反馈；API 双角色非空及历史可查 | — |
| 第 2 轮 · 性能 | ⚠️ 部分 | 记录真实问答端到端耗时，核验 600 秒等待上限；不做并发/负载基准 | 本任务聚焦真实单次问答，无性能预算或既有基线材料 |
| 第 3 轮 · 安全 | ⚠️ 部分 | 检查错误反馈不暴露凭据/内部异常，验证空白问题失败；依赖与 SAST 状态待交接材料 | 未配置专用扫描工具，无扫描证据 |
| 第 4 轮 · 兼容 | ⚠️ 部分 | 已安装 Chrome 的真实页面交互；其他浏览器/移动端待后续验证 | 托管验收环境仅提供 Chrome 可执行文件 |
| 第 5 轮 · 可观测 | ⚠️ 部分 | `/api/health`、运行阶段输出、失败状态及历史结果 | 无指标/告警端点或运行日志采集接口约定 |

## 功能用例与验收映射

| 用例 | 验证点 | 执行证据 |
|---|---|---|
| API-01 | `/api/health` 返回 200/status=ok | 待运行 |
| API-02 | 实际 `/api/ask` 返回至少两个不同角色、非空分析及非空 answer | 待运行；真实平台推理，禁止 mock |
| API-03 | 成功记录可由 `/api/history` 查到 | 待运行 |
| UI-01 | Chrome 页面提交问题，显示处理中、角色分析及最终答案 | 待运行 |
| UI-02 | 历史列表/详情可显示本次结果 | 待运行 |
| UI-03 | 无效/失败请求给出可见反馈并可重试 | 待运行 |

## 执行环境与结果

- 测试时间：2026-12-10 03:00–03:16 CST（2026-12-09 19:00–19:16 UTC）
- 托管服务：前端 `http://127.0.0.1:4207`，后端 `http://127.0.0.1:8207`
- `project_runtime start`：成功；`project_runtime probe`：`frontend=200, health=200`
- 浏览器：系统安装的 Chrome；脚本使用项目内 `tests/.browser-profile` 独立 profile，仅访问 loopback。
- Python：`D:\ai\agentflow\backend\data\toolchains\python\python.exe`

### API 实际问答

- 命令：`python.exe tests/e2e/real-api.py`
- 问题：`请给出三种适合初学者的家庭绿植，并说明各自养护要点。`
- 结果：角色 `analyst`、`critic` 分别返回 316、315 字符分析；汇总答案 332 字符；记录 id `bf95f0e7-6706-44be-8443-9493acd87859` 可由 `/api/history` 查到。
- 问答耗时：45.2 秒；测试退出码：0。
- 实际输出：`[result] PASS: health, live dual-role analysis, non-empty synthesis and history; history_items=1`

### Chrome 真实页面

- 命令：`node tests/e2e/real-browser.mjs`（使用真实 Chrome 可执行文件，浏览器内推理等待上限 600 秒）
- 不同问题：`用三条具体建议说明如何让一次远程团队会议更高效。`
- 结果：真实 API 返回成功；两个角色分析均非空（最终通过运行各 2 个视角，分析文本分别非空）；汇总答案非空（257 字符）；处理中状态可见；历史列表可选择；模拟 HTTP 502 故障时错误提示及重试按钮可见。
- 测试退出码：0。
- 实际输出：`[result] PASS: live inference, pending state, 2 role analyses, final answer, history and failure feedback`
- 修正记录：第一次脚本将预期的 502 和未提供的 favicon 404 当作控制台异常；第二次暴露同一问题产生重复历史时 locator 不唯一。脚本现忽略这两个预期状态码并明确选择一条匹配历史，最终完整重跑通过。

### 五轮结果与未覆盖项

| 轮次 | 实际结论 |
|---|---|
| 功能 | API 双角色/答案/历史及 Chrome 页面处理中/双角色/答案/历史/失败反馈均通过。 |
| 性能 | 两次真实问答分别耗时 45.2 秒和约 42 秒；无并发基线或响应预算，不能据此判定负载性能。 |
| 安全 | UI 失败提示来自合成 502 响应并确认重试入口；未执行依赖漏洞复核、SAST 或完整 OWASP 测试。前端安装摘要报告 2 个 npm audit 漏洞（1 moderate、1 high），需安全负责人评估。 |
| 兼容 | 只在本机 Chrome 验证；Firefox、Safari、移动端未测。 |
| 可观测 | `/api/health` 返回 200/status=ok，进度日志及历史可核验；无指标、告警或长期日志检查。 |

未覆盖项不标记为通过。当前五轮测试结果支持集成验收，但不能替代性能、安全及多浏览器专项门禁。

## 回归用例登记

- WS-30 API：真实双角色分析、独立汇总、历史写入与读取。
- WS-30 浏览器：真实前端提交、处理中、分析与汇总展示、历史访问和失败反馈。

## 本轮复验（2026-12-09 19:29–19:31 UTC / 2026-12-10 03:29–03:31 CST）

- 托管服务重新启动：`project_runtime start` 返回 backend/frontend `running=true`；`project_runtime probe` 返回 `frontend=200, health=200`。
- API 命令 `D:\ai\agentflow\backend\data\toolchains\python\python.exe tests/e2e/real-api.py`，退出码 `0`。阶段输出依次为 `[1/3] GET /api/health`、`[2/3] POST /api/ask using hosted real inference; request timeout=600s`、`[3/3] GET /api/history and locate created record`。实际问题仍为“请给出三种适合初学者的家庭绿植，并说明各自养护要点。”；返回 `analyst`/`critic` 分析各 229/262 字符、汇总答案 305 字符，耗时 39.9 秒，记录 `55bfc02a-774a-4839-b7f7-47074ebd3989` 在历史中可查；最终输出 `PASS`，`history_items=1`。
- Chrome 命令 `node tests/e2e/real-browser.mjs`，退出码 `0`。真实问题为“用三条具体建议说明如何让一次远程团队会议更高效。”；页面收到两个非空角色分析和 287 字符答案，处理中状态可见；历史选择、合成 502 失败提示与重试按钮均通过。最终输出 `PASS: live inference, pending state, 2 role analyses, final answer, history and failure feedback`。
- 两项命令运行期间均持续轮询至真实退出码。脚本和托管日志位于本项目 `tests/e2e/`、`.platform-backend.log` 与 `.platform-frontend.log`。

## 自动化材料

- `tests/e2e/real-api.py`：真实 HTTP 推理与历史断言，无 mock/预置答案。
- `tests/e2e/real-browser.mjs`：真实 Chrome 页面流程；故障反馈步骤仅将 `/api/ask` 响应置为 502，不替代成功问答。
