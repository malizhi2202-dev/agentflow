# WS-29 Frontend Implementation Summary

## Scope and boundary
Implemented only files under `frontend/` plus `.specs/UI-DESIGN.md`, `.specs/frontend-29-WRITE-BOUNDARY.md`, and this summary. Backend files and requirements.txt were not modified.

## Delivered
- React + TypeScript single-page interface for question submission, pending state, retryable failure feedback, role analysis, final answer, history list, and selecting history details.
- Same-origin `/api/ask` JSON `{question}` and `/api/history` `{items}` integration.
- Vite dev and preview both use port 4207 and proxy `/api` to `http://127.0.0.1:8207`.
- Responsive layout, keyboard-operable controls, and reduced-motion-safe default CSS behavior (animation is limited to pending spinner).

## Changed files
- `frontend/package.json`
- `frontend/package-lock.json`
- `frontend/index.html`
- `frontend/vite.config.ts`
- `frontend/tsconfig.json`
- `frontend/src/main.tsx`
- `frontend/src/App.tsx`
- `frontend/src/styles.css`
- `frontend/dist/index.html` and `frontend/dist/assets/*` (build output)
- `.specs/UI-DESIGN.md`
- `.specs/frontend-29-WRITE-BOUNDARY.md`

## WS-34 dependency audit and verification (2026-12-10)

Baseline audit: `npm audit --json` from `frontend/` (npm 11.12.1, Node v24.15.0), exit 1. The registry response reports 3 findings: 1 high, 2 moderate, 0 critical. Installed path/versions from `npm ls vite esbuild @vitejs/plugin-react`:

| Advisory | Package path and installed version | Affected range / impact | Exposure and disposition |
|---|---|---|---|
| GHSA-67mh-4wv8-2f99 (npm source 1102341) | `vite@5.4.21 > esbuild@0.21.5` | esbuild `<=0.24.2`, moderate; cross-origin websites can send requests to/read responses from the esbuild dev server | Build/dev-only; not shipped in `dist`. Keep dev server bound to loopback for local work and do not expose it to untrusted networks. |
| GHSA-4w7w-66w2-5vf9 (source 1116229) | direct `vite@5.4.21` | Vite `<=6.4.1`, moderate; optimized dependency `.map` path traversal | Build/dev toolchain; not shipped in `dist`. Same network isolation mitigation. |
| GHSA-v6wh-96g9-6wx3 (source 1120784) | direct `vite@5.4.21` | Vite `<=6.4.2`, moderate; `launch-editor` NTLMv2 hash disclosure via Windows UNC path handling | Build/dev toolchain; `launch-editor` is not part of production assets. Avoid opening untrusted project paths with dev server/editor integration. |
| GHSA-698v-4r3x-3vcv (source 1242622) | direct `vite@5.4.21` | Vite `<=6.4.3`, moderate; Windows `escapeCmdArgs()` percent escaping | Build/dev toolchain; not shipped in `dist`. |
| GHSA-r825-w8mm-5pxw (source 1242651) | direct `vite@5.4.21` | Vite `<=6.4.3`, moderate; editor CLI argument interpretation can execute commands for some editors | Build/dev toolchain; not shipped in `dist`; do not enable editor launch against untrusted input. |
| GHSA-587h-7wmj-h5pm (source 1242658) | direct `vite@5.4.21` | Vite `<=6.4.3`, high; Windows `fs.existsSync()` check bypass in launch-editor | Build/dev toolchain; not shipped in `dist`. This is the sole high-severity finding. |
| GHSA-9jrq-w75r-8gcw (source 1242724) | direct `vite@5.4.21` | Vite `<=6.4.3`, low; cross-origin script execution via custom middleware | npm audit grouped it under Vite; no separate count due grouping. Build/dev toolchain only. |
| GHSA-rq7h-c2jc-7f22 (source 1242730) | direct `vite@5.4.21` | Vite `<=6.4.3`, moderate; files outside `server.fs.allow` served on non-Windows when paths match system paths | Current host is Windows; build/dev toolchain only. |
| GHSA-fx2h-pf6j-xcff (source 1243432) | direct `vite@5.4.21` | Vite `<=6.4.2`, moderate; Windows alternate-path bypass of `server.fs.deny` | Build/dev toolchain only; keep server local and avoid serving untrusted paths. |

The audit groups these as 1 high and 2 moderate vulnerability records, not as nine independent package findings. It reports `fixAvailable: false` for Vite, esbuild and `@vitejs/plugin-react`. No manifest/lockfile upgrade was made: the current project baseline explicitly pins Vite 5.4.21 and plugin-react 4.7.0, and audit offered no compatible fix. A major Vite migration needs architecture/integration review and is a G3 decision. All listed issues are in build/dev dependencies (npm reports 6 prod dependencies, 110 dev dependencies); generated `dist` contains only app JS/CSS and HTML. Residual risk remains for developers running the Vite toolchain, with local-only access as mitigation.

