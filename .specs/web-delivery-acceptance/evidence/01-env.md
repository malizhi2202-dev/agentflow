# T01 环境、身份与证据核验

批次：`T01-resume-2026-11-05-02`。核验对象：当前挂载 worktree 的 `9d12df41` 和本机 AgentFlow 测试运行时。命令不读取/输出环境变量、密码、token 或服务配置内容；未连接生产环境，未执行数据库查询或写操作。

Checkpoint `5212a92e` 的既有结果按原样保留：`python3 scripts/acceptance/check_evidence.py --task T01` exit 2，结论 BLOCKED；`git diff --check` exit 0。调度说明本轮挂载基线为较早的 `ba67191f`；实际挂载 HEAD 为 `9d12df41`，checkpoint 提交 `5212a92e` 可从本地另一分支读取。未 reset/覆盖任一分支提交。本轮只恢复 T01 声明的 evidence 与 checker，并按当前挂载上的 TASK 将 TASK.md 纳入 T01 write_files；未恢复 checkpoint 中超出当前 write_files 的 `logs/t01-service-probe.jsonl`。

## 逐项状态

- environment_isolation: BLOCKED — 本机 AgentFlow 服务可归属到测试工作区，但尚无非敏感部署标识可证明 `192.168.36.129` 与该本机服务是同一获批隔离实例；未据此推定网络隔离。
- service_ownership: PASS — `systemctl --user show agentflow-backend.service --property=LoadState,ActiveState,SubState,MainPID,FragmentPath,WorkingDirectory,User,StandardOutput,StandardError` 输出 `LoadState=loaded; ActiveState=active; MainPID=1921; FragmentPath=.../agentflow-backend.service; WorkingDirectory=.../agentflow/backend; StandardOutput=journal`；`/proc/1921/cgroup` 归属 `.../app.slice/agentflow-backend.service`。输出路径已缩写；没有读取 unit 的 Environment/EnvironmentFile。
- database_datasource_schema: BLOCKED — `backend/database.py` 入口由 `DATABASE_URL` 决定、源码默认 SQLite；本轮未读取运行进程环境或凭据，故实际 datasource 与 `agentflow` schema 对应关系未证实。`ss -ltnp` 显示本机 `127.0.0.1:3306` 和 `:3307` 有监听，`:3307` 属 `mysqld` cgroup `agentflow-mysql.service`；这不证明后端使用该实例或 schema。此前 `5212a92e` 证据对远端 `192.168.36.129:3306/3307` 记录 ConnectionRefused；本轮不将端口号当作固定前提，也不把远端拒绝解释为本机服务情况。
- business_logs: BLOCKED — 后端 unit 的 `StandardOutput=journal`；当前项目根 `logs/` 与 `.logs/` 均不存在。尚未确认业务事件日志的实际来源、只读主体、授权范围和留存策略，未读取 journal。`logs/t01-service-probe.jsonl` 属 checkpoint 中的客户端请求记录，不是服务端业务日志；因其不在当前 T01 `write_files` 清单，本轮未恢复/改写该文件。
- identity_guest: BLOCKED — 仅有角色名称，无实际合成账号/临时登录材料和角色映射证据；未登录。
- identity_admin: BLOCKED — 仅有角色名称，无实际合成账号/临时登录材料和角色映射证据；未登录。
- identity_owner: BLOCKED — 仅有角色名称，无实际合成账号/临时登录材料和角色映射证据；未登录。
- identity_participant: BLOCKED — 仅有角色名称，无实际合成账号/临时登录材料和角色映射证据；未登录。
- identity_operator: BLOCKED — 仅有角色名称，无实际合成账号/临时登录材料和角色映射证据；未登录。
- raw_evidence_inventory: NOT APPLICABLE — 本次未产生截图、HAR、响应原件或逐请求业务日志原件；仅有下述脱敏摘要，不以空扫描代表真实业务验收通过。
- text_evidence_scan: NOT APPLICABLE — 当前 `evidence/raw/` 不存在，没有原始文本证据可扫描。
- screenshot_ocr: NOT APPLICABLE — 当前没有截图原件；按 T01 规则 OCR 只适用于实际截图。不得把 OCR 工具缺失扩大为无截图时的环境阻塞。
- retention_and_access: BLOCKED — 本轮没有原始件，不适用临时原件清理；后续证据的访问主体/范围、留存期限及到期清理记录尚无核验材料。

