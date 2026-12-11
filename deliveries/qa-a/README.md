# 问答系统 A

React + Vite 前端、FastAPI 后端。每个问题真实调用两个独立 Codex CLI 分析角色，再调用一次 CLI 汇总；无静态预置答案。

- 前端：http://127.0.0.1:4181
- 后端：http://127.0.0.1:8101/api/health
- 验收记录：[E2E-VERIFICATION.md](E2E-VERIFICATION.md)

在本目录的两个终端启动：

```powershell
.\.python\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8101
```

```powershell
npm install --cache .npm-cache
npm run build
npm run preview
```

需要本机已登录的 Codex CLI。推理使用独立临时目录和只读沙箱；每次 CLI 调用最多180秒，一次问题需要两次分析加一次汇总，页面会持续显示加载状态并防止重复提交。CLI失败如实返回错误。

此工作区的 .python 是本机官方Python的启动副本，复用已安装标准库和AgentFlow依赖；迁移机器时应自行建立Python环境并安装 backend/requirements.txt。执行器凭据没有写入应用。