After audit, `npm exec tsc -- -b --pretty false` passed (exit 0) and `npm run build` passed (exit 0), Vite 5.4.21. Output: JS 147.54 kB (gzip 48.07 kB), CSS 6.04 kB (gzip 2.03 kB), built in 382 ms. A first attempted standalone typecheck with nonexistent `tsconfig.app.json` failed (TS5058); corrected command above passed. Post-change `npm audit --json` is unchanged (exit 1; 3 grouped findings, high 1/moderate 2; no applicable fix offered).

## WS-29 G3 evidence

R1 Scope: React/Vite SPA only; same-origin `POST /api/ask` and `GET /api/history`; no backend edits.
R2 Architecture: page-local state is appropriate for the single view; native fetch; responsibilities are question submission, pending/error/retry, analysis/answer and history selection. No global store or new dependency.
R3 Accessibility/responsive: semantic form and controls, keyboard-operable actions, responsive CSS, pending animation only; reduced-motion behavior documented above. Browser-level accessibility was outside these build gates.
R4 Dependencies/security: exact pins; audit findings, dependency paths, runtime exposure and mitigations recorded in table; no automatic breaking upgrade.
R5 Verification: typecheck and production build pass; output sizes recorded; integration/browser/real inference checks belong to WS-30/WS-27 evidence.
R6 Handoff: API contract and build output are documented above; residual audit risk and G3 decision request are explicit.

Actual diff / boundary reconciliation: this delivery checkout has no Git baseline entries for the WS-29 frontend files or summary (`git status --short` reports them untracked); therefore a trustworthy commit-to-commit diff and attributable Critical-fix commit cannot be produced. Inspected write-boundary declaration `.specs/frontend-29-WRITE-BOUNDARY.md` permits `frontend/**`, `.specs/UI-DESIGN.md`, and this summary. WS-29 summary's declared changed files fall within that boundary. No Critical audit issue was reported and no Critical repair was made, so Critical repair commit reference is N/A. The user-supplied task permits this task to write only `frontend/**` and this summary; this addendum touched only this summary and build output stayed under `frontend/dist`. The workspace Git status also contains numerous pre-existing modifications/untracked files outside this boundary (platform/backend/docs and other frontend files); authorship/time cannot be proven from this checkout and these files were left untouched. Total-control review should adjudicate that provenance/baseline limitation. The referenced Vite audit advisory IDs and npm's local audit JSON are the checkable dependency sources.

## Integration follow-up
Not verified in this frontend task: persistent host startup, `/api` proxy against the running FastAPI service, real inference response rendering, browser interactions, or history persistence. These are for WS-30/WS-27 integration acceptance. Backend contract assumed from WS-28: `GET /api/history -> {items}`, `POST /api/ask -> {id, question, agents:[{role,analysis}], answer}`.

## Review notes
State is local to the page; no global store is needed for this single view. HTTP uses native `fetch`; project had no prior frontend client abstraction. No frontend tests were added; TypeScript and production build are the requested gates.

## WS-37 依赖整改与 G3 补证（2026-12-10）

### 当前基线与边界

本轮只修改 `frontend/package.json`、`frontend/package-lock.json` 及本摘要；未修改 `frontend/src/**`、Vite 配置、后端、平台仓库其他文件，也未重启共享服务。该交付目录没有可用的历史 Git 基线；不声称历史 diff 或提交。升级前工作区文件清单（排除 node_modules 内容）为：`index.html`、`package.json`、`package-lock.json`、`tsconfig.json`、`vite.config.ts`、`tsconfig.tsbuildinfo`、`src/App.tsx`、`src/main.tsx`、`src/styles.css`、`dist/index.html`、`dist/assets/index-BLWPdChX.js`、`dist/assets/index-BQOGc1a5.css`。升级前 SHA-256：package.json `BAEFFC88CDF71969…`、package-lock `D6CF5BCCB2691B1F…`（基线命令输出完整清单；不作为前后差异证明）。

未改源文件复核 SHA-256：App.tsx `B74972D9522AA38D060A93417C1C172CFDB27C661B3384013443E40D5B4F68A5`；main.tsx `3E8F684A4115C95EB370436A65A3F0D6CF7BBE949E4EA948DACC88796833B3C4`；styles.css `30EC737ABCF9B30A417D5991B6EF11A25D166467CCC4AEF9386497C8802696EA`；vite.config.ts `8C6840F8C5F893C467A19C999056064AB7EB7C796FBFEA7CD569E9B5C56128D4`；tsconfig.json `C8DA4573E715B589C58FC50EA769B1916802AF77A66DB47D34E3C8C2916C45E7`；index.html `C1DDAC2B8EEA14831B291C953B02292E2CDD950C6229E2565CED39C15ECD0AC7`。

### R1–R6 实质自查与范围对照

- R1 范围：仅上述两个依赖清单发生实现变更，满足 `frontend/**` 与本摘要写边界。未纳入其他平台文件。
- R2 架构：沿用 React 单页、页面本地状态、原 API 合约；无 UI 或状态架构改动。
- R3 可访问性/响应式：没有组件/CSS 改动；本次依赖验证不能替代浏览器可访问性复核。
- R4 依赖/安全：完整及生产依赖审计均为零告警；采用 Node 兼容且 peer 匹配的工具链，详见下表。
- R5 验证：类型检查、完整审计、生产依赖审计和生产构建均实际重跑，命令及退出码如下。
- R6 交接：新 `dist` 已生成；交集成验收使用当前构建。服务未重启，端到端 Chrome、真实 API 与后端 pytest 留给集成复验。

