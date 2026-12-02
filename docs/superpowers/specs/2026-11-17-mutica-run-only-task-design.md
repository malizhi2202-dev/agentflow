# Mutica run_only 任务语义

## 意图

让 AgentFlow 自动化的 `run_only` 与 Mutica Autopilot 一致：每次有效触发都创建一条可追踪的 Agent/团队任务并进入现有任务派发队列，不创建独立 issue。任务详情、执行对话、运行日志继续复用 AgentFlow 的任务实体。

## 目标与边界

- 自动化运行记录关联任务 ID；队列任务期间运行保持 `running`，按任务及其执行 run 的终态同步为 `completed`、`failed` 或 `cancelled`。
- schedule、webhook、API、手动触发共享同一条执行路径；运行时离线时保留任务队列，恢复后继续。
- `create_issue` 保留现有语义：创建可见任务后，自动化“创建/派发”阶段即完成；任务自身继续独立运行。
- 不新增数据库列；复用 `WorkItem.automation_run_id`、`AutomationRun.task_id` 和 `WorkItemRun`。
- 不改变 AgentFlow 的七态任务状态机、权限检查及团队领导者派发规则。

## 做法

1. 让 `run_only` 使用现有任务创建与派发路径，保存自动化运行到任务的链接并保持运行中。
2. 后台调度器扫描已链接任务，按任务终态推进自动化运行；未结束任务不进入自动化超时重试逻辑。

## 风险与验收

- 任务创建后、自动化运行写回 task_id 前进程中断时，唯一 `automation_run_id` 允许重试时复用原任务，防止重复派发。
- 任务 Agent 离线时任务和工作项 run 保持排队，不提前判失败。
- MySQL 回归覆盖单 Agent、团队领导者、成功/失败/取消、进程恢复及幂等；前端检查任务链接和运行状态呈现。
