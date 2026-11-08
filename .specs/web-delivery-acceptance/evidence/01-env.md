# T01 · W0 当前执行检出隔离环境

- 本轮状态：**BLOCKED**；当前执行 SHA：`9c2ff355b976b6855d50d6de644cad27f7d70339`；批准任务源 `4e15a22ff10a0cca606d41541070133ed54b96fc` 是其祖先。
- 授权来源：W0 既有本机 MySQL 授权评论 `01a1b6be-099c-7354-8836-4bc57d2fb157`；本轮另获用户授权跨工作区文件交接、依赖安装及隔离数据库读写，但明确排除数据库权限配置修改。
- 环境探针：`mysql -h 127.0.0.1 -P 3307 -u root -Nse 'SELECT VERSION(), @@port, @@hostname'` 返回 `8.0.46-0ubuntu0.22.04.4 / 3307 / ubntu`。本探针只证明本机 MySQL 可达；没有读取其他 schema、创建 schema、创建用户或执行 GRANT。
- 原件：当前 SHA 的 `T01/raw`、`T01/local-runtime` 与独立 manifest 均未采集；未生成同 SHA API 健康、只读主体成功读取/写入拒绝或受限日志权限原件。其他 checkout 的原件 SHA 不同，未复用。
- 阻断原因：W0 验收要求为隔离 schema 建立专用只读主体并实测服务端写拒绝；当前授权明确不允许修改数据库权限配置，且没有已预置、范围仅限该 schema 的只读主体可用。不得以 root、只读事务或应用层校验替代账户级权限证据。
- 状态：W0 **NOT_VERIFIED**；W1a locked；T02 live batches 0；登记远端与 `./logs` 为 `NOT_VERIFIED`。
