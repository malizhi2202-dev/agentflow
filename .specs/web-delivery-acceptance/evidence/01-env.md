# T01 环境与现场证据记录

## 基线与范围

- 批准任务基线：`75a1cc98519b517594636072074f5f8a5c4d6fe8`（`docs(web-delivery-acceptance): enforce row-level T00 verification`）。
- 当前任务分支：`agent/agent/mali-16-t01`，从批准 SHA 的独立 worktree 建立。
- 登记环境：`192.168.36.129` 的 `agentflow` schema、项目根 `./logs`、guest/admin/owner/participant/operator 合成身份。登记授权允许这些范围内的验收与数据操作；本任务只做只读探查，不接触凭据、不改库/配置、不碰生产数据、不删除数据。
- 本机执行器：Python `3.10.12`；Node `v22.23.1`；npm `10.9.8`。`tesseract`、Chromium/Chrome、Firefox 均未在 PATH 中发现。由于缺少 OCR 引擎，截图文字扫描目前不可执行。
- 服务版本、依赖版本、浏览器版本和服务归属：尚未核实。公开健康端点只证明对应地址有 HTTP 服务响应，不能证明后端构建 SHA、数据库连接或日志来源。

## 身份、权限与数据范围

| 类别 | 实际核验 | 状态 |
| --- | --- | --- |
| guest/admin/owner/participant/operator 合成身份 | 未取得或生成身份材料；未发身份请求 | BLOCKED：无可核验的合成身份与签发记录 |
| `agentflow` schema 只读权限 | 未建立数据库会话；未读取 schema 或数据 | BLOCKED：连接身份/只读 grants 未证实 |
| `./logs` 只读探查 | 未读取日志；逐请求日志未进入可控原始证据区 | BLOCKED：来源、权限和脱敏扫描未证实 |
| 原始证据保留期限 | 需求要求结案时删除原始响应、截图与临时日志；没有具体天数或到期清理记录 | BLOCKED：本任务不采集/留存原始件，具体期限待裁定；不得无限期留存 |

## 探针批次

批次 `T01-env-20261105-01`。以下 GET 仅访问登记地址上的公开健康探针，响应正文丢弃，不读密钥、不执行身份或数据库请求。

| 探针 | 命令/目标 | 退出/结果 | 输出索引 |
| --- | --- | --- | --- |
| 后端健康端点 | `python3 -c` 使用 `urllib.request.urlopen(url, timeout=2)` 对 `http://192.168.36.129:8000/api/health` 发 GET；正文 suppressed | 0；HTTP 200 | 仅记录状态码，正文未保留 |
| 后端 ping | 同一只读命令访问 `http://192.168.36.129:8000/api/ping`；正文 suppressed | 0；HTTP 200 | 仅记录状态码，正文未保留 |
| 身份与权限 | 未运行；无经核验的合成身份/只读授权映射 | BLOCKED（未运行） | 无 |
| 数据库与日志 | 未运行；无数据库会话/日志读取，避免在未核实身份和权限时接触数据 | BLOCKED（未运行） | 无 |

实际命令输出（脱敏）：

```text
GET /api/health: HTTP 200; response body suppressed
GET /api/ping: HTTP 200; response body suppressed
```

该结果不代表业务数据库、日志链路或任何用户身份验证通过。

## 原始证据与安全扫描

- 校验器约定的受控目录：`.specs/web-delivery-acceptance/evidence/T01/raw/`；公开脱敏索引：`evidence/T01/index.md`。原始文件要求父目录权限 `0700`、文件权限 `0600`，不得被 Git 跟踪。
- 当前基线没有原始 Network 导出、HAR、截图、响应或逐请求日志，也没有 T01 脱敏索引；未采集任何原始文件。缺件不能视为扫描成功。
- `scripts/acceptance/check_evidence.py --task T01` 会逐件扫描 HAR/文本响应/日志，使用 Tesseract OCR 扫描截图文字；缺文件、OCR 不可用、读取失败、疑似敏感信息、权限不合规或原始件被跟踪均非零退出。诊断仅含相对路径和类别，不打印命中值。
- 公开工件仅保存本脱敏记录/索引，不保存原始响应、截图、日志或凭据。

## 当前结论

**BLOCKED；不得释放 W1/T02。** 健康端点两项返回 HTTP 200；合成身份、数据库只读权限、日志权限、应用与浏览器版本、截图 OCR、原始证据和明确保留期限均未验证。必须补齐经授权的身份/权限核验、原始证据采集与安全扫描条件后重新运行 T01 校验器；不得把健康探针折算为验收通过。
