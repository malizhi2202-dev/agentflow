# Multica 功能对齐实施记录

依据：docs/multica-functional-alignment.md、docs/resource-relationships.md，以及用户要求完整对齐功能与执行链。

现有工作区包含多轮用户授权的未提交修改，原地继续，保留这些修改；不复制到缺少这些修改的新工作树。未修改对标仓库。

## 实施顺序

1. 运行身份与动态授权：沿用发起人，停用账号和撤回公开后拒绝执行；补执行链回归测试。
2. 任务触发：创建、改派、状态、受理使用一致规则；默认自动派发，显式先不开工仍可用；去重与自循环限制。
3. 持久执行：队列领取、重启恢复、并发、取消、失败重试与结果回写。
4. Agent 上下文：挂载技能文件、工具、资料、记忆、MCP、运行配置进入实际执行。
5. 对话：服务端项目归属、历史上下文、个人隔离、停止重试与任务通道工具。
6. 团队闭环：领导者派发、子任务汇总、成员评论唤醒、状态推进。
7. 自动选择与场景：授权候选、明确提及、场景输入输出与运行记录、自动化触发。
8. 决策模型：真实推理适配、用途、置信度、回退和审计。
9. 前端接线、浏览器验证、整体回归及差距复核。

## 证据记录

- 步骤 1：新增三个回归测试，修正测试数据后观察三项预期失败；修正 worker 使用 run.originator_id，并实时检查账号、Agent 和任务访问权限；三项测试通过。
- 联合运行 test_v25_assign_run 遇到 TestClient 路径长时间无输出，已中断该次进程；不得声称此模块通过。后续改用服务层测试隔离故障并复查运行环境。
- 尚未完成步骤继续保留，不能把首个修复算作完整对齐。
- 步骤 2 进展：受理且可执行的直接/团队指派默认入队；显式 start=false 保留停车；backlog 无隐式运行；相关服务层与路由直调 17 项通过。
- 步骤 4 进展：角色/SOP、挂载技能正文进入提示词；附属技能文件增加受授权的 read_skill_file；撤回公开后重新调用不再载入该技能。MCP 与 CLI 配置真实注入尚未完成。
- 步骤 5 进展：对话加入当前会话最近 40 条已完成消息（正文总量上限 48000 字符）；项目归属迁移 054、每次读取项目权限、项目会话筛选；前端可选择对话 Agent 并恢复自己的项目历史，切换上下文后丢弃旧请求回调。
- 新增停止/重试服务与端点，前端执行日志接线；停止排队运行保留任务，重试新建运行保留原失败记录。运行中停止当前只阻止后续结果/动作回写，尚未中断底层模型/CLI。
- 修复公共 Agent 列表/详情泄露 custom_env、MCP 和命令参数；增加凭据不外泄回归测试。
- 修复 provider 的 ValueError 被包装成 done；解析失败也返回 error，防止任务误报成功。
- 沙箱限制已由最小 FastAPI TestClient 复现：沙箱内挂起，沙箱外返回 200。已获沙箱外测试授权。
- 全量回归未通过：后端 823 项，12 failures、27 errors、6 skipped（部分测试运行后代码继续有修复）；前端 285 项，185 通过、100 失败。日志分别为 /tmp/agentflow-alignment-backend-tests.log、/tmp/agentflow-alignment-frontend-tests.log。失败涉及 MagicMock 对新增上下文字段不兼容、权限夹具缺少真实负责人、旧团队/小队分离界面断言以及迁移等问题；未逐项完成归因，不能称为全量通过或全部属于旧问题。
- 对话工具增加创建并执行任务、指派已有任务，复用任务端点的用户权限和持久队列；授权 Agent 目录返回职责与描述，用于自然语言选择。显式 execute=true 才把新任务受理为 todo；无负责人拒绝立即执行；私有他人 Agent 在写任务前拒绝。不是另做一个绕过权限的调度入口。
- worker 领取时重新检查可执行状态与受理状态；任务暂停后取消旧队列运行。项目上下文走与对话相同的实时读取校验，并把 project_id 持久化在任务会话上。
- 本轮最终重点回归：后端公共 Agent/工具/会话/运行身份/CLI/模型异常 41 项通过；前端项目分配、历史恢复、任务属性与运行操作 6 项通过；TypeScript 检查及 git diff --check 通过。完整功能对齐仍未完成。
- Browser plugin not available；使用缓存 Playwright + 本机 Chromium，隔离前端端口 5189，拦截 API 为测试数据。项目列表→未绑定项目→选择公开 Agent→恢复历史→发送消息，验证请求包含 project_id 与 conversation_id；无页面 JS 异常。桌面/手机截图 /tmp/agentflow-project-chat-desktop.png、/tmp/agentflow-project-chat-mobile.png。这是渲染与请求接线验证，不代表真实模型或生产队列端到端通过。
- 浏览器发现并修复项目对话固定高度加选择器导致输入区超出视口的问题，改为 flex 分配剩余空间；窄屏自动收起导航，项目标题允许正常换行。复测 1440×1000 与 390×844 无页面横向溢出，历史恢复与发送通过。

## 2026-11-14 继续执行（目标保持全量对齐与真实验收）

- 上一目标轮为实质进展：新增运行心跳、失联回收和实际取消代码；恢复后先轮询原测试句柄确认已结束，再继续实现，未把中断当作完成。
- 055：运行领取写入 worker_id / heartbeat_at；心跳续约；失联运行结束并保留原记录。Ruling：失联运行可能已经产生外部副作用，标为失败供显式重试，不盲目自动重放；排队运行仍由持久 worker 自动领取。此规则不等于已实现任意执行步骤的无损恢复。
- CLI 取消实际向子进程组发信号并回收；远程 provider 取消后停止等待、丢弃迟到结果，不承诺远程服务停止计费。运行中任务停止、暂停和丢失领取权会停止后续工具调用。
- Agent custom_env / custom_args 进入真实 CLI 子进程，单项 argv 不经 shell，环境不修改服务端 os.environ。
- MCP 使用官方 Python SDK（新增 requirements mcp>=1.20,<2），支持 stdio / Streamable HTTP。真实 stdio 服务验证工具发现、调用、撤权；公共 Agent 不授予拥有者的私有 inline MCP。公开或团队授权的挂载 MCP 按当前调用者解析；非只读调用创建 HumanApproval，批准内容绑定调用参数与配置哈希，审批一次性消费。
- 工具执行前重新加载当前用户并检查 Agent 调用权限；已复现模型生成期间收回权限后仍创建项目的失败测试，修复后回归通过。
- 修复团队迁移在 ORM 建表路径下缺少 visibility 数据库默认值、管理接口 _specs_parent 未定义导致的 500；两项真实接口/迁移复测通过。
- 成功任务无待完成子任务时推进至 in_review，不再永久停留 in_progress；运行成功与任务已验收完成分离。
- 056：Agent 消息保留实际 tool_calls（名字、参数、结果、状态）；任务和对话使用同一记录。补当前项目数字编号和工具参数类型，避免自然语言名称被当成资源编号。
- 本轮中间验证：执行链重点 44 项通过；另一次包含迁移/登录修复 46 项通过；迁移基础 6 项通过。类型检查、编译检查、diff 格式检查通过。后续代码有改动时仍需重新验证。
- 本轮完整回归基线：后端 828 项，12 failures / 19 errors / 6 skipped；前端 285 项，100 失败 / 185 通过。仍有旧夹具、旧页面断言与真实代码缺陷待逐项处理，不能宣布全量通过。
- 新增 scripts/e2e/run_functional_acceptance.py：独立临时数据目录、真实 uvicorn / SQLite / worker / 本机 Ollama qwen2.5:3b，不 mock 模型与 HTTP。覆盖项目上下文、双用户会话隔离、任务派发和结果回写、任务隐私、公开权限收回。失败保留数据现场，成功才清理测试数据；不修改部署数据。
- 真实验收已发现失败，未记为通过：一轮任务回复无权限而没有计算结果；第二轮模型把 Alpha 当 project_id（现场 /tmp/agentflow-acceptance-tizyi4fd），第三轮 provider timed out（现场 /tmp/agentflow-acceptance-a87ip_og）。据日志补项目编号/参数类型，并使 Ollama 实际使用 Agent 的生成预算；正在重新执行相同验收。日志 /tmp/agentflow-real-acceptance.log，服务日志 /tmp/agentflow-real-acceptance-server.log。只有进程退出码和报告共同证明成功后才可更新验收结论。

尚未完成：全部完整回归修复、真实模型完整链与并发/重启验收、团队领导者汇总/唤醒、Agent 自己推进状态时与取消逻辑的区分、运行中断后的分步骤恢复、持久触发去重与并发上限、对话流式/停止/重试、MCP 过程前端呈现、记忆空间实体与实际挂载检索、场景独立运行账本及自动化真实执行、决策模型真实推理与用途介入。此列表不缩减功能清单中的其他要求。

### 首条真实业务链验收通过

- 最终运行脚本退出 0；报告 `/tmp/agentflow-real-acceptance.json` 的 passed=true。本机实际模型仍是 qwen2.5:3b，没有切换成 mock 或更小模型。Agent 的 max_output_tokens=256、temperature=0 经实际请求生效（此用例只要求简短结果）；服务启动完整执行迁移、真实鉴权、数据库与后台 worker。
- 已证明：项目对话恢复正确项目上下文且实际调用 get_project 使用数字编号；Alice/Bob 使用同一公开 Agent 的会话独立，Bob 不能读取 Alice 会话；创建项目任务→自动入队→真实模型返回 42→运行成功→Agent 评论持久化→任务 in_review；私有任务拒绝他人访问；来源撤回公开后拒绝新对话。服务器已正常关闭，成功测试数据已清理。
- 报告旧键 concurrent_user_session_isolation 实际执行了两个独立客户端的顺序请求，**没有证明并发发送**；脚本已将该键更名 per_user_session_isolation，避免误报。多人同时发送和重启恢复仍需独立实际验收。
- 最新配置预算/上下文修复后的重点 28 项通过；此前执行/权限/MCP/恢复组合 44 项通过；迁移基础 6 项通过。未把不同运行相加伪装成一次全量测试。
- 目标保持 active，完整功能清单与完整回归尚未通过，不声明全部对齐或无 bug。下一步优先处理完整回归中的实际缺陷及测试契约，随后团队汇总、自推进状态、并发/去重与对话持久队列，再继续场景/自动化、记忆挂载和决策模型。

### 运行自行提交状态的取消误判修复

