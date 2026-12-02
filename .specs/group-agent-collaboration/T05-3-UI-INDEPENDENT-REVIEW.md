# T05-3 群工作 UI 独立复核

结论：本批只读工作卡、来源定位专项通过。审阅者 `group_gate_review` 为一位独立审阅者；没有修改产品源码，只编写验证脚本、证据和本报告。

复审发现并由实施者修复三个问题：工作标签后台误标消息已读；切换工作标签丢失普通未发送草稿；来源历史加载后自动贴底覆盖定位。最后一项取得 Chromium RED，修复后同场景 GREEN，源消息 20 在初始最新消息 111–160 之外，自动补两页历史后真正位于 390px 可视区。旧 RED 保留于 `evidence/T05-3-ui-source-red-*`。

## 隔离浏览器夹具

`evidence/T05-3-ui-browser.mjs`：6/6 通过，pageerror 为零；包含等待模型/等待附件卡、390px 无横向溢出、工作标签收到消息不标已读、切换保留草稿、来源历史补页及视口定位。桌面和手机截图均已人工检查。

- [结果](evidence/T05-3-ui-result.json)
- [桌面](evidence/T05-3-ui-desktop.png)
- [手机](evidence/T05-3-ui-mobile.png)
- [历史来源定位](evidence/T05-3-ui-source-mobile.png)

## 真实后端和浏览器闭环

复用原隔离启动器机制，新建随机 MySQL schema `af_test_1802950_cfa588e7b5`，真实 FastAPI `http://127.0.0.1:58095`、Vite/React `http://127.0.0.1:34183`、Redis `127.0.0.1:44289`。不拦截 API，不使用模型凭据，不访问生产库。验证后隔离服务停止，随机 schema 已删除。

真实浏览器 4/4 检查通过：

1. Alice 经真实 API 创建自己拥有的 Codex Agent；经页面建群、邀请 Bob/Agent、授予群调用。
2. 结构化仅 @Bob 消息不创建工作记录。
3. 结构化 @Agent 消息自动创建一个来源匹配的 `awaiting_runtime` 请求，节点原因为 `model_connection_required`；全程未手工 POST `/requests`。
4. 工作标签真实呈现等待模型及原因，桌面/390px 截图可见，点击原消息返回真实来源。

- [真实结果](evidence/T05-3-real-e2e-result.json)
- [隔离环境与清理](evidence/T05-3-real-e2e-environment.json)
- [真实桌面](evidence/T05-3-real-e2e-work-desktop.png)
- [真实手机](evidence/T05-3-real-e2e-work-mobile.png)
- [启动脚本](evidence/T05-3-real-e2e-runner.py)
- [浏览器脚本](evidence/T05-3-real-e2e-browser.cjs)

边界：本次没有模型执行、ASR/附件解析、人工认领、改派、取消或交付验收测试。来源定位保留现有最多 20 页上限；更早来源和工作列表翻页属于后续范围。未重跑附件长链路或实施者已完成的 Vitest/typecheck/build。
