# T07-2 第一批：候选过滤与无@只读判定

2026-11-30。完成结构化判定服务子合同，没有接消息入口、持久路由任务、自动接单或预算调度。所有结果均 `executable:false`，不创建GroupRequest/ChatRun/WorkItem，不改变规则hit_count，不修改旧私聊可选模型设置。没有生产迁移、重启、提交或真实付费模型调用。

## 复用与文件边界

复用 `group_policy.dispatch_policy` 的三模式/提及/跟进优先级，`group_dispatch` 的当前策略和规则锁，`can_invoke_group_agent` 的当前群/工作区/Agent owner授权，以及应用自有模型连接/群模型授权的版本合同。旧 `decision_inference` 的 `_eligible_model`/`_completion` 绑定旧私聊DecisionModel与自定义URL，群逻辑不调用它们。

在 `decision_inference.py` 末尾增加 `infer_group_route` 和严格JSON schema，复用已经受控的 `group_openai_responses._invoke` 固定OpenAI/无工具/禁重定向/禁环境代理/限响应传输。群推理输入最多32KiB，单次输出至多1024 tokens且不超过owner授权budget；不进行云回退或逐个询问候选。

只修改 `backend/services/group_dispatch.py`、`backend/services/decision_inference.py`，新增 `backend/tests/test_group_dispatch.py` 与本总结。没有修改group_chat_api、group_conversations、schema、main或其他代理负责的准入/worker文件。

## 判定合同

`route_group_message(session_factory, conversation_id, message_id, actor, routing_agent_id=None)`：只接受当前已鉴权人类作者的同群已发送消息，禁止把另一人的消息改记为当前caller。Agent/系统消息直接no_action，不递归路由；人@人不分给Agent。消息冻结策略与当前mode/revision不同则policy_changed，不能事后用新策略启动旧消息。

mention_only无明确Agent目标时no_action。附件消息先waiting_material，不能用文件名代替内容或忽略附件。已关联群请求的引用返回followup_pending交T07-3处理，suggest仍needs_confirmation；显式Agent提及仅返回当前合法目标，不调用路由模型，suggest同样待确认。

候选每次须满足当前群成员、chat grant、Agent拥有者当前授权、有效模型grant、同workspace/同owner连接、catalog_verified与双方版本一致；disabled/archived/offline等状态不入选。最多读取100个群Agent、保留26个合格候选、100条规则，超限明确routing_limit，不静默截断后作判断。候选仅包含 Agent ID、当前实际支持的固定文本输入输出、空工具/资源范围；不发送 Agent 名称或职责描述，chat grant 不代表可向其他拥有者的模型连接披露这些元数据；不发送系统提示、role_def、custom_env、CLI配置或owner私有凭据/路径。catalog资格不等于真实运行资格，候选明确标记catalog_eligible_only。

当前GroupPolicy尚无持久routing_agent_id，本批通过显式服务参数保留这个边界；未配置返回routing_not_configured，配置对象不再可调用则router_unavailable，不擅选第一个Agent。下一批需接真实群配置与预算后才能调用此服务。

模型结果严格限定六种intent：answer/task/followup/clarify/material/no_action；字段固定为intent、candidate_ids、rule_intent、request_id、reason、required_resources。未知字段/目标/请求/规则均invalid_decision；普通聊天no_action无负责人，多个候选或缺负责人转clarify；请求项目/文件/工具等额外资源转needs_resources，不借用Agent owner权限。匹配显式保存的群规则时按优先级选择当前授权目标，最高优先级仍多目标则clarify，不靠模型置信度放行。

推断前后分别创建短Session并锁定当前读；外部调用期间没有数据库锁或ORM对象。调用后完整比较caller成员/工作区代次、策略、来源内容/引用/提及、合法候选、model/chat grants和规则快照。连接轮换、撤权/重授、成员退出重加、策略或来源变化都丢弃旧结果。当前成员已失权按权限边界404，其他快照变化返回authorization_changed。上游不可用返回routing_unavailable，错误不包含原异常或密钥。

## 验证

真实随机 `af_test_*` MySQL，使用既有Python及已授权runner；模型目录与推断用明确fixture，不使用旧私聊模型或真实API凭据。

