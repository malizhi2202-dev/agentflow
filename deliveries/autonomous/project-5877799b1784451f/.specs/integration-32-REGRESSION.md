# WS-32 交付后回归记录

## 来源核验

- 项目记忆检索：按要求调用 `search_project_memory(project_id=7, query="WS-30 真实问答 测试 历史", limit=10)`；返回 `memories: []`，且未返回 `source_manifest`。因此本记录不引用已批准记忆，也不声称有记忆来源。
- WS-30 资料：读取项目文件 `.specs/integration-30-TEST.md`。该文档记录 WS-30 与复验的 API/Chrome 验收证据；用于确定同一问答链路与 UI 验收点，并区分本次重跑和历史引用。任务描述所列平台 document_id 67 / chunk 87 未能通过当前工具独立核实。
- 评论 #63：分别对任务 #32 和 #30 调用 `get_comment_source_context`，均返回“资源不存在或当前用户无权操作”。评论 source_id 63 未能核验，故未将其内容作为证据引用。
- 本地工作区没有资料目录项或单独的 `source_manifest`。可核验文档名为 `.specs/integration-30-TEST.md`，其平台 source_id 在本轮无法取得。

## 本轮回归（2026-12-10 03:36 CST / 2026-12-09 19:36 UTC）

- 托管服务：`project_runtime status` 显示 backend/frontend `running=true`；`project_runtime probe` 返回 `frontend=200, health=200`。地址：前端 `http://127.0.0.1:4207`，后端 `http://127.0.0.1:8207`。
- `GET /api/health`：本轮真实请求成功，HTTP 客户端无错误，body `{"status":"ok"}`。
- `GET /api/history`：本轮测试脚本在问答后读取成功，包含本轮新记录；请求前独立读取也成功，已有记录 2 条。
- 真实 `POST /api/ask`：使用项目脚本 `tests/e2e/real-api.py`，调用托管推理，无 mock。问题：“请给出三种适合初学者的家庭绿植，并说明各自养护要点。”角色 `analyst` 与 `critic` 的 analysis 字符数分别为 269、327，均非空；answer 309 字符，非空；耗时 39.8 秒；响应记录 ID `a8ec7c8c-f87f-4165-b17c-53fdf5630af3`；history_items=3 且脚本定位新记录成功；命令退出码 0，输出 `[result] PASS: health, live dual-role analysis, non-empty synthesis and history`。
- 页面处理中、失败反馈/重试与历史选择：本任务未重跑浏览器。引用 `.specs/integration-30-TEST.md` 的 WS-30 本轮复验记录：真实 Chrome 页面完成处理状态、双角色分析、答案展示、历史选择，以及合成 502 下错误提示和重试入口，退出码 0。该证据属于 WS-30 历史验收，不视为本轮 UI 实测。

## 未覆盖与限制

- 并发/负载、安全扫描及 Firefox/Safari/移动端兼容仍未覆盖，沿用 WS-30 的范围限制；未据单次响应推断性能结论。
- 评论 #63 与平台 document/chunk/source ID 的追溯因当前读取接口返回无权限/不存在，尚未核实；已如实记录，未伪造引用。
