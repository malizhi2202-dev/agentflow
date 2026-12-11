# 自主问答·群聊验证·1209 — 项目规划

## 目标与技术边界
从空工作区交付 React + Vite 前端和 FastAPI 后端。前端通过 `/api` 代理至 `http://127.0.0.1:8205`，Vite 预览使用 4205。后端使用运行时注入的 `AF_PROJECT_INFERENCE_URL` 与 `AF_PROJECT_INFERENCE_TOKEN`，每个角色分别提交真实推理请求，最后再提交一次汇总请求；不得模拟推理。

## API 契约
- `GET /api/health`：返回 `{"status":"ok"}`。
- `POST /api/ask`：请求 `{ "question": string }`；成功返回 `{ "agents": [{"role": string, "analysis": string}, ...], "answer": string }`，至少两个不同角色。所有推理都使用推理端点，汇总提示包含每位角色的实际分析。
- 请求校验、推理配置缺失、网络/HTTP 错误及空答案均转成用户可读的非 2xx JSON 错误。

## 交互状态
1. 初始：问题输入与提交按钮可用。
2. 提交：禁用重复提交并显示处理中状态。
3. 成功：展示各角色分析及汇总答案。
4. 失败：保留问题并展示清楚的错误说明，可再次提交。

## 文件职责
- `backend/main.py`：FastAPI 路由、推理客户端、角色分析与汇总编排、错误映射。
- `backend/__init__.py`：后端包标记。
- `frontend/src/`：React 页面、请求状态与展示组件。
- `frontend/vite.config.js`：React 插件与 `/api` 代理。
- `frontend/package.json`：锁定可复现前端依赖及构建脚本。
- `README.md`：启动、接口、运行时配置说明。

## 验收标准
- 前端可生产构建，托管运行时能启动并 probe 前端与健康检查。
- 通过前端 4205 的 `/api/ask` 实际请求，至少两个角色返回非空且角色不同的真实分析，最终答案非空。
- 界面覆盖提交、处理中、角色分析、最终答案和失败反馈；浏览器验证主要交互。
- 完成后评审并更新后端、前端、测试和总控工作项状态。