- 新增回归并实际观察两个失败：Agent 在本次执行内把任务设为 in_review / done，worker 都把运行误记为 cancelled；不是仅根据代码推测。
- 057 增量迁移记录运行主动请求的任务状态。执行上下文携带 worker 内部 run_id，HTTP 参数不能指定；只豁免本运行主动提交的 in_review / done / blocked，心跳与最终写回使用相同判定。外部状态变更清除豁免，显式停止仍生效。
- 完成任务后实际回复仍写入任务评论；不因 done 状态丢掉交付结果。其他运行与排队任务不会继承该豁免。
- 本次组合回归 42 项通过：执行身份、主动提交状态、外部停止、恢复、真实 CLI 取消、迁移、公开 Agent 工具权限和实际 MCP 服务。日志 /tmp/agentflow-state-intent-regression.log；compileall、git diff --check 通过。仍有 datetime 弃用和 SQLite 资源关闭 warning，未声称 warning 清零。
- 本次为服务层与实际 CLI/MCP 回归，未重新执行真实模型全链验收，未修改部署服务。全量对齐、团队汇总、完整回归等原清单继续保留，不以本次通过替代全量验收。

### 子任务完成屏障与父任务汇总（本轮）

- 对照 Multica `server/internal/handler/issue_child_done.go`：仅非终态→终态触发；done/cancelled 都关闭屏障；所有无阶段子任务结束后一次唤醒；backlog、关闭及人类负责的父任务不自动激活。阶段分组/批量多阶段合并仍未实现，不声明与该文件全部细节一致。
- 实现持久父任务汇总运行及 system 评论，继承父任务的人类归因；支持直接 Agent 与当前团队 leader。按子任务终态进入事件生成稳定 run_id，重复保存不重复派发；重新打开后完成可产生新的汇总运行。父/子运行仍在执行时推迟，运行收尾重新检查。
- 父任务执行时实时检查子任务可见性，携带已授权 Agent 交付评论。汇总提示显式警告取消不代表成功。运行终态与交付评论一起提交，防止先唤醒后保存输出。
- 已观察缺陷测试失败再修复：没有唤醒、没有结果上下文、子任务结果未落账时提前唤醒。最终组合回归 56 项通过（子任务8项、执行身份13项、恢复3项、团队32项），日志 /tmp/agentflow-child-atomic-output.log；额外 diff 检查通过。依旧有弃用/资源关闭 warning。
- 真实服务脚本新增同一链路父任务汇总检查，执行失败：首条项目对话在本机 qwen2.5:3b 超过 provider 120 秒超时，尚未到父任务汇总；日志 /tmp/agentflow-real-child-acceptance.log，数据现场 /tmp/agentflow-acceptance-lzjdfk_7。该真实服务启动早于最后的结果原子提交调整，最新代码未获真实全链证明。
- 验收报告每次启动先写 passed=false，防止失败后误读上一轮 passed=true；本次报告 /tmp/agentflow-real-acceptance.json 为 false。此前成功链路仍是历史证据，不替代本次失败。部署8000服务未修改。
- 待补：阶段实体与屏障、状态提交与通知之间崩溃窗口的重启补偿、队列多进程并发领取/去重、团队动作失败不能继续记录 succeeded、真实模型性能/超时归因和最新版本真实链路复测；完整功能清单继续有效。

### 团队动作的真实完成状态与部分成功（本轮）

- 观察失败测试后修复：worker 在执行团队动作前就提交 succeeded，动作抛错时异常处理因状态非 running 直接返回；现保持 running 至全部动作执行结束。失败记 failed 并保留已交付输出与错误，不误推进 in_review。
- 团队动作阶段沿用 worker 的取消及 run 上下文，主动状态提交不被当作外部取消；生成后再次检查人类账号、Agent 调用权、任务及项目可见性，停用用户不会执行后续动作。
- 每项成功的创建/指派动作独立持久派发，后续动作失败不让已创建子任务永远搁置。收据重放能修补已提交但未派发的窗口；派发 run_id 绑定动作键，数据库唯一约束避免同一动作重复运行。观察并修复“重放已成功动作又产生第二次运行”的失败用例。
- 当前组合 62 项通过：执行身份/状态/动作失败/撤权、子任务屏障、失联恢复、团队、真实 CLI 取消。日志 /tmp/agentflow-team-action-regression.log。compileall、diff 检查通过，未宣称完整回归通过。
- qwen2.5:3b 真实短请求 max_tokens=16 在 6.59 秒返回 42，证明模型当前可达；未据此宣称长提示性能合格。最新代码完整真实业务链正执行，日志 /tmp/agentflow-real-latest-acceptance.log；退出结果未确认前不记通过。

### 真实运行进一步暴露的问题与修复

- 最新真实链路退出 1，现场 /tmp/agentflow-acceptance-_avpu5f7，日志 /tmp/agentflow-real-latest-acceptance.log。项目名称正确，但 Bob 的“只回答数字2”被误解成查询任务；子任务输出混有无效 tool_call；父任务运行实际启动却没有正确汇总。不将可启动等同于功能正确。
- 原脚本只检查第二用户会话独立、输出包含42，业务断言过弱。现收紧为指令要求的精确结果；旧进程执行的是收紧前的代码，且仍失败，因此不存在最新严格验收通过的证据。
- 数据库证明父任务运行摘要仍是触发说明、conversation_id 为空。根因：system 唤醒评论与 Agent 交付评论共用 source_run_id，add_comment 去重返回且不提交，随后 refresh(run) 丢弃了待写回复。新增 autoflush=False 的真实 Session 回归先观察失败，再分离 trigger 标识并显式提交运行回复。
- 工具协议解析同样观察四个失败：含空 tool_call/混合字段/无效参数的 JSON 被当作普通成功回答。现明确返回协议错误，不误报 done；普通文本和不含工具字段的 JSON 仍正常。模型如何稳定选择正确工具仍未解决，后续需完整工具调用与真实模型验收，不能用报错代替业务完成。
- 工具协议/公共Agent/运行适配21项通过；随后包含团队与父任务修复的最终组合仍在运行，日志 /tmp/agentflow-team-and-protocol-final.log。最终运行结束后补结果。
- 最终组合进程退出0：84项通过（/tmp/agentflow-team-and-protocol-final.log）；compileall 与 git diff --check 通过。真实模型严格验收仍未通过，完整回归与其他功能清单保持未完成；本轮无后台验收进程遗留，未重启部署服务。

### 原生模型工具协议接线（本轮）

- 真实失败显示普通文字 JSON 协议不可靠，核对 Ollama 官方 tool-calling 文档后，将 OpenAI-compatible 的 openai / ollama / deepseek 接入原生 tools / assistant.tool_calls / role=tool / tool_call_id 协议。CLI 和其他适配器保留原路径，未宣称全部 provider 已对齐。
- 模型调用唯一入口新增可选 tools；兼容传输保留 null content 下的工具请求，校验参数对象、调用标识、数量、截断/拦截结果。原生调用不再把工具目录和“输出自定义 JSON”同时塞进普通提示词。
- 同轮多个工具请求逐项执行、逐项重新鉴权，保留原生 ID 到消息轨迹；去重与总调用上限在服务端执行，超过上限提供工具错误结果，后续请求禁用工具。汇总所有模型轮次 token，而非只记录最后一轮。
- 新原生传输3项与真实数据库消息接线1项先观察失败后修复。组合25项通过，另批量调用/重复/额度测试1项通过；日志 /tmp/agentflow-native-loop-green.log、/tmp/agentflow-native-batch-test.log。
- 最新代码真实服务验收启动，日志 /tmp/agentflow-native-real-acceptance.log，数据 /tmp/agentflow-acceptance-b8e3aapq。使用原 qwen2.5:3b、严格结果断言，未确认退出前不能记通过。未修改部署服务。
- 原生链路第一轮退出1（/tmp/agentflow-native-real-acceptance.log）：项目上下文正确、Bob精确返回2、真实子任务返回`17 + 25 = 42`且待审核。该输出符合“直接回答计算结果”，原脚本要求字符串恰好42过严；修正为只接受42或完整正确算式，仍拒绝含42的任意段落/工具JSON。不是把错误输出改成通过。
- 工具参数目录新增必填参数及任务状态/负责人类型枚举，服务端权限入口不变。新增必填契约测试先失败后通过。当前组合90项通过，日志 /tmp/agentflow-native-final-regression.log；编译和diff检查通过。
- 真实验收v2增加“Bob通过原生工具实际创建项目”，必须有带调用ID的成功工具轨迹、数据库项目归Bob；不仅检查文字声称成功。进程 /tmp/agentflow-native-real-acceptance-v2.log 正在执行，完成前不记通过。

### 参数契约与完整回归夹具修复（本轮）

- 恢复并轮询原生真实验收v2原句柄，确认终态退出1后才继续，不因观察超时重启。现场 /tmp/agentflow-acceptance-uzb7ifpn；模型对话正确返回2，但计算任务误调用场景并带入无关说明，未到父任务和原生创建项目检查；不放宽此业务错误。
- 参数校验先观察6个子用例失败：bool/float被int()映射到资源编号，写接口把类型错误/未知参数静默转换或忽略。现执行前按工具声明的必填/类型/枚举及拒绝未知字段校验；不回显可能含凭据的错误值。_id 不再把bool/float当编号，合法十进制编号字符串仍可解析。参数/原生工具/公共Agent/模型运行/MCP组合33项通过，日志 /tmp/agentflow-tool-arguments-green.log。
- 完整基线中的对话测试重新观察2 failures/4 errors及round6的3 errors。换成隔离真实SQLite、autoflush=False、真实Agent/Conversation/Message，只有模型IO与埋点被替换；原占位pass改为真正验证会话和消息落库。提示词断言同时要求角色/SOP生效；provider解析失败要求error，不能要求假done。三个模块43项通过，日志 /tmp/agentflow-real-db-chat-regression.log。
- 新完整后端回归已启动，独立临时数据库并执行完整迁移；日志 /tmp/agentflow-backend-latest.log。启动后保持实现代码不变，待原句柄终态后归因下一批失败。完整回归尚未通过，完整功能清单仍有效。

### 执行日志接入真实工具轨迹（前端）

