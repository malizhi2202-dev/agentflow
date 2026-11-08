# T03 API 验收记录

## 判定：BLOCKED，未执行任何请求

T02 denominator 给出 103 个分配给 T03 的 I-ID，以及各行的静态唯一 owner、endpoint、模块和目标测试文件。该清单明确将功能验收留给 T03；它不是执行身份、批次或资源分区的清单。

T03 前置 `T02` 当前仍为 pending。工作树中不存在 `.specs/web-delivery-acceptance/evidence/T02/raw/batches.json`，也没有持久化的 live batch 记录。因而无法确定可用于每个 I-ID 的获准身份、独占资源前缀/分区、实际服务 SHA 和本批次逐请求证据索引。T02 文档中历史身份/前缀与静态映射不能代替缺失的实时批次绑定。

根据任务指令，不猜测身份或资源分区；本轮未发送有效、拒绝或异常请求，也未改变数据库状态。没有响应、权威数据库前后态或每请求日志可供引用。不得将本记录解释为 103 项通过或失败。

| 范围 | 状态 | 数量 | 证据 |
|---|---|---:|---|
| T03 分配的 I-ID | BLOCKED | 103 | `.specs/web-delivery-acceptance/evidence/02-denominator.md` 静态 owner 映射 |
| API 请求 | NOT_RUN | 0 | 无获准的实时 batch/身份/资源分区绑定 |
| 响应、数据库前后态、逐请求日志 | BLOCKED | 0 | 缺少 `T02/raw/batches.json` 及关联 live batch 原件 |

## 返回前置

请 MALI-79 补齐并持久化 T02 实时批次清单，逐个 T03 I-ID 绑定获准身份、唯一资源分区/前缀、服务 SHA 和脱敏证据索引，然后重新解锁 T03。只有收到该 artifact 后才可按 ID 执行有效与适用的拒绝/异常请求。

## 指定 verify

运行 `python3 scripts/acceptance/check_evidence.py --task T03 && cd backend && python3 -m pytest tests/test_acceptance_03.py`。命令以退出码 1 停在 checker，pytest 因 `&&` 未运行。实际输出：

```text
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: raw_evidence_directory_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: network_and_har_evidence_required
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: screenshots_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: responses_evidence_missing
BLOCKED .specs/web-delivery-acceptance/evidence/T02/raw: request_logs_evidence_missing
T02 evidence check blocked: 5 issue(s); values were not emitted.
BLOCKED .specs/web-delivery-acceptance/evidence/T03: required_prerequisite_T02_blocked
T03 evidence check blocked: 1 prerequisite(s) failed; values were not emitted.
```

## 2026-11-09 重跑核查

- `find .specs/web-delivery-acceptance/evidence/T02 -maxdepth 3 -type f -print`：路径不存在；`batches.json` 与 T02 原始证据均缺失。T03 指定测试 `backend/tests/test_acceptance_03.py` 也不存在。
- 按原顺序重跑 `python3 scripts/acceptance/check_evidence.py --task T03 && cd backend && python3 -m pytest tests/test_acceptance_03.py`：checker 退出 1，报告 T02 raw 目录、network/HAR、screenshots、responses、request_logs 缺失，以及 `required_prerequisite_T02_blocked`；pytest 未执行（前序 `&&` 失败）。
- 因任务明确禁止猜测 I-ID 的获准身份/资源分区，本轮仍未发送 API 请求；103 行均维持 BLOCKED，响应/数据库前后态/逐请求日志为 0。缺口与前次一致：须由 MALI-79 先完成并持久化 T02 实时批次与原件，再解锁 T03。
