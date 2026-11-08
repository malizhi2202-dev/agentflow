T02 仍未通过，已保持 pending 并将 issue 置为 blocked。当前 HEAD `79d1b5cda7ed41baff200faded04eaefb5301c46` 含批准任务源及 `95beed4c`、`c3321d67`、`9eba4c2e`（祖先检查均退出 0）。T02 六文件写集已核对；L-002/L-014 已查阅，旧 SHA 原件与静态索引不能代替本轮同 SHA 隔离实测。

本轮验证：T01 checker 退出 4，缺 T01 raw/local-runtime、独立清单和必需探针原件；T02 collector 单测 4/4 通过；T02 checker 单测退出 1（13 项中 12 项因缺 `T01/local-runtime/originals.manifest.json` 报错）；collector verify 退出 1（缺 `T02/raw/batches.json`）；T02 证据 checker 退出 1（5 类原件缺失）；`git diff --check` 退出 0。5173/8000 现有监听未复用。实时批次仍为 0，未执行 T02 写入或宣称分母通过。

断点已记录在 `.specs/web-delivery-acceptance/T02-PROGRESS.md`。下一步须从当前 SHA 重采 T01 私有原件并通过 W0，再按顺序重跑 W1a/T02-1，之后才可采集 T02；T03～T11 继续锁定。登记远端与 `./logs` 保持 NOT_VERIFIED。

⛔ 当前缺口：本 checkout 无当前 SHA 的 T01 隔离服务/原件证据，无法满足 W0→W1a→T02 前置；请从本进度断点恢复执行，不以旧 SHA 证据抵扣。