## 实际服务与权限探针

命令：`systemctl --user show agentflow-backend.service --property=LoadState,ActiveState,SubState,MainPID,FragmentPath,WorkingDirectory,User,StandardOutput,StandardError`。摘要：unit active，MainPID 1921，工作目录为 backend，标准输出 journal。命令：`ss -ltnp`（仅记录目标端口和进程归属，不公开其他进程参数）。摘要：本机 8000/5173 与 DB 3306/3307 有监听；8000 由 backend cgroup 进程持有，3307 由 mysql cgroup 进程持有。

命令：`curl --max-time 4 -sS -o /dev/null -w 'health_http=%{http_code}\n' http://192.168.36.129:8000/api/health`；输出 `health_http=200`。命令：对 `/api/projects`、`/api/auth/me`、`/api/roles` 逐一执行同类无认证 GET；输出各为 `http=401`。以上仅证明健康端点可应答及匿名请求被拒绝，不证明五类身份实权、实际 datasource/schema、数据库业务状态或请求日志链路。

上述 `systemctl`、`ss`、四次 curl 命令 exit 0。当前实际 verify：`python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check` → exit 2，逐项输出 service_ownership PASS、raw_evidence_inventory/text_evidence_scan/screenshot_ocr NOT APPLICABLE，其余环境隔离、DB/schema、业务日志、五身份、访问/留存 BLOCKED；由于 `&&` 短路，单独执行 `git diff --check` → exit 0。校验器扫描流程对 `evidence/raw/` 实际文件逐件分类：文本按 UTF-8 扫描凭据/邮箱/手机号/中国身份证模式；图片才调用 tesseract OCR 并扫描 OCR 文本；目录/文件要求 0700/0600，扫描诊断只输出位置和类别。本轮没有 raw 文件，故只记录 NOT APPLICABLE，不报告扫描通过。

## 最小外部缺口

1. 测试环境 owner 提供 `192.168.36.129` 的非敏感实例/部署标识，与本机服务是否同一实例的对应说明；不需要密钥。
2. 服务 owner 指明当前运行服务实际 datasource 的非秘密标识，以及获批 `agentflow` schema 的只读连接入口/主体；不得以盲试端口或自造连接串替代。
3. 服务 owner 指明业务日志来源/路径、可用只读主体及授权范围、留存期；当前 unit 显示 journal 输出，仅此不足以证明业务事件范围。
4. 测试 owner 为 guest/admin/owner/participant/operator 提供隔离环境临时合成登录材料或签发流程，并确认身份到角色映射及允许/拒绝的验证操作。材料通过安全渠道提供，禁止写入工件/命令记录。
5. 数据 owner 确认原始证据访问范围、保留期限和到期清理责任。只有生成截图时才需要另行提供/批准 OCR 能力。

## 跨任务失败检查与结果

已查阅 `.specs/LESSONS.md` 的 L-014：该条针对真实 app 测试库隔离/迁移导致的假绿；本 task 仅以只读方式识别运行服务和 datasource/schema，未运行应用测试、未变更数据库或重试迁移，差异是本轮不执行 L-014 的测试/迁移方案。

`T01_RESULT=BLOCKED`。五类身份实权、服务 datasource/schema、业务日志范围和隔离实例对应关系仍缺真实证据，W1 保持锁定。匿名 401、本机端口监听和客户端健康响应均不折算为上述验收通过。
