# 自主问答

React/Vite 前端与 FastAPI 后端的真实多角色问答应用。托管运行时注入 `AF_PROJECT_INFERENCE_URL` 和 `AF_PROJECT_INFERENCE_TOKEN`；每次问答分别调用两个角色，再调用一次汇总。

- 后端：`backend.main:app`，监听 8205，提供 `/api/health` 与 `/api/ask`
- 前端：Vite build；预览监听 4205，`/api` 代理到 8205
- 前端依赖安装：在 `frontend` 目录运行 `npm install --cache ../.npm-cache`，然后 `npm run build`
