# 子任务阶段实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Each task must be completed and verified before moving to the next.

**Goal:** 为子任务增加可选阶段、阶段进度和幂等的父任务阶段唤醒，保持七状态及现有授权语义。

**Architecture:** 在 `work_items` 添加 nullable stage；由协作服务集中计算隐式整体屏障和显式阶段前沿。单项状态变更、批量最终快照、stage 修改及删除父任务都经过该屏障规则。任务详情按全量可见子任务分组展示阶段进度。

**Tech Stack:** FastAPI、SQLAlchemy、MySQL、React 18、TypeScript、Vitest。

**Spec:** `docs/superpowers/specs/2026-11-17-task-child-stages-design.md`

## Global Constraints

- 只支持 MySQL；所有迁移、后端集成、实际 HTTP 验收均用隔离 MySQL schema，不使用 SQLite。
- 保持七个独立任务状态、现有项目/团队权限、任务可见性和调用者身份。
- Stage 只用于父子任务屏障，不代替状态/受理门禁，不自动启动后续阶段。
- 显式阶段下，未分阶段兄弟显示在未分阶段组且不参与阶段屏障；无显式阶段时所有兄弟构成一个隐式阶段。
- 父任务运行与阶段唤醒的去重键必须稳定；同一批跨阶段终态更新每个父任务最多唤醒一次。
- 每个实现任务先写 MySQL/前端回归并观察 RED，再写最少产品代码并观察 GREEN。

## Review Focus

1. **部分分阶段**：有 stage 的兄弟进入阶段屏障，NULL 兄弟不参与且在 UI 明示；验证其不会被误算入阶段计数。
2. **完成顺序**：后续阶段先完成不得越过较低未完成阶段；取消关闭屏障但不计作 done。
3. **批量写入**：一次关闭多个阶段按最终快照选最高关闭阶段，不能产生过时评论或多条父 run。
4. **可见性分页**：阶段统计必须遍历当前用户可见的全部子任务，不得从当前页计算或泄露不可见子任务计数。
5. **结构变更**：父任务删除后解除关联子任务必须清 stage；stage 输入拒绝 bool、非整数、零、负数和 INT 溢出。

---

### Task 1: MySQL stage schema 与任务 API 字段

**Files:**
- Modify: `backend/models/collab.py`
- Modify: `backend/migrations.py`
- Modify: `backend/services/collab_service.py`
- Modify: `backend/routes/tasks_api.py`
- Test: `backend/tests/test_child_completion_wakeup.py`
- Test: `backend/tests/test_migrations.py`

**Interfaces:**
- `WorkItem.stage: int | None`；`WorkItem.to_dict()` 输出 `stage`。
- `create_item(..., stage: int | None = None)` 写入字段。
- API 字段校验统一拒绝非子任务 stage、bool、非整数、非正数及大于 `2147483647` 的值。
- `GET /api/tasks/{id}/children` 的响应新增 `stages` 汇总，但原 `tasks/total/limit/offset` 保持兼容。

- [x] **Step 1: 写失败测试**：MySQL migration 幂等增加 `work_items.stage INT NULL`；model 序列化；API 创建子任务设 stage、顶层设 stage 返回 400、PUT 修改/清除 stage、非法边界返回 400；children summary 只计入全部可见任务。
- [x] **Step 2: 运行测试确认 RED**：`AGENTFLOW_TEST_DATABASE_URL=... python ../scripts/run_backend_mysql_tests.py -m unittest tests.test_migrations tests.test_child_completion_wakeup`；预期字段/迁移断言失败。
- [x] **Step 3: 实现迁移与字段**：新增 `095_work_item_child_stages`，按迁移账本现有幂等和 down-registration 模式增加可逆记录；更新 model/service/serializer 和单项创建、更新、children API。
- [x] **Step 4: 运行定向 MySQL 测试**：同 Step 2；预期全部通过，重复 init 无重复列错误。

### Task 2: 阶段屏障规则和幂等父任务唤醒

**Files:**
- Modify: `backend/services/collab_service.py`
- Test: `backend/tests/test_child_completion_wakeup.py`

**Interfaces:**
- 新增纯计算/数据库解析 helper，输入全量兄弟和候选终态事件，输出是否关闭屏障、关闭阶段、下一未完成阶段、阶段计数与稳定 fingerprint。
- `queue_child_barrier_wakeup()` 接受已提交最终快照及本次完成子任务集合；单项变更和 stage 重排复用同一规则。
- 系统汇总评论分别报告 done / cancelled / open，不把取消写成成功。

- [x] **Step 1: 写失败测试**：无显式阶段维持全体终态屏障；Stage 2 先完成时不唤醒；Stage 1 及此前全部 terminal 才唤醒；取消关闭但另计；重开后再次终结产生新屏障；队列/运行中父 run 阻止重复唤醒。
- [x] **Step 2: 运行确认 RED**：`AGENTFLOW_TEST_DATABASE_URL=... python ../scripts/run_backend_mysql_tests.py -m unittest tests.test_child_completion_wakeup`；预期阶段字段不存在或整体屏障行为不符。
- [x] **Step 3: 实现统一解析**：按设计规则排序阶段，忽略显式分阶段集合中的 NULL 项；以父 ID 和最新状态事件/阶段快照产生幂等 run ID；summary 给出进度和下一阶段。
- [x] **Step 4: 运行 MySQL 测试**：同 Step 2；预期所有阶段顺序和幂等用例通过。

