# T02-1 · W1a 当前执行检出认证探针

- 本轮状态：**NOT_RUN / LOCKED**；当前目标 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`。
- 发现的历史索引绑定 SHA：`b9ee07f6562ef56f099b0f823073862df548df1a`；该索引和其它 checkout 的五身份原件不作为当前 SHA 证据，未复制或复用。
- W0 前置：当前 SHA 的 T01 私有原件、独立 manifest 和 `W0 overall: PASS` 均不存在；`bootstrap_local_auth.py --verify` 因 T01 batch index 缺失退出 1。
- 本轮未启动认证服务、未创建合成身份、未读取/复制其他 checkout 的身份凭据；认证 OpenAPI 200、匿名 OpenAPI 401 均 **NOT_RUN**。
- 状态：W1a **LOCKED**；T02 依赖此阶段和 W0 顺序通过后才可启动。
