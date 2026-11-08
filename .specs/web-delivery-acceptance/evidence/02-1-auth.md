# T02-1 五类合成身份与认证 OpenAPI

- 当前状态：**BLOCKED（前置校验未通过，未创建会话/身份）**。
- 当前 HEAD：`9c2ff355b976b6855d50d6de644cad27f7d70339`；W0 批次：`T01-w0-9c2ff355-20261108-01`；schema：`wda_t01_m79_20261108a`；端口：3307。
- 前置 W0 精确 verify：`python3.14 scripts/acceptance/check_evidence.py --task T01 && git diff --check`，退出 0。
- W1a 单测：`.specs/web-delivery-acceptance/.venv-t01/bin/python -m unittest discover -s scripts/acceptance -p 'test_bootstrap_local_auth.py'`，12/12 通过，退出 0。
- W1a 实采 verify：`.specs/web-delivery-acceptance/.venv-t01/bin/python scripts/acceptance/bootstrap_local_auth.py --verify`，退出 1。stderr 摘要：`RuntimeError: T01 batch index is missing, ambiguous, or from a different checkout`。脚本 `current_t01_batch()` 的 `bootstrap_local_auth.py:55-56` 要求前缀 `T01-local-w0-`，本轮真实批次为 `T01-w0-...`；后续 `:65-67` 固定要求旧授权 SHA-256 `dab06a2b…` 并要求 `W0 overall: PASS`，而本轮仅有 evidence-checker PASS、日志保留时限仍未验证，因此不伪造该标记。因前置拒绝，在连接/写库前停止，没有执行 CREATE USER/GRANT/init_db/replace_all，也没有创建任何身份会话。
- 本轮没有可报告的五身份登录、`/me`、认证 OpenAPI 或截图 OCR 结果；这些均为 `NOT_RUN`，不沿用其它 SHA 的历史记录。登记远端与 `./logs` 继续 `NOT_VERIFIED`。
- 下一步：需在已批准写集内修正 W1a 对当前 W0 批次格式与当前授权来源的绑定，并更新相应单测；之后从头运行此文件所列完整 verify，再决定是否释放 T02。