- 后端完整回归原句柄33590确认仍运行，期间未修改后端实现。前端任务日志补实际Message.tool_calls：按调用顺序显示功能、成功/失败/待审批，错误原因直接可读；参数、结果和调用ID按项折叠，长结果在有边界的区域滚动，不再只有最终回复。
- 父任务屏障的 children-* 运行标为“子任务汇总”，不混同普通自动派发。保持在现有执行日志区域，未新增大面板。
- 扩展原任务详情用例并先观察失败，再接组件；任务详情4项通过（/tmp/agentflow-tool-log-ui-green.log）；TypeScript检查通过（/tmp/agentflow-tool-log-typecheck.log）。
- Browser plugin not available；使用缓存Playwright和Chromium、独立前端5189、受控API数据，验证任务→运行日志→工具详情→键盘Enter收起，成功/失败/待审批与长结果均呈现。桌面1440×1000、窄屏390×844均无横向溢出、无页面异常。日志 /tmp/agentflow-tool-log-browser.log，截图 /tmp/agentflow-tool-log-desktop.png、/tmp/agentflow-tool-log-mobile.png，均已实际查看。此为渲染/交互验收，不冒充真实模型执行验收。
- 静态检查另发现TaskDetail切换任务时未取消旧请求，可能被迟到的详情或运行消息覆盖；保留为下一项必须修复的功能缺陷，未据当前截图宣称任务详情全部正确。
- 新完整后端回归已确认原句柄终态退出1：870项，16 failures / 3 errors / 6 skipped，用时333.285秒（/tmp/agentflow-backend-latest.log），现场 /tmp/agentflow-full-regression-f4bn30b_。并非全绿；旧828项的12 failures/19 errors不能继续作为最新计数。
- 最新失败逐项定位：聊天API夹具缺真实Agent导致6项404断言失败；任务状态仍有旧“越级禁止”断言；团队/小队与负责人夹具没有有效所有者/可指派用户；取消测试仍用未受理任务；回滚测试假定最新迁移支持down而当前明确拒绝；up迁移自动DELETE仍触发破坏性SQL门禁。后续需逐项修复/更新正确契约，不能删测试或放宽权限换全绿。
- 本轮UI浏览器进程退出0，独立5189 Vite已正常终止；生产5173/8000未重启。编译、diff检查通过。没有后台完整回归进程遗留。

### 团队指派与任务详情隔离（继续对齐）

- 更正上轮归因：小队指派失败并非都来自夹具。路由只接受数字编号，而服务层支持 slug；团队非拥有者成员查询另有 `in__` 拼写错误，真实请求可产生500。新增真实登录/数据库回归后，修复 slug 解析与成员查询；未知或他人私有小队统一404，先鉴权再报告归档状态。仅 owner/member 可通过团队成员校验，旧 view 不获得指派权限。
- 既有小队回归先失败；新增成员/私有归档用例同样先失败后修复。最终团队指派、看板、团队组合57项通过，日志 /tmp/agentflow-assignment-permissions-final.log。包含非成员/view拒绝及不创建子任务断言。
- 新迟到响应回归先复现失败：任务5刷新未返回时进入任务6，旧结果覆盖任务6，草稿也留存。任务详情按当前用户及任务编号隔离组件状态，刷新取消前批请求且丢弃已取消结果；团队名单读取补过期保护和失败处理。5项详情回归及TypeScript检查通过，日志 /tmp/agentflow-task-switch-green.log、/tmp/agentflow-task-switch-types.log。
- Browser plugin不可用，复用缓存Playwright在独立5189服务复测既有执行日志交互；桌面/窄屏无横向溢出、无页面异常，工具详情键盘展开收起通过，日志 /tmp/agentflow-task-switch-browser.log。此浏览器脚本使用受控API，任务切换竞态由延迟响应单测验证，不冒充真实服务/真实模型全链验收。
- 完整870项回归未重新执行，不能把本次57+5项通过称为完整通过；真实模型严格业务验收仍未通过。聊天API夹具、迁移纪律/回滚契约等原失败清单以及完整功能对齐继续保留，生产5173/8000未重启。

### 启动迁移安全、回滚契约与真实登录回归（本轮）

- 上轮为有效进展，本轮继续原完整目标。迁移纪律及新增启动保留用例先观察2项失败：044启动迁移自动删除测试团队。现保留044账本槽位为空操作，将已知测试数据清理移至显式维护服务和 scripts/cleanup_known_test_teams.py；默认预览，--apply才提交，异常回滚，不在启动时清理业务数据。已有044不会被重新执行或改写账本。
- 清理仍检查既定slug、名称、暂停状态、无leader、无资产/任务/项目负责人引用；新增人类成员后不再视为空测试团队。该保护用例先失败后修复。隔离SQLite实际执行CLI预览→apply→再次apply，证明预览不改数据、真实团队保留、重复清理无副作用，日志 /tmp/agentflow-maintenance-cli.log。未对部署数据库执行清理。
- 回滚测试原先误把所有新迁移视为已登记down。改为对明确支持的026–037发布批次验证完整逆序回滚/重放，另对当前全量版本验证拒绝回滚后schema/data/ledger逐项不变；不添加可能破坏数据的虚假down。迁移/团队/回滚组合54项通过（/tmp/agentflow-migration-safety-final.log），仍有日期弃用和SQLite资源关闭warning。
- 聊天API集成模块移除全局debug身份和未落库MagicMock Agent。逐项真实登录、真实SQLite Agent/Conversation/Message；模型/服务响应仅在路由映射用例中替换。缺失Agent要求404且服务未调用；跨用户及管理员读取其他用户私密会话均验证真实服务隔离。29项通过，/tmp/agentflow-chat-api-green.log。
- 取消测试补已受理任务及有效发起人；七状态路由测试验证直接完成、无依据警告、状态历史及重新打开，而非旧“越级禁止”。协作/执行身份/真实CLI取消组合47项通过，/tmp/agentflow-collab-contract-final.log。
- 指派夹具补真实可调用Agent和用户后，新增断言又发现实际缺陷：start=true被拒绝时assign()已经提交负责人/通知。现人类负责人及未受理/非可运行状态的显式开始在任何写入前拒绝；拒绝后负责人和运行均不改变。指派/小队/看板41项通过，/tmp/agentflow-assignment-atomic-green.log。
- 编译及diff检查通过。新完整后端回归启动于隔离现场 /tmp/agentflow-full-after-safety-2o23kln9，日志 /tmp/agentflow-backend-full-after-safety.log；完整前端回归日志 /tmp/agentflow-frontend-full-current.log。等待原进程终态后记录准确计数，不把局部通过记为完整通过。
- 6项旧HTTP集成用例固定探测8800、使用旧X-User-Id，且吞掉包括鉴权失败在内的所有探测异常后skip；必须迁至隔离真实服务及真实登录再验收。现有跳过不作为通过证据。真实模型严格业务链、完整功能清单保持未完成；部署5173/8000未重启。

### 本轮完整回归终态

- 后端原句柄73430确认终态退出0：877项，0 failures / 0 errors / 6 skipped，用时372.033秒；实际执行通过871项，6项旧8800端口HTTP用例仍跳过。日志 /tmp/agentflow-backend-full-after-safety.log。此结果替代870项16 failures/3 errors作为最新后端基线，但不等于无缺口验收。
- 前端原句柄17681确认终态退出1：31文件中13失败/18通过；286项中100失败/186通过，用时234.99秒，日志 /tmp/agentflow-frontend-full-current.log。失败含隐藏分页面板未先切换、旧团队/小队双入口、手填Leader、已删除说明文案等断言，也仍须逐项检查真实功能缺陷，不能统称为旧测试或删测试换绿。
- 接续事项：迁移6项HTTP旧用例至隔离真实服务+实际登录；修复前端100项失败对应的真实缺陷和过时契约；仍未通过的真实模型严格链路，以及原9类完整功能/并发/重启/权限/场景/记忆/小模型的未验证项全部保留。
- 本轮未重启部署服务、未执行部署库清理、未提交或发布；无新后台回归进程遗留。完整目标保持进行中。

### 前端管控页与侧栏实际交互（本轮继续）

- 上轮为有效进展；原完整目标不变。本轮先修正管控页测试未进入对应分页签的问题，16项基线由13失败收敛为5失败；剩余为旧维护研发说明、同名定位及隐藏页重复计数。保留RSI确认原因/精确提交/失败透传、调度事实、多标签域树等真实行为断言，不恢复用户要求删除的说明。
- 新键盘回归先观察失败：所有tab均进入顺序焦点，方向键不切页。管控分页签新增单一Tab入口、左右循环/Home/End、焦点与aria-selected同步、对应页面切换；单次只呈现一个tabpanel。
- 侧栏测试仍要求旧六组、独立工作流/回放/集成/团队小队双入口，更新为当前七组及统一团队、场景入口；保留用户管理/审计权限过滤、告警角标、折叠导航和旧路由回退。两项已退场页面不再作为可导航页测试，改以缺席断言锁定。审计夹具补真实stats形状，新增点击页面后不出现错误边界断言；首次“绿但AuditLog崩溃”的弱证据未作为完成依据。
- 浏览器截图暴露调度页仍铺六块研发需求说明，并声称未实际验证的重试/并发政策。新增产品文案与事实回归先观察4项失败，再移除静态政策块，改成接口副本/队列/租约有效期/活跃循环/调和退避/采样时间及租约列表。无数据有明确提示，真实0是有效空态；不伪造配置字段。配置能力本身未据此宣称实现。
- 最终两模块47项通过，/tmp/agentflow-control-facts-final.log；TypeScript通过，/tmp/agentflow-control-facts-types.log；无React渲染异常日志，diff检查通过。未重跑完整前端，不能把上轮100失败直接换算为剩余数量。
- Browser plugin not available，使用缓存Playwright/Chromium及独立5189服务、受控API验证：真实键盘方向/Home/End/循环焦点、唯一可见分页、事实展示、维护空态；桌面1440×1000与窄屏390×844，无页面异常，窄屏管控页无横向溢出。日志 /tmp/agentflow-control-facts-browser.log；最终截图 /tmp/agentflow-control-keyboard-desktop.png、/tmp/agentflow-control-facts-mobile.png 均已实际查看。这是前端渲染验收，不冒充真实后端/真实模型验收。
- 待续：其他前端失败逐项归因；RSI等其他页面仍存在研发说明需清理；6项真实HTTP旧用例、真实模型严格链路、完整9类功能/并发/恢复/权限等原缺口继续保留。本轮无后端实现变更；生产5173/8000未重启。

### HTTP渠道验收与自动改进状态（继续对齐）

