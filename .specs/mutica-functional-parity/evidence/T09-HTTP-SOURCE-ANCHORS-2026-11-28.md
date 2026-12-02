# T09 HTTP 注册源码锚点核对（2026-11-28）

## 固定基准

- Mutica checkout：`/home/malizhi/ai/multica`
- 固定 HEAD：`757732a205239357e8893ffbf20b8cb465bc1a83`
- `git status --short` 为空；核对期间未修改该基准仓库。
- AgentFlow 索引：`.specs/mutica-functional-parity/ENTRYPOINTS.md`

## 结果

- 入口索引中的 460 条 HTTP 行均能定位到 `server/cmd/server/router.go` 中记录的源码行；行内注册方法与处理器符号与索引相符：**460/460**。
- 新增可重复运行的 `python scripts/check_mutica_http_source_index.py`：按 Go route closure 的父前缀组合检查完整路径，并核对注册 method 与 handler；同时反向枚举 `router.go` 中的直接注册行、helper 定义和 helper 调用点，检查无未登记项。结果 **460/460 exact**：442 条直接注册及 18 条辅助注册展开均与索引精确一致，固定 `router.go` 的相关注册行全部被索引覆盖。脚本同时要求 Mutica checkout HEAD 固定且工作树干净。
- 直接注册项的完整父路由前缀组合、路由中间件/条件开关、helper 外的动态注册，以及各处理器的权限与副作用语义尚未逐项签核。因此这只是 T09 的源码锚点进展，**不封口 T09，也不是 460 项行为验收通过**。

## 可复查命令

```bash
git -C /home/malizhi/ai/multica rev-parse HEAD
git -C /home/malizhi/ai/multica status --short
python scripts/check_mutica_http_source_index.py
sed -n '95,115p' /home/malizhi/ai/multica/server/cmd/server/router.go
sed -n '1558,1578p' /home/malizhi/ai/multica/server/cmd/server/router.go
sed -n '10,22p' /home/malizhi/ai/multica/server/pkg/publicapi/v1/routes.go
python scripts/check_mutica_entrypoint_index.py
```

`check_mutica_http_source_index.py` 验证固定 `server/cmd/server/router.go` 中所覆盖类型的直接路由和 `registerPluginActionRoutes` helper 的完整索引映射；独立 loopback listener、其它进程入口、middleware、handler 内权限/副作用和运行行为仍需单独审计。`check_mutica_entrypoint_index.py` 只验证索引数量、映射非空和叶项引用。
