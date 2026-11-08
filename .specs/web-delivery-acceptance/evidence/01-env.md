# T01 · W0 当前执行检出隔离环境

- 批次：`T01-local-w0-20261108-9c2ff355a1`；执行 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`。
- 隔离 MySQL：`127.0.0.1:3307`；schema：`wda_t01_m79_9c2ff355a1`。
- 本轮隔离 schema `wda_t01_m79_9c2ff355a1`；由当前任务运行器唯一绑定。
- W0 overall: PASS；same-SHA service startup: PASS；W0 MySQL read probe: PASS；W0 MySQL write denial: PASS；W0 local log read-only probe: PASS。
- 授权依据：已登记本机测试环境，仅限本任务自建隔离 schema、合成数据和私有日志；用户评论授权按选择 1 使用该环境并继续后续任务。
- 五身份来源：W0 仅确认隔离边界与测试 schema；实际身份创建、登录与角色核验留给 W1a/T02-1。
- 受限原件目录 0700、证据文件 0600；只读审计日志 0400；原件独立 manifest 逐项绑定相对路径、字节数与 SHA-256。
- 保留期限至 `2026-11-21`；本地 `./logs` 与登记远端身份实权继续 `NOT_VERIFIED`。
- T02 私有原件索引：`raw/mysql-read.txt`、`raw/mysql-write-denied.txt`、`raw/mysql-readonly-probe.txt`、`raw/service-health.txt`、`raw/service-attribution.txt`、`local-runtime/audit.log`、`local-runtime/permission-check.txt`、`local-runtime/originals.manifest.json`。
- T01 的旧探针 `raw/mysql-readonly-probe.txt` 绑定到先前错误 schema，仅作为已排除诊断保存，不计入本次 W0 PASS。
- W1a/T02-1 same-SHA verify: PASS；T02 实时批次 0；T03～T11 locked。
- `consistent=false` 按 API 原始健康响应保留；未将其改写为通过。
