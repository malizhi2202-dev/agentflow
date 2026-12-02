# 群内任务动作第一批验证

复用agent_chat_tools/platform task APIs，Hermes仅产出平台工具JSON，本机终端仍不作为群工具。新增start_task复合动作复用指派/状态/受理/派发API，返回实际run。范围：任务/项目/负责人查询、任务创建、指派、启动、状态及评论。

权限：用户capabilities与Agent model_config_json.group_tool_allowlist交集；未配置沿用owner发起者已有平台权限，空数组禁止全部动作；非Agent owner无操作工具；多人群仅允许当前全体人类成员可读的显式任务/项目，不开放广域私有列表或新建私有任务；同条多Agent任务不开放写工具，避免重复写。调用前后重查scope，合法写动作后更新任务快照而不延长有效期；取消和撤权阻止结果发布。普通询问不开放写操作。

操作审计：tool.started/tool.completed写入ChatEvent并关联run/caller；started在内部API提交前持久化，中断运行由已有worker不重放策略处理。最多三个工具、总模型预算65s；写操作回执带实际任务/运行编号。失败不得宣称成功。

验证（随机隔离MySQL，不操作用户真实任务）：
- tests.test_group_action_tools 最终五个独立场景通过：普通询问/配置限制；任务查询及群发布；启动真实队列及scope验证；共享私有任务拦截/不得借用owner权限；worker启动并附带真实run回执。首轮启动测试发现待受理任务不允许直接assign start，补start_task后通过；共享测试夹具未开启运行时导致blocked，修正夹具后单项通过（15.400s）。其余四项通过版本记录24.675s。
- 真实Hermes+隔离MySQL+真实群worker联调：Live Hermes group node: done；Real task queue: queued；Receipt included: True。目标为临时夹具，未让任务执行器跑用户项目代码。
- Python编译及scoped diff检查通过。

限制：本批证明平台动作和真实队列入队，并非后台任务完成/产物验收；其他平台工具（MCP、项目文件、任意主机终端）未作为群动作开放。start_task由多个现有持久API顺序完成，后续步骤失败时可能保留已成功的指派/状态推进，事件与任务状态用于核查；运行中断不自动重放动作。内部任务ID维持MySQL自增，显示编号沿用工作区计数。

## 群成员限定任务与团队派发修复
用户原句 ws-1这个任务交给研发交付小队执行 任务成员就是这个群里的成员。
修复：ASCII任务编号后直接跟中文的解析；交给小队执行的动作识别；新增209_task_group_bindings任务级显式共享，仅任务创建者明确要求设置群成员才建授权，普通引用/询问不授权。成员快照包含membership_version；成员退出/再加入、群删除、任务creator变化会使授权失效。不授权整个项目。详情读取初检与最终权限检查均接入。
执行：团队名称小队/团队兼容匹配，只向群展示源消息点名的团队；任务共享后get_task可读取。团队领导者必须在群中；任务协作目录按群Agent快照限制，可以包含本群有权调用但非团队常驻成员的Agent，团队常驻名单不变。任务子任务沿父链继承限定；团队Agent协作动作对越界Agent拒绝。
回复：重复失败保留首次操作错误；成功启动时以实际任务成员授权及run回执说明，避免模型否认已生效的群成员范围。
证据：隔离MySQL三个核心用例3/3（18.605s）；扩展非团队常驻群成员的任务目录与队列用例1/1（16.098s）；询问不授权补强1/1（15.394s）。实际Hermes+隔离MySQL：Group node done；Task assignee team 90；真实run task-2-* queued；Live group team dispatch accepted。该联调只操作随机临时库，没有启动用户真实WS-1。最终成功回复由服务端回执规范化，已编译检查，未再重复在线模型调用。
部署：生产MySQL迁移账本209_task_group_bindings已确认；task_group_bindings初始0条，未自动重放历史指令。后端重启。仍不能将本项验收等同所有群工具场景完成；全场景工具覆盖仍待后续逐项验收。
