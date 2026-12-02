# B3 本地决策模型真实推理与时延验收（2026-11-27）

## 范围与隔离

新增 [真实模型验收脚本](../../../scripts/e2e/run_decision_triage_live_acceptance.py)。脚本只创建随机 disposable MySQL schema，并在其中登记一个启用 `chat_triage` 的本地模型；目标 schema 不读写，审计写入临时目录，结束后 schema 自动删除。脚本先经 AgentFlow `probe_model` 探测，再通过 `classify_chat_intent` 调用本机 Ollama OpenAI-compatible API，采集端到端 P95，并对本机关闭端口做一次传输失败/审计回退检查。所有提示均为合成中文内容。

生产请求 timeout 为服务当前 `_TIMEOUT_SECONDS = 0.3s`。为区别模型冷/热能力测量，脚本 `--measurement-timeout` 通过受支持的 `client_factory` 注入测试时限；同时单独执行一轮生产默认 300ms 检查。长时限采样结果不能当成生产设置下的性能通过。

## 真实运行结果

命令：

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
PYTHONPATH=backend:scripts/e2e \
python scripts/e2e/run_decision_triage_live_acceptance.py \
  --model qwen2.5:3b --samples 10 --measurement-timeout 60
```

结果：实际模型记录 ID 1，探测 healthy，配置置信门槛 0.6；生产 300ms 检查回退为 `timeout`。修正探测字段后重跑：单次健康探测 **6,439ms**；在 60s 测量时限下，10 次有 7 次成功分类、3 次因 `invalid_output` 回退；端到端 P95 **5,494ms**，远超 **300ms** 门槛。真实服务不可达时也记录 `endpoint_unavailable` 回退。MySQL 审计事件为 12 条，输入原文未写入审计。验收脚本按性能/全样本门槛返回非零状态（失败符合预期）。

复测 `qwen2:0.5b`（相同 disposable MySQL/Ollama endpoint，10 samples，5s measurement timeout）：probe healthy（295ms）；生产 300ms 检查仍为 timeout；10 次全部 `invalid_output`，P95 **935ms**，同样未达门槛。Ollama `ps` 显示模型运行于 **100% CPU**；本机 `nvidia-smi` 无可用设备信息。故当前可用本机模型配置不足以证明本地决策模型 SLA。需换有合适加速设备的环境或调优模型/接口后重测，不能放宽产品门槛来计通过。

## 判定与发现

B3 当前为 **partial / 性能与协议验收失败**：真实健康探测、实际推理、审计脱敏和 endpoint failure fallback 已验；分类输出稳定性和 300ms P95 未达标。

实测期间发现 `probe_model` 将**单次探测耗时**写入字段 `latency_p95_ms` 并返回同名键。这不是样本 P95。后续 migration 167 新增 `probe_latency_ms`，并把旧列中已有的单次探测值无损搬到新列、清空旧 P95 值；真实 P95 仍由本脚本多样本测量。后端 slash-command 推荐与模型目录分别标出“探测耗时”和“基准 P95”；没有基准时显示“未测”。真实 P95 目前尚无产品内持久化基准接口。

字段修复验证：`tests.test_decision_inference + tests.test_decision_api + tests.test_decision_chat_commands + tests.test_migrations_discipline` **64/64** 通过，覆盖旧值迁移、迁移幂等、探测写入单独耗时字段且不修改 P95、聊天推荐不把探测耗时标成 P95。前端决策目录定向测试、typecheck、ESLint 与 production build 通过。

脚本随后增加了对全部合成提示的审计原文检查，再用 `--samples 5` 复跑：probe healthy、生产 300ms 回退为 timeout、5 次中 4 次合法/1 次非法、P95 5,795ms、审计 7 条且所有提示原文均未出现。脚本因未满足全样本合法和 300ms P95 条件而按设计返回非零状态。
