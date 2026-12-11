# QA b
## 0. 技术栈选定
React + Vite; FastAPI. Python D:/ai/agentflow/deliveries/qa-b/.python/python.exe. Backend 8102, frontend 4182. Actual logged-in Codex CLI: two independent roles plus real synthesis, no embedded credentials or deterministic answers. /api/ask accepts question and returns agents (id/name/status/analysis) and answer. /api/health. CLI timeout 180s per call. Preserve CODEX_HOME and remove desktop transport environment from child; read-only inference sandbox. No shell concatenation, pass stdin and argument array.
## 0.5 既有架构对齐
Standalone project. Inspect and reuse files in this directory only. Do not modify parent AgentFlow. No database needed. Parse Codex JSON item.completed agent_message. Failures must surface as real errors. Use existing parent Python interpreter to avoid Windows store alias.


Frontend dependency baseline verified on this host: vite 5.4.21, @vitejs/plugin-react 4.7.0. Pin exact versions. The latest Vite 8 native binding is invalid here. Use project-local npm cache (.npm-cache).