- 将6项固定8800端口/旧身份头的跳过用例迁至随机本地端口、真实uvicorn HTTP、真实登录Cookie和隔离数据库；当前该类扩展为11项全部通过，日志 /tmp/agentflow-http-current-final.log。额外验证匿名X-User-Id不能绕过登录、禁用渠道不能被测试重新激活、更换凭据回到待检测。此HTTP用例关闭lifespan并替换模型生成，不能等同真实模型/完整启动验收；运行埋点仍写隔离真实数据库。
- 新回归实际发现连接测试原先仅获取渠道元信息就标成功。Telegram改为只读getMe检测（https://core.telegram.org/bots/api#getme），校验返回机器人身份，超时和凭据错误返回脱敏提示；未实现检测的适配器明确返回不支持并保持原状态。禁用渠道检测拒绝，更换凭据失效旧检测状态。组合101项通过 /tmp/agentflow-channel-lifecycle-final.log，随后包含匿名身份头回归的11项HTTP再次通过。网络传输被模拟，未使用真实Telegram凭据；其他渠道检测及Webhook发送人身份验证仍待实际对齐。
- 自动改进页移除需求编号/白名单/转换层等研发说明，保留真实修改范围、受保护路径和带原因的停用确认。新增回归发现总闸关闭时子项仍显示运行中；现区分单项配置与生效状态，显示全局已暂停。管控与侧栏48项通过 /tmp/agentflow-rsi-state-copy-final.log，TypeScript通过 /tmp/agentflow-rsi-state-copy-types.log。
- Browser plugin不可用，使用缓存Playwright和独立5189、受控API验证停用原因必填、精确POST、状态更新、桌面和390px窄屏无横向溢出及页面异常；/tmp/agentflow-rsi-state-copy-browser.log。截图 /tmp/agentflow-rsi-copy-desktop.png、/tmp/agentflow-rsi-copy-mobile.png。5189已停止，生产5173/8000未重启。
- 新全量后端 /tmp/agentflow-backend-full-http-probe.log 被SIGTERM终止，退出143、无汇总，不能记为通过，原因尚未确认。仅确认终态后重跑诊断版 /tmp/agentflow-backend-full-http-diagnostic.log，记录逐项测试及SIGTERM堆栈；仍待原进程终态。
- 知识库当前13项测试全部失败 /tmp/agentflow-knowledge-current.log；存在旧权限矩阵/需求说明和未切分页签等契约，尚未全部更新。另以延迟响应测试实际复现3项资料源竞态：切换Agent后旧成功覆盖新列表，旧失败清空新列表，以及加载期间残留旧资料。列表读取新增请求序号和Agent/标签上下文，旧结果不再覆盖当前列表；验证结果另记。不据此宣称资料源全部写操作/用户切换隔离已完成。
- 完整前端尚未重跑，不能用局部通过换算剩余失败数。真实模型严格业务链、全部9类功能与决策小模型应用仍未完成；没有提交、发布或修改部署库。

### 本批验证终态

- 诊断版全量后端原句柄22422终态退出0：885项，0 failures / 0 errors / 0 skipped，用时366.491秒，/tmp/agentflow-backend-full-http-diagnostic.log。原6项HTTP跳过已消除。本次未复现SIGTERM，先前中断原因仍未知，不能称已修复中断原因。
- 资料源迟到响应新增3项先失败后通过，与请求缓存4项组合7项通过；/tmp/agentflow-knowledge-races-red.log、/tmp/agentflow-knowledge-races-green.log。TypeScript退出0，/tmp/agentflow-knowledge-races-types.log。
- 资料源竞态、请求缓存、管控和导航四模块组合55项通过，/tmp/agentflow-alignment-current-frontend.log；完整前端未重跑，知识库13项旧契约及其他失败仍待逐项处理。资料源写操作迟到回传、用户切换等未据本批读取竞态测试宣称全部隔离。
- 自动改进最终桌面/窄屏截图均实际查看，停用原因确认和状态展示验证范围维持受控API。diff检查通过，生产服务未重启。后端测试全绿不替代真实模型严格链、全部功能及真实外部渠道验收；完整对齐目标保持进行中。

### 知识库交互契约与资料源安全（本轮继续）

- 上轮为有效进展。将知识库测试从已删除的常驻权限矩阵/范围选择框/未接入长说明改为当前分页签操作；保留成功/错误反馈、上传/创建拒绝、搜索、不伪造文档及配置不回显的行为断言。更新契约后12项通过，新增门禁用例真实失败：顶部添加入口在未选择Agent时仍可用。现禁用入口并在提交处理二次检查Agent；知识库与读取竞态组合16项通过，/tmp/agentflow-knowledge-contract-red.log、/tmp/agentflow-knowledge-contract-green.log；TypeScript退出0，/tmp/agentflow-knowledge-contract-types.log。
- 实际发现后端安全缺陷：自定义/嵌套配置可带凭据但只有password/api_key被遮盖；其他用户可向任意私有Agent挂载资料，公开Agent同样被当成可修改；不存在的Agent也接受资料。新增4项真实登录/SQLite回归全部先失败，再在资料源CRUD、测试、上传、状态入口检查Agent归属，配置默认序列化全部遮盖。保留内部mask_secrets=False及实际存储配置；公开可调用不授予修改他人Agent配置权限。
- 首次上传失败复现夹具未隔离上传路径，生成一个probe.md并启动异步处理，暴露无表/连接已关闭日志。已删除精确匹配本次内容的测试文件，夹具将上传目录改为临时目录并替换异步处理边界后重新获得4项业务失败，再修实现；未对部署库执行清理。当前上传目录无新增未跟踪文件，不将首次夹具噪音当作产品修复证据。
- 安全4项通过 /tmp/agentflow-knowledge-security-green.log；最初组合命令误写不存在的test_team_agent_actions，31项中1项加载错误，不记通过。修正为实际协作模块后，资料源安全/Agent字段/公开Agent工具/协作59项通过，/tmp/agentflow-knowledge-security-regression-final.log；仍有datetime与SQLite资源warning，未宣称零warning。新后端变更后尚未重跑全量，885项全绿属于上一批基线。
- 完整前端原句柄44553已终态退出1：32文件22通过/10失败，289项247通过/42失败，用时171.92秒，/tmp/agentflow-frontend-full-knowledge.log。此为实测新计数，不用局部通过推算。失败分布：自动化8、Agent配置2、团队11、对话语义10、Agent详情1、技能文件1、运行时发现1、页面契约3、工作台4、项目详情1。仍需分别核查实际功能，不能全部归为旧测试。
- Browser plugin not available，使用缓存Playwright、独立5189和受控API验证未选Agent添加禁用、选择后启用、连接测试失败反馈、添加弹窗、23项目分页及搜索重置、分类切换、产品文案。桌面1440×1000/窄屏390×844无页面异常与整页横向溢出，Agent选择框完整可用；/tmp/agentflow-knowledge-browser.log。首次窄屏截图在侧栏收起动画中，改为等待侧栏实际48px后重拍，最终 /tmp/agentflow-knowledge-desktop.png、/tmp/agentflow-knowledge-mobile.png 均已查看。这是模拟API的前端验收，非真实外部连接/真实模型验收。
- 仍保留资料源写操作迟到回传、跨用户前端状态、外部源真实连接检测/安全访问、空间真实内容及公开挂载实时撤权等完整缺口；当前项目空间只是可见项目映射，公共分类不是文档功能。没有重启生产5173/8000，没有提交或发布。真实模型严格链与原9类完整目标继续进行。

### 统一团队真实交互与任务列表（继续对齐）

- 上轮为有效进展。本轮针对11项旧团队测试失败核查真实实现：旧测试依赖已删除的团队/小队双tab、手填用户与Leader编号、工作流资源和抽屉。改为统一团队详情分区及用户/Agent下拉，不恢复已退场功能。保留slug前置拒绝、创建冲突、成员增删、归档门禁、资源类型释放、拥有者转让确认、资源冲突、创建Agent回传团队、领导者规约保存；补任务读取/创建失败与筛选迟到响应的真实回归。
- 更新契约后11项通过，另4项实际失败：转让仍提示降为admin（服务端已是member）；任务请求失败显示空态；创建错误未出现在任务分区；迟到旧筛选结果覆盖新列表。共用safeFetch还丢弃后端detail，新增请求契约1项先失败，非JSON502保留状态码用例正常通过。
- 修复任务读取的加载、失败和清理保护，切换筛选/分页/分区后旧响应不得回写；创建错误在当前分区显示，拥有者转让提示改为成员，当前角色显示中文。safeFetch对字符串detail保留后端原因，非JSON仍安全回退状态码；没有改401身份跳转规则。
- 新增创建成功刷新测试再复现1项失败：同查询URL复用创建前缓存。现成功创建后先invalidateCache再刷新；/tmp/agentflow-team-created-cache-red.log。初步团队/统一团队/请求22项通过，跨团队/异常场景/知识库/导航6模块85项通过；新增创建缓存回归后的最终计数另记，不推算。
- 浏览器先复现单任务分区只用可用宽度53.35%，/tmp/agentflow-team-layout-red.log。网格单子项改为跨满列，成员两块仍保留原布局；窄屏分区入口换行，无需横向寻找。最终桌面及390px窄屏截图 /tmp/agentflow-team-desktop.png、/tmp/agentflow-team-mobile.png 已实际查看。
- Browser plugin not available，缓存Playwright在独立5189、受控API验证25任务分页、失败不伪装空态、创建错误可见、添加成员精确POST、拥有者转让确认、布局与窄屏入口；/tmp/agentflow-team-browser-final.log。最新代码复测 /tmp/agentflow-team-browser-current.log 待原进程终态；不冒充真实领导者派发/模型执行验收。
- TypeScript首次发现测试把Playwright的exact参数用于Testing Library及响应status推导错误，已修正测试。另一次误在仓库根执行npx tsc，与正确检查日志冲突，不记为通过；后续使用frontend内已有./node_modules/.bin/tsc及独立日志验证，最终结果另记。
- 原完整前端289项42失败仍是最新全量基线，不能减去局部结果推算剩余。静态追踪发现共用请求去重可能将同URL不同body的并发写请求合并，作为后续必须复现/修复项。团队成员/资产完整分页与选择器、任务指派完整真实链、原9类功能和真实模型严格验收仍保留，不缩小目标。生产服务及部署数据未变，本轮无后端实现改动。
- 本批终态：6模块86项全部通过，用时62.90秒，/tmp/agentflow-team-final-regression.log；frontend已有TypeScript编译器退出0，/tmp/agentflow-team-types-current.log。浏览器原句柄65858退出0，/tmp/agentflow-team-browser-current.log全部断言通过，无页面异常、无整页横向溢出。异常场景测试仍输出act告警，未宣称零warning。独立5189已停止，生产5173/8000未重启；本批未重跑完整前端或后端。完整目标保持进行中。

### 并发写入与对话异常隔离（本轮继续）

