# TEST：v27 UI 信息架构与大页分栏优化

## 自动化验证

- `cd frontend && npx tsc --noEmit`：通过。
- `cd frontend && npx vitest run src/__tests__/automations-nine-sections.test.tsx src/__tests__/project-detail-tabs.test.tsx src/__tests__/nav-groups.test.tsx src/__tests__/ui-parity-pages2.test.tsx`：4 个测试文件、56 项通过。
- `cd frontend && npm run build`：通过；Vite 提示主 JS chunk 压缩后超过 500 kB（构建既有体积提示）。
- `python3 scripts/proto_parity_check.py --strict`：通过，0 missing families / 0 partial。
- `git diff --check`：通过。

## 覆盖

- 8 个旧路径回落行为，小队操作回归。
- Automations 九节操作、错误呈现、页签键盘切换和草稿保留。
- ProjectDetail 页签切换、聊天面板保留及 Agent 数据不重复请求。

## 未执行

- 浏览器截图与真实浏览器点击走查未执行：当前环境没有可用 Browser 插件或 Playwright 包，且本地 Vite dev server 绑定端口返回 `EPERM`。本次以 Vitest/jsdom、TypeScript、生产构建和 parity strict 作为验证证据；因此不宣称完成浏览器级视觉验收。
