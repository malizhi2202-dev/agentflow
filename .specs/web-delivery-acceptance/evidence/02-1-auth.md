# T02-1 · 当前执行检出认证探针

- 状态：**NOT_RUN**；仅允许在 T01 当前批次、独立原件 manifest 与精确 verify 退出 0 后执行。
- 固定工作树最终 HEAD：`77b9e5597ee5edf363315808d4e11b61e83db275`。
- 本轮 `bootstrap_local_auth.py --verify` 退出 1：T01 当前批次索引与 manifest 缺失，写库前拒绝。未连接数据库写入、未创建合成用户、未启动 API、未执行 OpenAPI 探针。
- 历史 SHA 上的身份结果不适用于当前 HEAD，不计入本轮验收。登记远端与 `./logs` 保持 `NOT_VERIFIED`。