- 上轮为有效进展。本轮共用请求层新增6项失败回归：POST/PUT/PATCH/DELETE同URL并发被合并，相同body的两次创建也只发出一次，HTTP503响应进入5秒缓存导致重试仍拿到失败。写动作改为逐次发送，仅GET保留去重，只有成功响应进入GET缓存。先6失败/6通过，再12项全部通过，/tmp/agentflow-write-dedup-red.log、/tmp/agentflow-write-dedup-green.log。
- Browser plugin not available，缓存Playwright加载实际Vite请求模块，连接随机端口的真实Node HTTP测试服务（非route模拟写入）：4种方法各2次并发共8次请求全部到达，body与各自返回一致，503重试后得到200，/tmp/agentflow-write-network.log。只验证浏览器请求运输，不替代业务后端事务和幂等验收。
- 完整前端原句柄94273终态退出1：32文件23通过/9失败；301项270通过/31失败，用时155.07秒，/tmp/agentflow-frontend-full-writes.log。这是当前本轮对话改动前的全量基线，不从后续局部结果推算全量剩余数。
- 对话10项旧失败首先补真实当前用户身份与chat.userId夹具，原先未登录列表正确为空，不能为测试移除隔离。等待条件从已删除run编号改为实际消息。修正后12通过/2失败，仅剩研发编号和已删离线保证句；更新为消息状态、失败原因和短提示，不恢复工程说明。保留归档/Agent禁用门禁、用户界面无任务副作用、写失败原因、私密性及运行时判定。
- 新增网络错误竞态先复现失败：旧发送请求拒绝时，仅检查userId，切换会话后把错误写入新会话。异常分支补与成功分支一致的用户/会话/Agent核对；另新增接口意外返回他人会话时前端仍过滤的验证。/tmp/agentflow-chat-isolation-red.log。这不替代服务端身份鉴权已有回归。
- 首轮5模块64项中63通过/1失败，剩余断言仍要求已删除“不丢”保证，/tmp/agentflow-chat-writes-final.log；已更新真实现有提示，最终 /tmp/agentflow-chat-writes-current.log 等待原句柄终态。TypeScript退出0，/tmp/agentflow-chat-writes-types.log。
- 对话浏览器首轮定位器未匹配带图标文字的导航而超时，未触发产品流；确认原进程退出1后改用实际名称重新运行 /tmp/agentflow-chat-switch-browser-final.log。该用例模拟API，验证过滤Bob会话、旧发送网络失败后新会话内容及错误状态不被覆盖，待原进程终态。
- 持久聊天队列/停止/流式、离线恢复、真实模型严格链、剩余9类完整功能保持未完成。删除旧文字断言不是削减功能要求；仍必须实现并真实验证“不丢”和重启恢复。生产5173/8000与部署数据库未变，本轮无后端实现变更。
- 本批终态：5模块64项全部通过，用时23.51秒，/tmp/agentflow-chat-writes-current.log；TypeScript退出0。浏览器第二轮脚本动态import读取的store实例状态与已呈现会话不一致，失败不作为产品结论；改为等待实际requestfailed事件、浏览器渲染帧后断言当前消息、无旧内容、无错误提示。最终 /tmp/agentflow-chat-switch-browser-current.log 退出0，私密列表过滤、旧网络错误隔离、桌面/390px窄屏无页面异常与整页溢出通过。截图 /tmp/agentflow-chat-switch-desktop.png、/tmp/agentflow-chat-switch-mobile.png 均已查看。API为受控模拟，不能替代真实模型验收；并发写运输另由真实HTTP服务验证。diff检查通过。完整前端最新基线仍是301项31失败（后续对话修复后未全量重跑）。

### 私密对话归档与恢复（本轮继续）

- 对照 Multica 的本人归档与恢复、归档只读和历史可读契约；本项目新增 conversations.archived_at、058迁移、本人限定的归档接口及服务端发送前门禁。其他用户与管理员操作私密会话均返回404。归档中的 Web 运行按 Multica Web 会话现行行为保留运行，不声称有停止语义。
- 测试先复现归档接口缺失，再验证本人归档、恢复后发送、管理员不可见、非法载荷不改变状态；另用旧 SQLite 表验证058迁移幂等且保留原记录。后端目标5项通过；与 API 集成及聊天运行时合测37项通过。测试运行时埋点改指向隔离测试库。
- 页面新增归档/恢复操作。前端回归先复现旧列表响应覆盖归档结果，再给列表请求版本号，归档、创建和换用户使旧响应失效，并核验归档响应状态。相关19项通过，TypeScript及diff检查通过。当前页面尚未完成浏览器交互复测；本轮完整前后端回归未重跑，原全量前端31失败基线不据局部结果推算。
- 未完成：聊天持久离线队列及恢复、停止/流式、真实模型严格链、其他完整功能与全量验收。归档的 Web 路径已接入，外部频道归档解绑/停止仍须按实体范围单独审查。完整目标继续进行中。

### 发送失败时的前端消息真实性与队列核查

- 新增两项失败回归，分别复现服务端409拒绝归档发送及网络失败时，前端乐观消息仍留在历史、看似发送成功。现仅使用负数临时 ID，HTTP与业务双重成功才转为服务端消息；失败撤销临时行、保留既有历史，并重新拉取服务端历史以处理请求虽失败但已落库的不确定情况。相关7项通过，TypeScript退出0。
- 对照 Multica `handler/chat.go`：每次发送先做归档/运行时/权限预检，再以事务落用户输入与队列运行；离线运行时不拒发，任务持久排队。当前 AgentFlow 的 `chat_service.send_message` 仍在请求内同步调用 `_generate`，`runtime_registry` 只计算发现状态，`scheduler_queue` 目前没有聊天消费路径；页面离线提示不能证明实际排队。下一步需设计并实现聊天专属持久队列、租约恢复与逐条消息运行身份，再做真实重启/离线恢复验收。

### CLI 离线聊天持久队列（本轮实施）

- 新建 `chat_runs` 独立于项目任务，059迁移同时支持新旧库；一条输入、Agent 回复占位及运行行同事务落库。只有实际委托 CLI 且注册表有该 CLI 离线记录时入队；进程内 provider 不受 CLI 离线状态误导。Agent 列表新增 `execution_mode`，前端据此显示运行模式。
- 启动后的后台循环领取队列，租约和心跳保护进行中运行；崩溃后过期租约可重领。固定入队时的 CLI，配置关闭时继续等待，不切到 provider；同会话按输入顺序执行；用户/Agent权限在消费时重查；归档取消尚未执行的运行并保留输入历史。领取后 CLI 掉线、且尚无工具动作时退回 queued。**当时** Web 在线聊天仍沿用同步响应，尚未实现全消息异步化、停止、流式及工具副作用重试幂等；在线停止后来在“在线聊天运行身份与停止接线”一节补入。
- 新增隔离库测试：离线不调用模型、上线只执行一次、跨用户不可读且不建任务、归档取消、关闭 CLI 不降级、文件 SQLite 关闭重开后恢复、同会话并发领取顺序、过期租约重领、领取后掉线重排、059迁移幂等及 Agent 实际运行模式。部分竞态测试先红后绿。当前代码相关后端100项通过，前端5文件32项通过，TypeScript和diff检查通过。全量后端在隔离库903项通过，但该运行启动早于最后的掉线重排及接口返回微调，因此仅记作变更前全量基线，当前代码以后续100项回归为准。
- 全量前端本轮运行308项中285通过、23失败；该运行期间有后续修改，作为缺陷清单而非最终验收。已更新聊天成功响应夹具和项目详情键盘导航测试，单独回归分别通过；仍须逐项核对其余21类失败，不直接推算当前全量数。浏览器真实交互和真实 CLI/daemon 联机尚未验收；文件数据库重开测试不等同真实服务进程重启。完整目标继续进行中。
- 全量失败中的运行时空态经检查确有“仅告知空白、缺下一步”的问题，现给出在执行机器启动运行时服务并等待心跳的操作说明，运行时发现7项通过。聊天提示新增“CLI 配置关闭但旧输入仍待原运行时恢复”的区分，语义15项通过。当前全量前端剩余数仍需重新执行全量后确认。

### 独立服务进程重启与排队安全（继续）

- 新增可重跑的 `scripts/e2e/chat_queue_restart.py`：临时项目根、临时SQLite、隔离用户、随机回环端口和本地假CLI，启动真实uvicorn服务，用HTTP登录和发送，观察 `pending/queued`，终止进程并重新启动，上线后HTTP轮询得到真实CLI回复。数据库最终2条消息、1条已完成聊天运行、0条项目任务；日志 `/tmp/agentflow-chat-process-e2e.log`。第一次脚本将SIGTERM退出码误判失败，修正验收脚本后完整复跑通过；这覆盖进程重启和真实HTTP，但假CLI不证明真实Hermes/daemon联机。
- 新增排队期间公开Agent收回权限回归：消费前重新鉴权，不调用模型，原用户仍可读历史。崩溃重领若Agent回复行已有工具动作记录，先红复现重复调用风险；现拒绝自动重播并留下中断提示，避免重复创建资源。逐动作幂等与安全续跑仍未实现，不能把此保护称为完整恢复。队列目标13项通过；后续更宽回归进程待终态。
- 本批最终：队列/归档/聊天运行时/API集成/渠道相关后端102项通过，`/tmp/agentflow-chat-current-regression.log`；E2E脚本清理启动失败进程的分支补齐后再跑，`/tmp/agentflow-chat-process-e2e-current.log` 退出0。生产8000进程仍为既有进程，隔离验收的随机端口进程均已退出。未完成真实Hermes/daemon联机与聊天停止、流式、逐动作幂等及全量前端缺陷修复。

### 聊天停止、输入恢复与三处入口一致性（本轮继续）

- 对照 Multica 排队取消与运行取消契约。新增 `060_chat_run_cancellation`，本人限定 `POST /api/chat/runs/{agent_message_id}/stop`：排队未处理时原输入返回编辑器并将相应消息标为取消；运行中持久写停止请求，同进程立刻置取消事件，跨进程心跳每0.5秒读取请求，`execution_scope` 在模型调用中丢弃迟到结果，已返回内容不被覆盖。其他成员与管理员对私密会话运行返回404；已完成运行返回409。迁移幂等测试补060。
- 页面：对话中心、项目详情、Agent详情均显示排队/运行中的停止按钮；空编辑器恢复输入，若用户在等待接口期间已写新草稿，则保留新草稿并提供可复制提示。项目/Agent详情恢复原会话历史并轮询新消息，归档状态同样只读。Agent详情聊天窗在标签切换时保持挂载；切用户、会话、项目Agent时以实体键隔离编辑器，避免草稿串到另一会话。
- 新增隔离SQLite运行中停止测试：慢模型的迟到回复未写回，用户输入仍在历史。服务端排队取消owner门禁测试先404失败再通过；前端停止、草稿竞态、项目和Agent入口分别有交互回归。隔离HTTP脚本更新后实测排队取消返回原输入；服务重启后另一消息仍自动回复，最终2个聊天运行（done/cancelled）、4条DB消息、0任务；日志 `/tmp/agentflow-chat-stop-http-e2e.log`。当前前端6文件29项通过、TypeScript通过；Agent入口新用例单独通过，原Agent详情旧“代替口径”文案断言仍失败，不能记为全文件通过。后端宽回归待原句柄终态；全量前端未重跑。
- 未完成：完整流式、在线消息也走可停止的异步运行、跨重启草稿持久恢复、逐工具动作幂等续跑、其他实体功能及全量验收。停止能力当前覆盖持久排队聊天运行；在线同步请求在返回前尚无独立运行行，仍需统一运行入口。