RED：`tests.test_group_dispatch.GroupDispatchTests.test_current_candidates_structured_once_and_no_side_effects`，1项/26.254s，ImportError缺少route_group_message。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_dispatch -v
Ran 8 tests in 89.397s
OK (exit 0)
```

覆盖一次结构化调用、合法候选/私有配置排除、无写入副作用、旧私聊入口零调用、人@人/mention_only/Agent消息排除、未配置/无候选/服务故障、普通聊天/歧义/非法目标/额外资源、真实作者、策略冻结、规则目标撤权、连接轮换。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_dispatch.GroupDispatchTests.test_attachments_wait_and_explicit_suggest_never_calls_router tests.test_group_dispatch.GroupDispatchTests.test_policy_edit_and_member_rejoin_during_call_never_publish_stale_choice tests.test_group_dispatch.GroupRoutingInferenceTests tests.test_group_routing_rules.GroupRoutingRulesTests.test_rule_remains_visible_but_ineligible_after_agent_grant_revoked tests.test_group_routing_rules.GroupRoutingRulesTests.test_stale_repeatable_read_snapshot_cannot_save_revoked_agent tests.test_decision_inference.DecisionInferenceTests.test_unbound_model_does_not_make_request tests.test_decision_inference.DecisionInferenceTests.test_valid_distribution_can_choose_non_least_loaded_candidate -v
Ran 8 tests in 33.169s
OK (exit 0)

python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_dispatch.GroupDispatchTests.test_existing_request_reply_keeps_confirmation_gate_without_inference -v
Ran 1 test in 22.563s
OK (exit 0)
```

补充附件等待、显式suggest、推断中策略编辑与成员重加、专用传输/schema/输入限额、旧请求引用确认要求；同时定向回归2项群规则与2项旧私聊推断。累计13个新专项+4个旧回归，分批通过，不声称一次命令17项。最终py_compile与目标diff-check exit0。

## 尚未接通

routing Agent持久配置、路由请求账本与幂等、调用预算/并发控制、真实路由模型成功、冻结评测集的普通聊天/任务识别校准、自动派发与确认UI、材料解析scope、跟进合并均待后续。普通聊天正确分类目前是严格输出合同和fixture证据，不能替代真实模型质量评估。T06预算与执行接线完成并通过门禁后再启用，不能将本片服务测试通过计为无@自动接单端到端可用。

## 独立复审后的两项修复

`mention_all` 保存的展开通知成员不能视为用户逐个点名。当前三种模式下均返回 `no_action/all_mention_pending`，不推断、不创建请求、不选择负责人；未来广播派发需独立预算/确认合同。策略版本检查仍在其前面。

候选不再发送任何 Agent 名称/description，仅发送 ID 和代码确定的固定能力；将来若需要职责匹配，应新增明确可共享的能力画像授权，不能借 chat grant 导出 owner 元数据。本片没有引入或复用私有提示词。

RED：新增两项真实 MySQL 测试，修正测试夹具必填字段与转让路由后，精确得到 `explicit != no_action`，以及 Alice 私有名称/description canary 出现在 Bob 路由模型 HTTP 正文；2 项失败/28.153s。首次夹具运行的 NOT NULL 错误不算产品缺陷。

HTTP 正向使用 `httpx.MockTransport` 接受真实适配器构造的固定 Responses 请求并返回结构化判定；不是实际付费模型调用。测试建 Alice/Bob 各自拥有的私有 Agent 与应用模型连接，Bob 路由 Alice 候选；同时检查工具为空、不存储、候选均保留而所有私有元数据 canary 均不在 HTTP 正文。

GREEN（真实随机 af_test MySQL，既有 Python 和 runner；凭据仅从环境文件读取、不输出）：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_dispatch.GroupDispatchTests.test_mention_all_with_callable_agents_does_not_dispatch_or_infer tests.test_group_dispatch.GroupDispatchTests.test_other_owner_private_metadata_never_reaches_routing_http tests.test_group_dispatch.GroupDispatchTests.test_human_mentions_mention_only_and_agent_messages_never_infer tests.test_group_dispatch.GroupDispatchTests.test_attachments_wait_and_explicit_suggest_never_calls_router tests.test_group_dispatch.GroupDispatchTests.test_rule_target_rechecked_and_policy_rule_changes_fence_result -v
Ran 5 tests in 71.900s
OK (exit 0)
```

目标 py_compile、git diff --check exit 0。只改 group_dispatch、专项测试和本总结；未改 decision_inference 或共享消息/API 文件。真实模型质量与全链路自动派发仍待后续，不因本次修复升级状态。
