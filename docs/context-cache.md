# Agent Flow 记忆缓存与轮次更新

## 接入

本机 Windows 实例可使用当前用户目录下的便携 Redis。项目启动脚本 `scripts/start-backend.ps1` 在本地配置 `AF_LOCAL_CONTEXT_REDIS=1` 时会检查 6379 监听状态。端口空闲且可执行文件的 SHA-256 与 `AF_LOCAL_REDIS_SHA256` 一致时，从 `%LOCALAPPDATA%\AgentFlow\cache-redis` 下带有 `agentflow.conf` 的安装目录启动 Redis。此选项不会注册 Windows 服务。更换安装包后须重新核验发布哈希和可执行文件哈希。

该本机实例只绑定 127.0.0.1，关闭 AOF 和 RDB 自动保存，内存上限 256 MiB。Redis 密码和上下文加密密钥在被 Git 忽略的 `backend/.env` 中，不能把该文件复制到客户端或提交到代码仓库。使用 `REDIS_URL` 时群聊和上下文共享缓存实例，只有上下文缓存使用上述应用层加密。切换远端时关闭本机启动选项并替换连接地址。

本机默认使用进程内 LRU。多实例共享 Redis 时，各个 API 节点应指向同一 MySQL 地址和库名、同一个 Redis 服务及同一个高熵的 CONTEXT_CACHE_KEY。密钥由部署环境注入，不能提交到仓库。没有专用密钥时沿用 ENCRYPTION_KEY。若两者都缺少，仅使用进程内缓存。

| 环境变量 | 作用 |
| --- | --- |
| CONTEXT_REDIS_URL | Redis 连接地址，支持 redis:// 或 rediss://。未设置时复用 REDIS_URL |
| CONTEXT_CACHE_KEY | 所有节点共享的独立加密密钥，建议使用随机生成的 32 字节以上密钥 |
| CONTEXT_REDIS_SENTINELS | 逗号分隔的 Sentinel 地址，例如 s1:26379,s2:26379,s3:26379。设置后优先于直连 |
| CONTEXT_REDIS_MASTER | Sentinel 中的主节点服务名，默认 agentflow |
| CONTEXT_SENTINEL_PASSWORD | Sentinel 认证凭据 |
| CONTEXT_REDIS_PASSWORD | Sentinel 模式下的数据节点密码，也用于示例容器启动 |
| CONTEXT_CACHE_DISABLED | 设为 1 并重启即可停用上下文缓存，原数据库和群聊缓存不受影响 |

单节点共享 Redis 的容器示例在 deploy/context-cache.compose.yaml。设置随机字母数字密码 CONTEXT_REDIS_PASSWORD 后运行 `docker compose -f deploy/context-cache.compose.yaml up -d`。从同一私有网络连接 `redis://:<密码>@context-redis:6379/0`，将实际地址注入 API 进程的 CONTEXT_REDIS_URL。示例未暴露宿主机端口。跨主机部署可使用已有的 TLS Redis 服务或私网 Sentinel 集群。示例单容器不提供故障切换。缓存可重建，不要和任务租约、持久化队列共用可淘汰实例。

## 一致性与边界

- 先在数据库按当前权限、挂载关系、查询范围和有效期筛选，读取元数据及正文 SHA-256。键包含数据库标识、表、作用域、记录 ID 和内容指纹。不同版本不会互相覆盖。命中可省掉正文传输，数据库仍需做权限查询和内容摘要计算。冷读会多一次批量取正文。
- 进程内上限约 32 MiB 或 8192 项，45 秒过期。Redis 共享正文采用 AES-GCM 加密，绑定缓存键，30 分钟过期。单条超过 128 KiB 时跳过缓存。Redis 失败后本进程暂停访问共享层 10 秒。旧值过期前可能仍在底层存储，删除后不能通过新查询命中。
- 聊天以平台实际发起的模型调用为边界。每次追加模型调用重新检索普通记忆与项目资料，复用未变正文，记录新版本指纹。旧消息不重写。删除、撤权、来源失效、任务取消不等待下一轮。写操作前严格校验。项目关键说明、技能和受控任务执行保留原有严格保护。
- CLI 内部不可见的循环无法插入新提示词。远程任务在新领取或检查点续跑时重新组装上下文，不能将平台外部 CLI 的内部步骤视为平台轮次。
- 不缓存授权结论、执行租约和结算结果。永久记忆完全相同的重复写入不刷新时间戳，有 TTL 的写入仍续期。
- 管理员在「监控 → 执行预算 → 上下文缓存」查看当前进程启动后的累计命中、回源条数和降级状态。负载均衡环境应按进程采集，不能把单进程计数当作集群总计。

## 多实例验收

先让节点 A 读取一份有权限的记忆资料，再让冷启动的节点 B 以同一账号读取，确认 B 的共享命中增加。更新正文后重复读取应出现新版本。撤销权限后检查两个节点均不可继续读取。最后在测试环境断开 Redis，确认应用可回源并在恢复后重新写入共享缓存。