### 前端全量回归与工作台入口校正

- 当前全量前端基线：36 文件中 30 通过、6 失败；315 测试中 296 通过、19 失败，日志 `/tmp/agentflow-full-frontend-after-stop.log`。失败集中在自动化中心旧大屏断言、Agent 配置旧文案、小队已并入团队的旧断言、工作台历史变更入口调整，以及工具库文件数。此基线是在本小节改动前取得，不能推算改后全量结果。
- 工具库技能文件数改为独立标签，避免和说明文字拼在同一文本节点造成识别困难；工具库目标8项通过。工作台已将旧工作流入口与强制关联文案改为场景入口和可选 Agent 口径；历史变更测试从现有二级入口进入，另加场景导航回归。两文件13项通过，TypeScript 与 `git diff --check` 通过，日志 `/tmp/agentflow-workbench-tool-current.log`。
- 仍需逐项检查剩余自动化中心、Agent 详情与旧小队断言对应的实际产品行为，并完成当前代码的全量前后端回归、浏览器交互验收和真实在线运行验证。完整目标继续进行中。

### 自动化、Agent 与统一团队回归校正

- 自动化中心清单、触发器、运行记录、投递、治理与权限按当前分区重新校验；移除要求显示内部“九节基线/两本账/未接入回放”说明的旧断言。治理区删去编号式规格标题与误导性的“删除 = 归档”措辞，保留归档二次确认和后端调用。自动化目标19项通过，日志 `/tmp/agentflow-automations-current.log`。
- Agent 场景调用区不再向产品页面展示 API 请求格式；测试改验真实场景调用分区、实际不可用标志和真实模型会话空态。旧小队 tab 用例与统一团队当前实体冲突且其成员、创建、权限行为已由 `teams-page.test.tsx` 覆盖，移除旧文件，补充统一团队任务指派端点及载荷回归。团队和 Agent 三文件34项通过，日志 `/tmp/agentflow-teams-agent-current.log`。
- 上轮基线中剩余6项（Agent 3、小队旧入口3）已针对性修正；当前完整前端回归35文件、314测试全部通过，日志 `/tmp/agentflow-full-frontend-current.log`。TypeScript 和差异检查退出0。隔离SQLite上的后端全量回归916项、15个subtests通过，日志 `/tmp/agentflow-full-backend-current.log`；仍产生9131条警告，主要为旧版datetime.utcnow等弃用提示，警告清理尚未完成。真实在线浏览器与模型运行验收仍未完成，完整目标保持进行中。

### 本地 DSH / Codex 真实运行验收

- 用户明确要求以本地 DSH 或 Codex 验收，而非只用 Ollama。核验发现 DSH 的 node CLI 脚本存在且 `--profile headless` 真机返回42；`dsh` 只是没有注册到 PATH。Codex CLI 已安装且登录，隔离 `/tmp`、只读、ephemeral 冒烟同样返回42，但 MCP 工具发现与工作区路由多次超时，单次冒烟约2.5分钟；当前平台 Codex 命令模板默认为空，尚不能据此称 Codex 已接入平台运行。
- `run_functional_acceptance.py` 新增 `ACCEPTANCE_RUNTIME=dsh`，起临时SQLite、临时用户和临时服务，CLI 工作目录指向临时空间。真实 DSH 完整链路通过：项目上下文、多用户会话隔离、HTTP任务派发与worker、子任务终态唤醒父任务、对话调用 `create_project` 且归当前发起人、私有任务与公开Agent收权。日志 `/tmp/agentflow-real-dsh-acceptance.log`，报告 `/tmp/agentflow-real-acceptance.json`（运行时原报告字段后续校正为 `runtime-managed`）。
- 验收暴露 CLI 工具追踪缺少调用ID，已给非原生工具调用生成持久ID；任务执行 prompt 明确要求未指定JSON时给自然语言答案。真实模型数学结果在不同回合有多种等价短句，验收改为仅接受正确完整算式/短句或直接数字，拒绝无关段落和JSON包装。相关后端33项及4个subtests通过，日志 `/tmp/agentflow-dsh-regression.log`。Ollama冷启动与大量工具目录导致过慢仍待单独治理；完整浏览器、Codex平台运行与功能全域验收仍未完成。
- 本轮补上真实浏览器验收入口 `scripts/e2e/run_browser_acceptance.py`（Playwright 插件不可用，使用已缓存的本机 Playwright/Chromium；临时SQLite和服务，不碰部署数据）。登录、创建团队、点击进入详情、编辑保存执行规约、切换成员/Agent分区均通过；桌面及390px手机视口截图无应用错误且手机页面无横向溢出。日志 `/tmp/agentflow-browser-acceptance.log`，截图 `/tmp/agentflow-browser-workbench.png`、`/tmp/agentflow-browser-team.png`、`/tmp/agentflow-browser-team-mobile.png`。该脚本暂只覆盖团队主流程，项目/任务/场景的浏览器全链路仍未完成。

### 项目列表一致性与场景拖放验收（2026-11-15）

- 浏览器端扩展至 `scripts/e2e/browser_flow.cjs`：登录后创建团队、打开详情并保存执行规约；创建项目、进入详情并创建项目任务；创建 Agent、拖入场景画布并保存；390px视口检查无横向溢出。Python runner 使用临时SQLite与临时服务，未触碰部署数据库。全流程通过，页面错误和HTTP错误为0，输出截图 `/tmp/agentflow-browser-workbench.png`、`/tmp/agentflow-browser-team.png`、`/tmp/agentflow-browser-project-tasks.png`、`/tmp/agentflow-browser-scene-canvas.png`、`/tmp/agentflow-browser-team-mobile.png`。
- 浏览器回归发现项目创建后 `/api/projects` 的短期GET缓存未失效：项目状态虽暂时写入Zustand，但详情页刷新列表可能读到旧空数据并退回加载态。`createProject` 与 `deleteProject` 成功后现在失效项目列表缓存；新增 store 回归验证先读空列表、创建、立即重读会拿到服务端新项目。该回归通过，项目列表缓存测试1项通过。
- 截图检查场景画布时发现 Agent 拖放坐标用屏幕内偏移值冒充React Flow坐标，现通过 `screenToFlowPosition` 转换。先加入浏览器几何断言并观察到失败（节点超出画布右边界约247px），改后完整可见并成功保存。浏览器验收脚本把场景Agent边界断言留存，后续回归会继续覆盖拖放可见性。
- 当前前端全量回归36个文件、315项通过；`npm run typecheck` 与 `git diff --check` 退出0。Vitest运行仍有既存React `act(...)` 提示，未把它们记成零warning。
- Codex CLI 现已接入 AgentFlow 的 `cli` provider：默认使用 `codex exec --ignore-user-config --ephemeral --sandbox read-only --json`，在每次调用的临时空目录运行；保留本机 Codex 登录凭据，不加载用户 MCP/模型配置，不访问 AgentFlow 仓库。JSONL 最终回复、真实 input/output token 用量、超时、取消（终止进程组）都有回归覆盖。Agent 的 `runtime=codex` 可直接走本地 Codex，不需要 Ollama 或平台厂商 Key。
- 真实隔离服务完整运行 `ACCEPTANCE_RUNTIME=codex` 通过：项目上下文、多用户会话隔离、HTTP任务派发与worker结果、子任务终态唤醒父任务、对话工具以调用者身份创建项目、任务隐私及公开Agent撤权共6项通过；报告 `/tmp/agentflow-real-acceptance.json`，服务日志 `/tmp/agentflow-real-acceptance-server.log`。曾有一次 Codex 未按工具协议返回请求，随后公开 Agent 多用户工具专项和完整验收重跑均通过；工具协议的模型输出仍有非确定性，不能用一次成功宣称所有模型调用都稳定。
- 当前 Codex 接入支持 AgentFlow 聊天和任务工作流里的结构化平台工具；Codex 自身只在空临时目录只读运行，不能读写项目仓库，也没有 Mutica 使用的 Codex app-server 工作区管理、运行事件流和文件改动回写能力。因此“文本对话/任务编排链已实际跑通”，但“编码 Agent 在项目工作区执行改动”尚未与 Mutica 对齐。前端完整展示、技能/MCP加载和其余实体全域验收继续未完成。
- 本批仅处理上述验收暴露的两项缺陷；完整功能、跨角色权限、各入口对话与任务自动流转、场景运行/返回值、记忆挂载及决策模型真实调用仍需分域继续验收。目标保持进行中。

### Web 聊天生命周期事件（2026-11-15）

- Multica Web 以生命周期事件刷新对话；AgentFlow 网页端此前仅每两秒轮询消息。新增私有 `chat_events` 持久账本和 067 迁移，事件只携带消息 ID 与状态，不携带消息正文；消息正文始终经原有会话所有者鉴权接口读取。
- 新增会话范围 SSE：严格按 conversation owner 过滤，管理员也不能越权订阅；支持 `since_id` 与浏览器 `Last-Event-ID` 重连，首次订阅从最新游标开始，避免重放所有历史通知。聊天中心、Agent 对话、项目对话接入事件刷新，保留轮询作为事件流断连/遗漏的对账兜底。
- 排队写入、worker 开始、完成、失败、停止状态同步记录事件。真实消息仍以数据库为准，不承诺 token 流式输出。
- 新增接口权限/重放/游标/迁移测试及前端事件订阅测试；当前本批专项测试已通过。全量后端与真实浏览器运行验收尚未因本项重跑，目标仍进行中。

### 聊天事件、隔离上传与全量复验（2026-11-15）

- 收口事件状态：排队/开始/完成/失败/停止均持久写入 owner-private `chat_events`；SSE 事件只携带消息 ID/状态，消息正文仍通过本人鉴权的历史 API 获取。Web/Agent/项目聊天入口收到事件后立即重载历史，同时保留短轮询兜底。支持首次订阅从当前尾游标开始、断线后 `Last-Event-ID` 重放；管理员不能越权订阅私人会话。
- 首次全后端 977 项出现 1 个上传目录断言失败。回溯发现真实 DSh 验收使用临时 DB，却把项目资料文件写入固定 `backend/uploads/project-memory`，临时 DB 清理后文件污染后续单测；接口拒绝上传清理的独立测试本身通过。新增 `MEMORY_UPLOAD_ROOT` 配置，隔离验收指向临时目录，项目资料 API 单测使用独立临时目录；生产缺省存储位置保持兼容。重新跑真实 DSh 11 项成功，且确认仓库共享目录无残留。
- 最终全后端回归 **977 项，0 失败**（命令 `python -W error::DeprecationWarning -m unittest discover -s tests -q`）；前端全量 **39 文件、327 项通过**，TypeScript 通过。后端日志仍有 fixture 缺 `metrics_raw` 的已忽略 tracer 输出，未记成零 warning。
- 本次验证只覆盖已有 HTTP/worker/权限/记忆/事件功能链，不证明全部 Mutica 工作流、项目工作区编码执行、逐工具实时事件、自动化触发与全部实体细节已对齐；总目标仍未完成。

