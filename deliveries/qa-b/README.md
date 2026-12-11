# 问答系统 B 后端

FastAPI 服务监听 `127.0.0.1:8102`。每次提交问题会启动两个相互独立的真实 Codex CLI 角色执行，随后再启动一次 Codex CLI 汇总本轮角色输出。服务不保存或注入凭据，复用执行器现有 CLI 登录态。推理执行使用 `read-only` sandbox；每次 CLI 调用超时为 180 秒。

## 启动

### 前端（4182）

```powershell
npm install --cache .npm-cache
npm run dev
```

Vite 将同源 `/api` 请求代理到 `127.0.0.1:8102`。构建和预览命令为 `npm run build` 与 `npm run preview`。运行前需启动下方后端。

### 后端（8102）

在 qa-b 根目录运行：

```powershell
.\.python\python.exe -m pip install -r backend/requirements.txt
.\.python\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8102
```

## API 契约

### `GET /api/health`

成功返回 HTTP 200：

```json
{"status":"ok"}
```

### `POST /api/ask`

请求 JSON：`{"question":"要回答的问题"}`。`question` 必填，长度 1–12000 字符。成功返回 HTTP 200：

```json
{
  "id":"本次请求 ID",
  "question":"要回答的问题",
  "agents":[
    {"id":"analyst","name":"分析师","status":"completed","analysis":"本轮 CLI 分析摘要","error":null},
    {"id":"critic","name":"审查者","status":"completed","analysis":"本轮 CLI 分析摘要","error":null}
  ],
  "answer":"基于上述本轮摘要生成的 CLI 汇总答案",
  "status":"completed",
  "error":null
}
```

角色状态为 `running`、`completed` 或 `failed`；此同步端点完成后返回最终状态和两个摘要。输入无效返回 HTTP 422。角色执行失败返回 HTTP 502，`detail` 包含 `message` 与各角色状态/错误；汇总失败返回 HTTP 502，`detail` 包含已完成的角色摘要及 `error`。CLI 不可用、超时、非零退出或无法解析最终消息均作为真实错误返回，不会用样例结果替代。

## 前端与验收

前端：http://127.0.0.1:4182；后端：http://127.0.0.1:8102/api/health。

```powershell
npm install --cache .npm-cache
npm run build
npm run preview
```

生产构建包含TypeScript检查，/api代理至8102。真实浏览器与API验收记录见 E2E-VERIFICATION.md、API-VERIFICATION.json。推理使用独立临时目录与只读沙箱；调用可能需要数分钟。

工作区 .python 为本机官方Python启动副本，复用本机标准库与AgentFlow依赖，迁移机器时需重新建立环境并安装requirements。应用不包含执行器凭据。
