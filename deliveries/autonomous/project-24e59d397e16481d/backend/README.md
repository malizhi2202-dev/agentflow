# 后端 API

FastAPI 应用入口为 `backend.main:app`，托管端口为 8205。推理地址和令牌由运行时分别注入 `AF_PROJECT_INFERENCE_URL` 与 `AF_PROJECT_INFERENCE_TOKEN`；调用时使用 Bearer 授权并发送 `{"prompt":"..."}`，读取推理服务返回的 `answer`。

## 接口

- `GET /api/health`：返回 `{"status":"ok"}`。
- `POST /api/ask`：请求体 `{"question":"..."}`，长度 1–8000 字符。成功响应包含 `agents` 数组（产品分析师、技术顾问各自独立调用一次推理）及 `answer`（基于两份实际分析再调用一次推理）。
- 推理配置缺失返回 503；推理端点 HTTP/连接错误返回 502；响应超时返回 504。响应体使用 FastAPI 的 `detail` 提供可读原因。

没有默认答案或模拟分支；每次成功请求都需要完成三次托管推理调用。
