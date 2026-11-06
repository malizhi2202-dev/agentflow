# T01 环境入口与阻塞记录

## 裁决

✅ 超时自决：沿用已形成的 G3 专家团 4/4 否决结论，选择由环境维护方提供**非秘密、可归属的登记测试 MySQL 验收入口**及五类合成身份的签发/实权核验路径。T01 未通过，W1/T02 锁定；父 issue 保持 `in_progress`。SQLite、本机未知实例或合成回归不计为登记 MySQL 验收。

## 失败证据

- 既有连接探针：`192.168.36.129:3306`，连接返回 111（`ECONNREFUSED`）。该地址当前仍未被证明为获批登记环境入口。
- 既有任务内新 datadir 初始化：失败，`OS errno 13`（权限拒绝）；不再尝试改系统/数据库配置或扩大权限。
- 既有架构设计复核：本机其他实例无法证明归属本任务，故不可替代登记测试库。
- T01 精确 verify 历史退出码：1，未通过。当前 checkout 中 `scripts/acceptance/check_evidence.py` 与本记录创建前的 `evidence/01-env.md` 均缺失；当前不得声称校验器或实时探针通过。
- 本轮重跑 TASK 精确 verify：`python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check`，退出码 2；stderr 摘要：Python 无法打开 `scripts/acceptance/check_evidence.py`（文件不存在），因此 `&&` 后的 `git diff --check` 未执行。
- 活动留痕尝试：`multica squad activity … action` 退出 5；stderr 摘要：`Invalid request: task is not a squad leader task`。本次裁决由 issue 评论记录。

## 环境维护方需提供的最小入口

1. 可达 MySQL `host:port` 或 socket 的非秘密连接标识及连通方式；不得提供或写入凭据。
2. 获批 `agentflow` schema 的非生产归属证明及本任务可用的隔离边界。
3. 五类合成身份（TASK 定义角色）的非秘密签发/创建路径，以及可核验每类身份实际角色权限的路径；不得读取既有凭据。
4. 只读数据库主体、可读 schema/表及只读范围；只读日志主体、日志位置/范围和允许访问方式。
5. 独立授权记录的受控位置或记录标识，须能对应授权范围、主体、期限和环境归属；不得把秘密放入仓库或评论。
6. 原始证据受控存放位置、最小访问主体、保留期限、清理责任人与核验方式。

## 2026-11-06 入口补充

- 根据 issue 最新回复，改测本机入口 `127.0.0.1:3307`：`timeout 8s mysql --no-defaults -h 127.0.0.1 -P 3307 -u root --connect-timeout=3 -Nse 'SELECT VERSION()'`，退出码 0；脱敏输出 `8.0.46-0ubuntu0.22.04.4`。使用 `--no-defaults` 避免读取客户端配置，查询仅取服务版本，未列出或读取 schema、表及业务数据。
- 此探针证明 MySQL 端点可连接，不证明该实例属于登记隔离环境、`agentflow` schema 可用、服务 datasource 归属、只读权限或五类身份可用；这些条件未核验前 T01 仍为 BLOCKED。

## 恢复条件

入口具备后，在获批边界内采集同批真实健康/权限探针和原始证据索引，逐项记录命令、退出码、批次与失败/未运行原因，再执行 TASK 中精确命令：

```sh
python3 scripts/acceptance/check_evidence.py --task T01 && git diff --check
```

目前不可重复报通过。任何凭据读取、系统/数据库配置变更或共享数据访问均等待人工审批或由环境维护方处理。
