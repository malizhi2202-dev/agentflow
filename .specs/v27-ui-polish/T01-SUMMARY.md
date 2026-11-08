# T01 Summary：小队入口收敛与旧视图清理

- 小队管理已并入 Teams·小队 tab；单独入口此前已在基线提交 `a98fd835` 移除，本任务复核并保留其行为回归。
- 从 `App.tsx` 移除 8 个不可达视图分支与专属状态，并删除仅由这些分支引用的页面文件。
- 新增 8 个旧 URL 回落项目页的导航回归；保留现有小队列表、成员操作与指派操作。
- 检索确认 `Runtimes.tsx`（复数）仍是有效入口，未误删。
- 验证：`npx vitest run src/__tests__/nav-groups.test.tsx src/__tests__/ui-parity-pages2.test.tsx`、`npx tsc --noEmit`、`python3 scripts/proto_parity_check.py --strict` 均通过。