### 依赖公告、路径与处置

| 基线告警 | 受影响路径/暴露 | 处置 |
|---|---|---|
| GHSA-4w7w-66w2-5vf9、GHSA-v6wh-96g9-6wx3、GHSA-698v-4r3x-3vcv、GHSA-r825-w8mm-5pxw、GHSA-587h-7wmj-h5pm、GHSA-9jrq-w75r-8gcw、GHSA-rq7h-c2jc-7f22、GHSA-fx2h-pf6j-xcff：旧 Vite 告警（其中旧 npm 汇总最高标 high） | Vite 5.4.21（直接开发依赖）→ `@vitejs/plugin-react` 4.7.0；仅开发服务器/构建工具，不进入生产依赖 | 升级到 Vite 8.4.2；Node 引擎 `^20.19.0 || >=22.12.0`，本机 v24.15.0 满足；旧 Vite 受影响至 6.4.3 的范围已越过。 |
| GHSA-67mh-4wv8-2f99（esbuild <=0.24.2） | esbuild 是旧 Vite 子依赖，开发服务器请求面；生产依赖审计不包含它 | Vite 8 不再通过该依赖路径安装 esbuild；`npm ls vite @vitejs/plugin-react esbuild --all` 显示新工具链无 esbuild 节点。 |
| 旧插件关联上述 Vite 告警 | 旧 `@vitejs/plugin-react` 4.7.0 peer 配套旧 Vite | 升级 `@vitejs/plugin-react` 6.3.1，其 peer `vite:^8.0.0` 与 Vite 8.4.2 匹配；Node 引擎同样满足。 |

修复前 `npm audit`：1 high、2 moderate、0 critical，共 3 项；旧审计对象为开发依赖。修复后完整 `npm audit` 0 项；`npm audit --omit=dev` 0 项。当前工具依赖完全不在生产依赖树中。完整修复后公告均不再命中；剩余风险：npm audit 覆盖已发布公告而非未知漏洞，开发工具链仍由受信任项目开发环境调用，避免对不可信内容开放开发服务器。无 Critical 项待处置，也没有历史修复提交可引用；可核验修复引用为当前锁定依赖清单及以下实际命令/退出码。

### 运行证据

- 本机版本：`node --version` v24.15.0；`npm --version` 11.12.1。
- 兼容性来源：本机执行 `npm view vite version engines --json` 得 Vite 8.4.2、Node `^20.19.0 || >=22.12.0`；`npm view @vitejs/plugin-react version peerDependencies engines --json` 得插件 6.3.1、peer `vite:^8.0.0`、相同 Node 要求。安装时指定项目缓存 `..\\.npm-cache`；安装命令退出码 0（有 Windows 清理临时旧原生包 EPERM 警告，但最终安装/审计完成，复核依赖树和构建均通过）。
- `npm audit`：0 vulnerabilities，退出码 0。
- `npm audit --omit=dev`：0 vulnerabilities，退出码 0。
- `npm exec -- tsc -b --pretty false`：退出码 0。
- `npm run build`：退出码 0；Vite 8.4.2；JS 146.18 kB（gzip 48.03 kB），CSS 5.98 kB（gzip 2.01 kB），HTML 0.41 kB（gzip 0.31 kB）。
- `npm ls vite @vitejs/plugin-react esbuild --all`：仅 plugin-react 6.3.1 → Vite 8.4.2；无 esbuild，退出码 0。`npm ls react react-dom @types/react @types/react-dom typescript --depth=0`：React/React DOM 18.3.1，类型 18.3.x，TypeScript 5.7.3，退出码 0。

### 知识与记忆来源核验

- `list_knowledge(project_id=7, query="WS-36 frontend-29-SUMMARY.md")` 与针对后端摘要的定向查询已实际返回正文；可读取 WS-36 `.specs/ws-36-RETEST.md`、集成报告及 `frontend-29-SUMMARY.md` 摘录。source_manifest 可核验：文档 77/片段 110（WS-36 复验记录），文档 71/片段 91（集成交付相关文档）；较宽查询另返回文档 74/片段 101（任务 34 摘要）。任务文字列举的文档 79/片段 113、文档 78/片段 112 不在本轮实际返回 manifest，故未声称使用这些 ID。
- 检索到的 WS-36 文档说明此前记录了 Chrome 与真实 API 复验，也明确 pytest 缺失；仅据此界定本轮未覆盖项，没有把历史测试结果冒充当前版本证据。
- `search_project_memory(project_id=7, query="WS-36 frontend dependency audit toolchain summary", limit=10)` 实际返回 memories=[]、source_manifest=[]，无已批准记忆或候选记忆可引用；不改变/抽取记忆，不调整抽取预算。

交接：当前变更与 dist 已交给 WS-27/G3 集成复验；当前版 Chrome、真实双角色 API、后端 pytest 及整体验收尚待复验。本任务状态建议提交 `in_review`。