### 前端测试异步更新告警收口（2026-11-15）

- 前一次全量前端虽为36文件、315项通过，日志仍有React `act(...)` 告警。按测试日志逐条定位到异步请求后未等待的 Agent 配置、团队控制面、知识库、工作台、对话、项目详情及渠道测试；加入等待mock请求完成的测试助手，并在触发异步刷新后等待真实UI/状态稳定。修正渠道保存用例原本少算一次列表重载的断言。
- 先跑7个受影响文件64项、零 `Warning:`；Agent管控文件18项也单独通过且零 `Warning:`。随后前端全量36文件、315项通过，完整日志 `/tmp/agentflow-full-frontend-warning-free.log` 中无 React warning 或 deprecation warning。TypeScript、`git diff --check` 退出0。
- 此处只证明当前前端Vitest套件清洁，不代表后端弃用提示、运行时/Vite其他命令或生产浏览器控制台没有警告；它们仍须单独检查。全功能对齐及运行验收继续进行。

### 在线聊天运行身份与停止接线（2026-11-15）

- 在线 Web 消息此前同步调用模型，虽有 `processing` 消息占位，但没有 `ChatRun`，停止端点只能处理离线队列；用户无法停止在线生成。
- 新增在线 Web `ChatRun` 持久记录：执行门禁后创建 running 行并启动 lease 心跳；发送包装复用现有取消上下文。停止请求将写入 `cancel_requested_at`，同进程立即置取消事件；跨进程由心跳读取。模型迟到回复不写回，消息标为 `stopped`，run 结束为 `cancelled`。成功与失败分别关闭 run。离线队列仍早退，不创建重复 run；worker 恢复路径复用原 run，不改变 Telegram 等外部频道记录方式。
- 测试先复现“在线模型调用期间数据库没有 run 行”。新增真实 TestClient HTTP 并发测试验证同步 `/api/agents/{id}/chat` 期间发起 stop、请求结束为 stopped、run 为 cancelled；另验证正常完成关闭为 done，非 Web 通道不新增 Web run。前端增加 processing 状态停止入口用例。聊天/队列/归档/运行时相关后端32项通过；ChatWindow 与停止组件16项通过，TypeScript通过。
- 全量首次运行暴露独立的飞书凭据缺失路径会尝试访问真实网络。`_get_token` 现在在请求前校验 app_id/app_secret；回归确保三种缺失组合都抛具体 ValueError 且 `urlopen` 零调用。
- 最终全量：后端 **967 项**通过（`DeprecationWarning` 设为 error）；前端 **38 文件、325 项**通过；TypeScript 和 `git diff --check` 通过。全量单测仍打印测试夹具没有 `metrics_raw` 表的已忽略 tracer 提示，因此不宣称零运行期告警。
- 源码复核修正实时交互口径：Multica Web 对话通过 WebSocket 的 `chat:message`、`chat:done` 和任务生命周期事件更新 UI，不是逐 token 输出。AgentFlow 三个网页聊天入口现已持久入队并立即返回；消息、占位回复、执行通道和 run 原子落库，worker 按会话顺序执行，停止、离线等待、失败和重启恢复复用原持久账本。回归覆盖立即返回/worker 完成、模式固定和原子提交；最近一次完整后端 **970 项**通过（在新增原子边界用例前），前端 **38 文件、326 项**通过，TypeScript 检查通过；最终代码上聊天队列/在线停止/迁移专项 **25 项**通过。当前仍以 2 秒消息轮询，无 WebSocket 生命周期/执行进展事件；直接调用兼容 API 仍同步。Multica 未逐 token 输出，故不做伪流式。跨重启 lease 能恢复未完成 run，但已经完成的外部工具动作没有逐动作幂等续跑；项目、团队、Agent、场景、MCP 与自动化仍需逐项真实全链验收。完整对齐目标保持进行中。

### 项目记忆空间基础实体（2026-11-15）

- 用户已明确“每个项目一个记忆空间，项目空间可由 Agent 挂载读取”。修正文档中“按需创建/跨项目复用”的歧义，收敛为每项目唯一空间；Agent 对空间的消费必须通过显式挂载和实时权限检查。
- 新项目与项目记录同事务创建私有空间；061 迁移为旧项目补齐空间，并创建 Agent-空间显式关联表。项目公开不会自动公开空间；公开项目的其他读者拿不到私有空间元数据。拥有者可独立改空间名称、描述和公开范围。
- 回归证据：资源可见性 5 项、Agent 记忆检索 4 项、迁移与迁移纪律 14 项通过；`compileall` 与 `git diff --check` 通过。命令输出包含既有 `datetime.utcnow()`/sqlite datetime adapter 弃用警告，未记为零 warning。
- Agent 挂载/卸载 API 已接入：只允许 Agent 拥有者操作；目标空间必须归当前用户或当前为公开。撤回公开后挂载保留为 unavailable 状态但不再返回空间元数据，也不能参与检索。
- 聊天执行上下文已读取 Agent 显式挂载的项目名称、要求和摘要，并按当前调用者重查空间权限；外部用户调用公开 Agent 时只读取当前公开的挂载空间，不读取 Agent 拥有者私有记忆。回归证据：资源可见性 6 项、Agent 记忆检索 5 项、迁移与迁移纪律 14 项通过；`compileall` 与 `git diff --check` 通过。命令输出包含既有 `datetime.utcnow()`/sqlite datetime adapter 弃用警告，未记为零 warning。
- Agent 记忆栏增加项目空间选择、挂载、撤载和权限撤回提示。前端 Agent 详情相关测试 8 项通过，TypeScript 检查通过。
- 回归证据：资源可见性 6 项、Agent 记忆检索 5 项、迁移与迁移纪律 14 项通过；`compileall` 与 `git diff --check` 通过。后端输出包含既有 `datetime.utcnow()`/sqlite datetime adapter 弃用警告，未记为零 warning。
- 项目空间实际检索增加任务及评论：任务列表先按与任务 API 一致的调用者权限过滤，再按当前消息相关性选取最多4个任务和相关评论；公开项目/空间不会绕过任务权限，Agent 拥有者权限也不会替调用者提权。聊天上下文集成测试覆盖真实 `ChatService` 提示词。
- 此子功能最新后端回归 27 项通过；包含任务/评论正向检索、公开空间下的私有任务/评论隔离、资源撤权、迁移和迁移纪律。`compileall` 与 `git diff --check` 通过；后端既有 `datetime.utcnow()`/SQLite adapter 弃用警告继续存在。
- 最新真实 Codex HTTP 验收使用临时 SQLite、服务与三个用户，9 项通过：项目上下文、实际任务评论答案“费用说明栏”、公开空间 canary、撤权后新用户读不到、用户会话隔离、HTTP 任务派发、父任务汇总、调用者身份建项目、任务隐私与 Agent 撤权。报告 `/tmp/agentflow-real-acceptance.json`，服务日志 `/tmp/agentflow-real-acceptance-server.log`；验收服务和 Codex 子进程已退出，临时工作目录已清理。一次验收通过不证明所有模型提示都确定。
- 明确未完成：项目资料源/附件未进入项目空间统一检索；来源撤权后的正在运行任务取消/中断点尚未处理；DSH 对新空间检索路径尚未单独真实验收。数据库/API/前端/上下文已接通仍不代表所有空间内容完成对齐。未修改或重启部署数据库/服务。
- 项目记忆空间新增有权限控制的资料条目 CRUD API 和项目详情“记忆空间”分区：拥有者可管理资料并调整空间公开范围，其他用户仅在空间公开时可分页查看。Agent 对话按问题相关性检索最多 4 条资料，当前问题没有关键词时最多取 3 条最近资料；挂载与公开权限每次调用重新核验。项目详情新增资料卡片、添加/编辑/删除和服务端分页，不再将资料正文平铺进概览。前端该页和项目分区测试 4 项、TypeScript 检查通过；后端执行上下文、资源权限与迁移测试 22 项通过。输出仍有既有 `datetime.utcnow()` 和 SQLite adapter 弃用警告。
- 项目空间新增有权限控制的文件上传、抽取、分块索引、列表与正文分页、删除 API 和项目详情“记忆空间”文件区；支持 PDF/DOCX/TXT/MD/PY/JS/JSON，单文件上限 10 MB。Agent 每次调用重新核验挂载与空间可读权限，按问题检索已索引块；文件路径不通过 API 暴露。这里的“统一空间索引”仅指项目记忆空间内的文本文件，不包括外部资料库、URL、图片 OCR 或向量检索。
- 2026-11-15 最新真实 DSH 临时服务验收 **11 项通过**：包括从公开挂载空间读取文件 canary、空间撤权后不再读到，以及项目上下文、任务评论、用户隔离、任务派发、子任务唤醒、原生工具调用和隐私边界。报告 `/tmp/agentflow-real-acceptance.json`，验收现场 `/tmp/agentflow-acceptance-zbb5utou`。这证明上述 DSH HTTP/worker 业务链，不代表 Codex app-server、外部资料库、OCR、图片检索或全功能浏览器验收完成。
- 项目资料来源撤权只保证后续检索不返回内容；已经进入运行中的提示词无法撤回，运行中的任务/对话尚无来源级中断点。这部分仍未完成。

### 本机 DSh / Codex 表单发现修复（2026-11-15，尚未部署）

- 根因：Agent 表单过去只读取 `/api/runtimes` daemon 注册表；服务主机已安装、可由 `cli` provider 直接调用、但没有 daemon 登记的 DSh/Codex 因而不出现在选择器。Ollama 并不是 CLI 运行的前置条件。
- 增加 `/api/agent-runtime-options`：按当前用户返回其可见 daemon 运行时并合并平台进程可用的 DSh/Codex/Hermes 本机 provider。发现过程仅检查配置入口和可执行文件，不运行 CLI，也不把二进制绝对路径返给浏览器；运行时管理页仍以 daemon 注册表为准。本机项说明使用 AgentFlow 服务账号的本机登录态。
- Codex 默认配置先找服务账号 `~/.local/bin/codex`；若缺失，再检测用户拥有的 VS Code Codex CLI 安装目录中最新可执行版本，显式 `RSI_CLI_CODEX_BIN` 仍优先。当前宿主机实测探测到 `dsh,codex,hermes`，二进制路径通过 AgentFlow 服务账号可访问。
- 运行时注册表后端专项 **19 项**、Agent 表单前端专项 **8 项**通过；前端全量 **39 文件、328 项**通过，TypeScript 检查通过。真实 DSH 全链 11 项也在该代码改动后重跑通过。当前 user systemd 的 8000 后端仍为旧进程，因重启尚未获用户确认，本 UI/API 修复没有对现运行服务生效；此项不可记为部署完成。

