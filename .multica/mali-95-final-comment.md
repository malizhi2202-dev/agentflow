T03 未执行请求，状态为 BLOCKED。T02 denominator 静态列出 103 个 T03 I-ID，但本 checkout 缺少 `T02/raw/batches.json` 和实时 batch 原件，无法确认每行获准身份、资源分区及证据索引；未猜测或发送请求。记录：`.specs/web-delivery-acceptance/evidence/03-api.md`。

指定 verify `python3 scripts/acceptance/check_evidence.py --task T03 && cd backend && python3 -m pytest tests/test_acceptance_03.py` 在 checker 以退出码 1 结束；输出指出 T02 raw 目录、network/HAR、截图、responses、request_logs 缺失及 `required_prerequisite_T02_blocked`。pytest 未运行。下一步由 [MALI-79](mention://issue/01a1b4d4-bc42-79d4-bd41-ce36dce9061d) 补齐实时批次身份/资源绑定并重新解锁 T03。