### Task 3: 单项、批量与 stage 编辑入口统一最终快照

**Files:**
- Modify: `backend/services/collab_service.py`
- Modify: `backend/routes/tasks_api.py`
- Test: `backend/tests/test_child_completion_wakeup.py`
- Test: `backend/tests/test_v25_assign_run.py`

**Interfaces:**
- `change_status(..., wake_parent: bool = True)` 允许批量路径暂缓父唤醒；非批量调用默认行为不变。
- 批量更新收集变为 terminal 的子任务，所有任务字段提交后按父 ID 分组调用一次最终屏障评估。
- `PUT /api/tasks/{id}` 的 stage 更新比较变更前后屏障；只有新关闭阶段前沿或阶段快照变化确实形成新的推进时才唤醒。
- 父任务删除解绑子任务时在同一更新中清空 stage。

- [x] **Step 1: 写失败测试**：单项最后一个子任务关闭当前阶段可唤醒；批量跨多阶段闭合只生成一条最终阶段汇总；输入顺序互换结果相同；stage 移动关闭前沿会评估一次；删除父任务清除遗留子任务 stage。
- [x] **Step 2: 运行确认 RED**：`AGENTFLOW_TEST_DATABASE_URL=... python ../scripts/run_backend_mysql_tests.py -m unittest tests.test_child_completion_wakeup tests.test_v25_assign_run`。
- [x] **Step 3: 接入统一屏障**：为批量路径延迟 parent wake，最终聚合；stage 更新仅在确实推进前沿时调用；解绑时清 stage。
- [x] **Step 4: 运行定向 MySQL 回归**：同 Step 2；检查既有批量派发、通知和状态事件语义无回归。

### Task 4: 任务详情阶段编辑、进度与分页呈现

**Files:**
- Modify: `frontend/src/pages/TaskDetail.tsx`
- Modify: `frontend/src/styles/project-tasks.css`
- Test: `frontend/src/__tests__/task-detail-actions.test.tsx`
- Test: `frontend/src/__tests__/project-detail-tabs.test.tsx`

**Interfaces:**
- Children API 子任务行包含 `stage`，`stages` summary 为全量可见任务统计。
- 创建子任务表单可选 stage；当前详情中的子任务可以修改或清除 stage。
- 分组为显式“阶段 N”与“未分阶段”；无显式阶段时保留单一子任务组；七状态原样显示。

- [x] **Step 1: 写失败前端测试**：设置/清除阶段请求正确，阶段分组和计数正确，分页 summary 不随当前页缩水，服务端错误对用户可见，七个状态选项未变化。
- [x] **Step 2: 运行确认 RED**：`cd frontend && npm test -- --run src/__tests__/task-detail-actions.test.tsx`。
- [x] **Step 3: 实现最少 UI**：复用现有 TaskDetail 创建表单、子任务行和分页，不引入新依赖；阶段调序和更新由服务端负责。
- [x] **Step 4: 运行前端定向测试**：同 Step 2；随后 typecheck 与 build。

### Task 5: 全量任务回归、真实 MySQL/HTTP 验收与留痕

**Files:**
- Modify: `docs/multica-functional-alignment.md`
- Modify: `docs/superpowers/specs/2026-11-17-task-child-stages-design.md`
- Test: `scripts/e2e/run_functional_acceptance.py` 或新增隔离 MySQL HTTP 场景

**Interfaces:**
- 真实 HTTP 使用 DSh、Codex 两种本机 runtime；场景包含阶段 1 关闭、阶段 2 仍 backlog、父 Agent 收到汇总、人工/Agent 决定推进阶段 2，以及跨阶段批量关闭。
- 接受报告记录 MySQL schema 标识、检查名、Agent runtime、run 状态和结论；测试 schema 自动清理。

- [x] **Step 1: 增加/扩展真实 HTTP 验收场景**：必须断言一阶段完成即有一个父 run、二阶段未被自动激活、阶段汇总正确且取消项非成功。
- [x] **Step 2: 运行隔离 MySQL + FastAPI + DSh 真实 CLI 验收**：`AGENTFLOW_TEST_DATABASE_URL=... ACCEPTANCE_RUNTIME=dsh PYTHONPATH=backend:scripts python scripts/e2e/run_functional_acceptance.py`。
- [x] **Step 3: 运行 Codex 同场景**：替换 `ACCEPTANCE_RUNTIME=codex`；验证相同业务结论。
- [x] **Step 4: 跑相关完整门禁**：任务、恢复、团队、自动化相关 MySQL 套件；前端全量测试、typecheck、production build、`compileall`、`git diff --check`。
- [x] **Step 5: 应用迁移并重启本机服务**：确认 migration 095 在服务数据库、`/api/health` consistent、前后端 HTTP 200；将真实验收证据回填本文档并更新 S-align 状态。

## Self-Review

- 设计目标均有对应 Task：数据契约、阶段屏障、单项/批量/stage 编辑、UI、DSh/Codex真实 MySQL 验收。
- 五类 Review Focus 均已纳入对应测试步骤。
- 所有阶段使用 nullable MySQL signed INT，边界与设计一致；API、列表 summary 与 UI 名称一致。
- 批量流程明确先完成最终数据写入再分父聚合；所有测试均使用 MySQL。
- 不包含全局蜂群、对话混合 Agent、决策模型训练等后续需求。