### 2026-11-16 场景调用记录与真实 CLI 验收

- 场景节点统一经 `ChatService` 执行，按调用者权限读取挂载记忆/技能与工具。新增 migration 068 `scene_runs`：记录定义快照、调用者、来源、输入、节点输出、最终输出、状态和错误；每个节点成功后提交当前节点输出。HTTP 调用返回持久 run ID；`GET /api/orchestration/{id}/runs` 提供 caller-scoped 分页历史，公开场景调用者互相不可见。场景列表增加运行记录展开区；内部节点会话不出现在普通聊天列表。
- DSh 与 Codex 使用独立临时数据库/服务各跑 12 项真实 CLI 验收，均通过新增场景节点读取调用者可见挂载记忆、记录 run ID、调用者隔离 run history。后端全量 985 项（DeprecationWarning 视为错误）通过；前端 40 文件/330 项、TypeScript 和生产构建通过。测试日志仍有 `metrics_raw` 缺表时已忽略的 tracer 输出。
- 限制：场景执行仍是同步的；运行时离线时同步调用提示重试，没有场景级排队/恢复。项目工作区 Codex app-server 文件编辑、取消/重试、逐步事件流仍未对齐；未改动或重启 user systemd 的现运行服务。

### 任务评论线程与回复 Agent（2026-11-16）

- 新增 migration 070，为任务评论持久化 `parent_id` 并建立查询索引；任务详情可选择回复目标、显示回复引用并提交 parent_id。API 拒绝跨任务父评论；回复 Agent 评论时重新检查当前调用者的 Agent 权限和团队状态，按回复者身份排队该 Agent，显式 @Agent 仍优先。顶层普通评论不自动触发，遵守 `docs/team-collaboration-requirements.md`。
- 验证：团队评论与迁移专项 18 项通过；任务详情前端 8 项通过。当前工作区完整回归：后端 **1000 项通过**（`DeprecationWarning` 设为错误）；前端 **41 个测试文件、335 项通过**；`npm run build` 与 `git diff --check` 通过。迁移回归覆盖旧评论保留和重复执行；前端回归覆盖回复关系提交。
- 尚未对齐：Mutica 的 thread-root/conversation-owner 回落、团队领导者评论回路、活跃运行合并/去重和触发预览。本轮仅完成线程基础及直接回复 Agent 路径，不记为评论全功能对齐。
- 真实运行验收新增评论回复链：隔离 SQLite + HTTP 服务分别运行本地 DSh 与 Codex CLI，各 **13 项通过**；两者都从 Agent 的任务评论读取 parent_id 回复，将“只回答回执 reply-proof-917”作为本轮优先指令，并在实际 Agent 回复中得到该回执。DSh 与 Codex 的完整检查还覆盖项目/记忆/场景权限、多用户隔离、任务 worker 与子任务汇总、调用者身份工具和撤权；验收过程仅使用临时数据库和工作区。

### 任务与 Agent 的单并发执行槽（2026-11-16）

- 回归先复现同一任务/Agent 已有 running run 时，第二个 queued run 仍被 worker 启动并因后续失败而终止。新增 migration 071 `work_item_run_leases`，以数据库唯一键保护 `(work_item_id, agent_id)` 执行槽；旧版遗留 running 行也会阻挡新 worker。成功、失败、取消及超时恢复会释放租约；恢复循环同时清除已终态 run 遗留的租约，避免服务崩溃在终态提交与租约释放之间后永久阻塞。
- 验证：租约迁移幂等/唯一性、同 Agent 第二 run 保持 queued、完成释放、失联恢复和终态孤儿清理专项通过；当前后端全量 **1003 项通过**（`DeprecationWarning` 设为错误）。`git diff --check` 和相关 `py_compile` 通过。
- 真实运行验收：使用本地 DSh 和 Codex CLI，各自对隔离 SQLite + HTTP + worker 执行 13 项检查，均通过；覆盖任务运行、回复续跑、子任务父级汇总和原生工具权限等。报告 `/tmp/agentflow-real-acceptance.json` 是最近的 Codex 结果；两次服务和工作区均为临时目录。未重启部署中的 8000 服务。
- 差异边界：此租约保证同一时刻只有一个 run 正在执行，不合并多个 queued 评论请求；评论路由的持久 deferred/coalesced 请求仍待实现。

### 验收中任务的评论续跑（2026-11-16）

- RED 回归复现：对 `in_review` 任务中的 Agent 评论直接回复时，评论 API 虽创建 queued run，但任务状态仍为 `in_review`；worker 只接受 `todo` / `in_progress`，会把新 run 取消。
- 修复：只有本次评论实际通过调用权限检查并触发 Agent 时，若任务处于 `in_review`，先用统一状态转换入口重开为 `in_progress` 并记录状态事件，再持久化 queued run。人类普通评论不改变任务状态。
- 验证：新增 HTTP 路由级用例先观察 `in_review != in_progress` 失败，再验证状态事件归因给评论者、运行入队并由真实 worker 路径完成；线程根 Agent 用例也先因没有触发 run 而失败，再验证多层回复找到根 Agent 并排队独立 run。团队评论模块 **39 项通过**；后端全量 **1005 项通过**（`DeprecationWarning` 设为错误）；`py_compile` 与 `git diff --check` 通过。

### 团队 Agent 评论唤醒领导者（2026-11-16）

- RED 用例复现：Agent 通过团队动作发表评论后，团队领导者没有收到任何任务运行；原有 `visible_context` 虽展示了成员列表，但未告诉领导者/执行成员各自职责。
- 修复：团队任务中的 Agent 结果评论与结构化评论/资料引用均按评论 ID 建立持久领导者 run；领导者不自触发。校验团队活跃、发言 Agent 与领导者仍是成员、链顶人类仍属团队且可调用领导者。多条评论分别保留独立运行并由执行租约串行；任务存在 queued/running run 时不会提前进入 `in_review`。提示上下文现在明确区分领导者和执行成员职责。
- 验证：真实 SQLAlchemy Session 模拟 worker + 团队动作；确认 worker 最终文本与结构化评论各产生领导者 run，按序完成后任务才进入 `in_review`；普通顶层人类评论和领导者自评论不产生额外回路。真实 DSh、Codex 隔离 HTTP/worker 验收各 **14 项通过**，包括领导者输入 transcript 中含触发 Agent 评论、成员 run 成功、领导者 run 成功及任务最终 `in_review`。团队评论模块（含 CLI `action` 字段兼容）**44 项通过**；后端全量 **1010 项通过**（`DeprecationWarning` 设为错误）；`py_compile` 与 `git diff --check` 通过。

### 下一阶段：项目代码资源与工作区执行（2026-11-16 源码对照）

- 对照 `/home/malizhi/ai/multica/apps/docs/content/docs/project-resources.zh.mdx`、`server/internal/daemon/daemon.go` 和 `server/pkg/agent/codex.go`，确认 Mutica 的代码 Agent 依赖项目级 Git/本地目录资源、daemon 工作区、隔离 worktree、Codex app-server thread 续跑及文件变更收尾。AgentFlow 初始没有 ProjectResource；任务 worker 只把项目标题和描述放进 prompt，Codex CLI 在临时空目录只读运行。
- 已新增 `project_resources` / migration 072，支持项目拥有者登记、修改默认 ref、移除 Git URL 资源；项目详情读侧返回资源，项目页面新增「代码资源」分区。URL 拒绝本机文件路径、凭据、非 Git scheme 与控制字符；公开项目允许读取资源，但不授予更改权限。项目执行上下文现含资源 URL/ref。
- 验证：项目资源 HTTP/API/权限/上下文 4 项和迁移专项 13 项通过；全后端 **1015 项通过**（`DeprecationWarning` 视为错误），完整前端回归 **41 文件、335 项通过**；随后新增的代码资源交互用例与同文件 **3 项通过**（现总计 336 项），TypeScript 检查和生产构建通过。资源实现末次默认分支提示调整后，项目资源与迁移专项再次 17 项通过。
- 此差距尚未完成：资源 URL 还没有进入真实 checkout；暂不支持绑定 daemon 的本地目录、可信执行器目录映射、任务 worktree/续跑、Codex app-server 事件/中断及 diff/分支回传。后续不得用 `cwd` 参数替代授权和隔离；DSh 与 Codex 都必须分别真实验收。目标继续 active。
- 执行器源码核对：`RuntimeRegistry` 目前仅接受 daemon 报告并提供状态/可见性读写；未发现 task claim、run lease、过程事件或产物回传路由。Agent 只有 `runtime=cli_name`，未绑定机器。下一步应先实现有 owner/runtime 绑定、短时 run 凭据、租约/取消/事件、结果回传的执行器协议和本机 worker，再让仓库资源运行落到执行器上的隔离 worktree；不得直接在 Web/API worker 上按任意 URL 执行 Git/Agent CLI。

### 2026-11-17 并行加速批次

- 用户要求加快进度并允许多开 Agent；本批并行审计/实现围绕自动化、场景 lease、决策模型、MCP 审批、项目记忆读取及任务详情/筛选，子 Agent 仅修改各自限定文件；主代理负责跨模块验收与文档。
- 自动化 schedule catch-up、场景旧 worker fencing、AC-A5 本地失败转 cloud、MCP 工具定义 drift 使旧审批失效、项目成员读取挂载私有项目记忆，分别有 RED→GREEN/MySQL 定向或完整模块证据；具体契约、路径与测试数见 `docs/multica-functional-alignment.md` 本批记录。
- 新增任务 timeline API 与 TaskDetail 侧栏 UI；列表和看板接通 API 筛选与每状态列服务端分页。验证：跨模块隔离 MySQL **209 项通过**；前端全量 **41 文件 / 380 项通过**、typecheck/build 通过；隔离 Playwright + MySQL 浏览器流程 **17 项通过**，错误为空。
- 第一次 browser runner 运行因其旧 `.team-task-row` selector 不匹配当前 `.task-child-row` 而失败；按真实 DOM 更新 selector 后复跑通过。随后 timeline/filters 浏览器扩展的旧 heading selector 不匹配 `span.section-title`，修正测试定位器后完整流程再次通过。第一次 full frontend 测试暴露 test mock 忽略 server query，修正 mock 按 status/assignee 等条件分页后 41/41 文件通过。均记录为验收脚本/夹具适配，不误报为生产缺陷。
- 全后端隔离 MySQL 全量发现尚在运行；最终输出待主代理复查后回填。Mutica labels/custom properties/saved views 以及其他全矩阵缺口继续 active，不能从本批模块通过推导全项目 parity 完成。
