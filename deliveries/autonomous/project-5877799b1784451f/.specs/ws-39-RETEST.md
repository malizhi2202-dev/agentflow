# WS-39 集成复验｜Vite 8 托管构建与真实双角色问答

日期：2026-12-10（Asia/Shanghai）
项目：7｜协作问答·全流程自主验收·1210

## 本轮实测结果

- 构建：`npm ls vite @vitejs/plugin-react --depth=0` 显示 Vite 8.4.2、`@vitejs/plugin-react` 6.3.1。重新执行 `npm run build`，exit 0；日志明确 `vite v8.4.2`。产物：JS 146.18 kB（gzip 48.03 kB），CSS 5.98 kB（gzip 2.01 kB），HTML 0.41 kB（gzip 0.31 kB）。
- 浏览器依赖修复：首次运行 `node tests/e2e/real-browser.mjs` 因脚本引用的 `frontend/node_modules/playwright/index.mjs` 缺失而 exit 1。安装 Playwright 为前端开发依赖（`npm install --save-dev playwright --cache ..\.npm-cache`，exit 0，审计 0 vulnerabilities），未下载 bundled Chromium；脚本使用已安装 Chrome 和项目内独立配置。
- 托管：`project_runtime(start, backend_module="backend.main:app")` 返回 backend/frontend running（PID 34944/28792）；随后 `probe` 返回 `{"frontend":200,"health":200}`。复验结束时 `status` 显示两服务仍 running。地址：前端 http://127.0.0.1:4207，后端 http://127.0.0.1:8207。
- 浏览器：`node tests/e2e/real-browser.mjs` exit 0。仅访问 loopback，使用 `tests/.browser-profile`。依次通过页面加载、真实问答 pending 状态、平台推理成功、2 个非空角色分析、非空综合答案（314 字符）、历史选择、合成 HTTP 502 失败提示与重试按钮、浏览器错误检查。原始进度/结果见该命令 stdout；失败提示由路由合成 502 验证，不等同于模型服务真实故障注入。
- 独立终端真实问答：`D:\ai\agentflow\backend\data\toolchains\python\python.exe tests/e2e/real-api.py` exit 0。问题“请给出三种适合初学者的家庭绿植，并说明各自养护要点。”；真实平台推理耗时 37.8 秒，HTTP 成功；角色 analyst/critic 分析分别 281/280 字符，综合答案 349 字符；record ID `96264925-c03c-46be-9ced-fd07c6563979`。随后 GET `/api/history` 找到相同 ID 与问题，history_items=1。
- 后端单元测试：`python.exe -m pytest -q -o pythonpath=. backend/tests/test_main.py` exit 0，4 passed in 0.27s。直接 pytest 初次因 Windows pytest 导入根路径问题收集失败；补 `-o pythonpath=.` 后通过。
- 后端异常路径：`python.exe tests/e2e/backend-fault-paths.py` exit 0；超时→504、异常→502、空结果→502；各失败均不写历史且无凭据泄露。
- 依赖审计：在 frontend 执行 `npm audit` 与 `npm audit --omit=dev`，均 exit 0、0 vulnerabilities。本轮安装 Playwright 后重新运行审计。

## 证据性质与覆盖边界

以上构建、托管启动/probe/status、Chrome、真实 API、pytest、故障脚本及 npm audit 均为 WS-39 本轮重跑，不借用旧 WS-36 结果。参考 `.specs/frontend-29-SUMMARY.md` 中 WS-37 依赖审计与迁移记录、`.specs/backend-28-SUMMARY.md` 中后端契约/测试说明，以及 `.specs/ws-36-RETEST.md` 作为历史版本对照；旧 Chrome/API 结果未计为本轮证据。其他可引用报告：`.specs/integration-30-TEST.md`、`.specs/integration-31-DELIVERY.md`、`.specs/integration-32-REGRESSION.md`。

- 本任务未覆盖 Firefox/Safari、压力/负载基准、生产规模下并发与持久化；历史目前按后端内存保存，服务重启后的留存不在本轮验证范围。
- 未查看/输出推理 Token 或 Authorization 值；平台令牌由托管环境注入，本轮仅验证通过真实推理请求可用。
- `list_knowledge(project_id=7, query="WS-37 38 39 Vite 8.4.2 dependency audit real browser test report pytest fault paths")` 本轮返回 sources=[]；之前定向检索实际给出旧 WS-36/前端摘要摘录和 source_manifest，不代表自动归档当前 WS-39 报告。
- `search_project_memory(project_id=7, query="WS-39 current Vite 8 Chrome real inference history runtime acceptance")` 返回候选记忆 ID 132，来源 run:44，状态 `confounded`、策略 `reference_only_verify_source`；该候选只描述前端 `/api` 代理，未作为已批准事实，也与本轮新证据无关。当前 WS-39 会话的原始会话保存、记忆派生链及其进入项目资料索引的状态无法从本轮可见结果确认，故不宣称已验证。

## 结论

当前 Vite 8.4.2 构建已重新部署并通过托管 Chrome 与真实平台推理双角色问答验证；辅助后端测试和依赖审计通过。未覆盖项及平台记忆/资料索引可见性如上。建议 WS-39 进入 `in_review`。
