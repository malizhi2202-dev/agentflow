# T01：群触发与操作权限策略合同

2026-11-30，策略子项完成；未接群 API/执行队列，不构成 AC29–32 整体通过。

修改：`backend/services/group_policy.py`、`backend/tests/test_group_policy.py`。标准库 dataclass 与纯函数，无数据库或新依赖。区分仅@/自动/建议后确认、人和Agent提及、关联工作；先验证当前成员与资源权限，再验证修改/取消/验收/认领/转交身份。

复用调查：`rg -n 'policy|authorize|can_.*review|can_.*assign|can_.*manage|ASSIGNEE_KINDS' backend/services/chat_agent_access.py backend/services/workspaces.py backend/services/collab_service.py`。现有Agent调用判定含owner/public/admin，不适合直接当群权限；工作区鉴权与WorkItem继续由后续服务调用复用。纯策略未引入第二套认证。

TDD：先执行 `cd backend && python3 -m unittest tests.test_group_policy -v`，真实失败 `ModuleNotFoundError: No module named 'services.group_policy'`；添加实现后7项通过。独立测试审阅后新增人类@与引用优先级用例，并把易误用的can_execute字段改名为execution_confirmation_satisfied；最终同命令 `Ran 8 tests in 0.011s / OK`。

独立审阅：架构/安全视角一位审阅者批准；测试审阅者批准并提出上述两项改进，已处理；工程效能由任务规划者批准，研发由主代理批准。不是已完成整个CodeKit G3门禁。

六维自查：函数均为有限分支；无跨任务改动；成员前置只定义一次；未引通用权限框架；只依赖标准库；member/agent命名沿用WorkItem。无破坏性变更或schema改动；未提交。权限输入必须由服务端当前查询生成，绝不信任客户端自报。实际版本/状态/审批和资源检查仍由事务入口落实。
