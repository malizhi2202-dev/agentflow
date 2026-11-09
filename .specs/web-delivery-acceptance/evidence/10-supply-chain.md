# T10 · 前端 lint 门禁与退出码传播（供应链证据）

- 执行 HEAD：`9786453e` 的工作树；本任务改动 = `frontend/package.json`、`frontend/package-lock.json`、`frontend/eslint.config.js`（新增）、`scripts/ci.sh`。
- 结论：**lint 门禁已接通并实跑通过；Vitest/构建的失败退出码传播已修复并用失败注入证明；`npm audit --audit-level=high` 全仓门 BLOCKED**（见末节，需裁定），因此本任务不宣称 T10 通过。

## 1. 新增依赖（来源 / 确定版本 / integrity）

命令：`npm view <pkg>@<ver> version dist.tarball dist.integrity --json --registry=https://registry.npmjs.org/`（4 次均 exit 0）

| 包 | 版本 | tarball | integrity |
|---|---|---|---|
| eslint | 10.14.0 | registry.npmjs.org/eslint/-/eslint-10.14.0.tgz | `sha512-T0pNsxkb9IKmtQjhpK3d7nWOpFv+YHuMbTJnSVMoQblF0onvXfErrtp4V1jHtsQPan7dKaGVD0q1WCXnzMF31A==` |
| typescript-eslint | 8.72.1 | registry.npmjs.org/typescript-eslint/-/typescript-eslint-8.72.1.tgz | `sha512-3Li9FfPmQp45nxEtFD1ZCrYFI3cYK5kpyNtmm1H7lMagm8u9sy6PTjy3ytwQZs7KNukOyKFHAZ6z6GjYFeaeXw==` |
| @eslint/js | 10.0.1 | registry.npmjs.org/@eslint/js/-/js-10.0.1.tgz | `sha512-zeR9k5pd4gxjZ0abRoIaxdc7I3nDktoXZk2qOv9gCNWx3mVwEn32VRhyLaRsDiJjTs0xq/T8mfPtyuXu7GWBcA==` |
| eslint-plugin-react-hooks | 7.1.1 | registry.npmjs.org/eslint-plugin-react-hooks/-/eslint-plugin-react-hooks-7.1.1.tgz | `sha512-f2I7Gw6JbvCexzIInuSbZpfdQ44D7iqdWX01FKLvrPgqxoE7oMj8clOfto8U6vYiz4yd5oKu39rRSVOe1zRu0g==` |

- 均为非 prerelease 的确定版本（`--save-exact`），lock 同步更新。
- `npm ci --ignore-scripts --dry-run`（`--registry=https://registry.npmjs.org/`）：**exit 0**（lock 与 package.json 一致，可复现安装）。
- `npm ls eslint --depth=0`：**exit 0**，实际解析 `eslint@10.14.0`。

## 2. lint 门禁

- `frontend/package.json` 新增 `"lint": "eslint src"`；`frontend/eslint.config.js` 为 flat config（`@eslint/js` recommended + `typescript-eslint` recommended + `react-hooks` 插件）。
- 首次全量扫描：358 errors（`no-var` 258、`@typescript-eslint/no-unused-vars` 91、`react-hooks/exhaustive-deps` 8、`prefer-const` 1）。按「不改业务代码、不全仓格式化」的 TASK 边界，把既有风格/语义债降为 warning 并在配置内注明：
  - `no-var: off`（既有 258 处 `var` 规范化不在本批）
  - `@typescript-eslint/no-unused-vars: warn`（91 处）
  - `prefer-const: warn`（1 处）
  - 安装 `eslint-plugin-react-hooks@7.1.1` 使既有 8 条 `eslint-disable-line react-hooks/exhaustive-deps` 注释可被解析
- 实跑：`cd frontend && npx eslint src` → **exit 0**（0 errors / 100 warnings）。
- `scripts/ci.sh` 新增 `step "前端：ESLint"`，`run bash -c "cd frontend && npx eslint src"`。

## 3. 失败退出码传播（缺陷 + 修复 + 注入证据）

缺陷：`scripts/ci.sh` 的 Vitest 与生产构建步骤为 `run bash -c "cd frontend && … | tail -3"`。`bash -c` **不继承**外层的 `set -uo pipefail`，管道退出码取 `tail` 的 0 → 失败被吞。

| 注入 | 旧写法（无 pipefail） | 新写法（`set -o pipefail`） |
|---|---|---|
| Vitest 失败测试 `expect(1).toBe(2)` | `vitest | tail` → **exit 0** | **exit 1** |
| TS 类型错误 `const ciFailureProbe: number = "not-a-number"` | `npm run build | tail` → **exit 0** | **exit 2** |

- 两条注入探针文件用后即删（`frontend/src/__tests__/zz-ci-failure-probe.test.ts`、`frontend/src/__ci_failure_probe.ts`），当前工作树无残留。
- 修复：三处管道命令改为 `set -o pipefail; cd frontend && …`（Vitest 覆盖率分支、Vitest 普通分支、生产构建）。

## 4. 正常门禁实跑

| 命令 | 退出码 | 结果 |
|---|---|---|
| `npx tsc --noEmit` | 0 | 0 错 |
| `npx eslint src` | 0 | 0 errors / 100 warnings |
| `npx vitest run` | 0 | 276 passed |
| `npm run build` | 0 | `✓ built in 20.16s` |
| `PY=.specs/web-delivery-acceptance/.venv-t01/bin/python bash scripts/ci.sh` | 0 | `CI ✅ 全绿`（含新 lint 步） |

## 5. 漏洞检查（**BLOCKED，需裁定**）

- `npm audit --audit-level=high --registry=https://registry.npmjs.org/` → **exit 1**。
- 全仓基线：**30 项**（3 critical / 8 high / 19 moderate）。高危/严重项**全部是既有依赖**，不在本批新增链路内：
  - `vitest` / `tinypool` / `@vitest/coverage-v8`：critical，修复需 **vitest 5.x** 大版本
  - `vite`：high，修复需 **vite 8.x** 大版本
- 新增依赖子图（eslint / typescript-eslint / @eslint/js / eslint-plugin-react-hooks 及其传递依赖）：**8 项，全部 moderate**（`minimatch` GHSA-g3hv-75wg-m249 等），**0 high / 0 critical** → 在 `--audit-level=high` 阈值下新增链路本身通过。
- 曾试 `npm audit fix`（非 `--force`）：30 → 22 项（仍 1 high / 3 critical），且改动 14 个与本任务无关的依赖；已**回滚**到仅含 4 个 eslint 依赖的最小 diff（`npm install` 复跑 exit 0）。
- 结论：TASK T10 的 verify 链包含全仓 `npm audit --audit-level=high`，在不动 `vite`/`vitest` 大版本的前提下不可能 exit 0。因此本任务 **不记 PASS**；待裁定二选一：
  1. 另立 change 升级 `vite` 8 / `vitest` 5（影响面大，需回归）；
  2. 修订 T10 的 audit 判据为「**新增依赖**无 high/critical」（与本节证据一致），修订后重过 Task 门。
