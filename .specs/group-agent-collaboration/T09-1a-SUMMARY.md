# T09-1a 群附件私有存储基础

2026-11-30。完成元数据、受控上传/下载（含 Range）、删除和孤儿清理。未完成消息绑定（T09-1b），不声称图片/PDF/语音/视频已可随消息发送或已能理解内容。没有生产迁移、重启或提交。

## 复用与行为

检查 `backend/services/task_attachments.py`，复用 sanitize_filename、UUID、私有目录/原子写和持久清理的模式；没有复用其一次性持整文件 bytes 的写法，也没有伪造 task_id。新增 `services/conversation_media.py`，独立 GROUP_ATTACHMENT_UPLOAD_ROOT，不公开静态目录。

上传先检查当前工作区/群成员并登记 uploading 保留配额，释放数据库事务后解析受限 multipart。每次最多一个 file，无额外字段，头部上限16KiB，请求总量受单文件限额+固定协议开销约束。Starlette 使用 spool，随后按64KiB分块读取、限额、hash、写盘、fsync，最后原子 rename；失败清 .part 并持久记录清理意图。最后重新核验当前成员与代次，成员中途退出再加入也不能完成旧上传。

单附件100MiB、图片20MiB沿用设计默认。新增部署可调 GROUP_ATTACHMENT_QUOTA_BYTES 默认1GiB/群，上传中按100MiB预留；每人每群最多20个未发送附件。文件名仅作显示，实际路径由 workspace/conversation/服务端UUID生成，不含用户文件名。签名校验覆盖常用图片/PDF/音视频；未知格式保存为安全下载附件，不执行、解压或分析。签名匹配不代表完整格式/页数/时长验证，解析阶段另验。

上传完成状态 uploaded，未绑定消息仅上传者能下载。下载/HEAD/Range 均重验当前工作区与群成员；下载使用短事务逐块检查成员代次与附件状态，撤权/删除停止后续块并关闭 FD。私有响应 no-store、nosniff、强制 attachment，支持单区间与suffix Range。文件/目录符号链接不用于读取其他路径。

删除先使URL失效并写清理账本；过期未发送上传由worker清理，unlink失败可重试。未绑定 uploading TTL1小时、uploaded TTL24小时。清理账本无父外键，工作区删除先登记文件清理再删元数据，其他群文件保留。已绑定 deleted 元数据将保留供消息幂等/显示使用，物理文件清除不恢复下载权限。

## Schema与API

现场最高201，本片新增 `202_conversation_attachments`：ConversationAttachment（opaque UUID、conversation、可空message、uploader、filename/MIME/size/hash/status/created/expiry）；同会话 message 复合FK、大小非负；ConversationAttachmentCleanup（UUID、workspace/conversation、attempts/last_error/created）可在工作区删除后继续处理。任何元数据或清理账本存在时，down在全部DDL前拒绝；空表可以无损down/up。

- POST/GET `/api/chat/groups/{id}/attachments` 上传及列举可见附件。
- GET/HEAD/DELETE `/api/chat/groups/{id}/attachments/{opaque_id}` 鉴权下载/Range/删除；返回download_url含workspace标识但仍需登录，不能凭URL越权。
- 复用既有30秒清理周期；整轮私有文件清理已放入独立线程，线程中创建/关闭Session，不让锁等待阻塞ASGI。

## 验证证据

真实随机 af_test_* MySQL与临时上传目录；python为 `/home/malizhi/ai/agentflow-data/venv/bin/python`。初始RED：上传入口404，1 failure / 15.847s。首轮6/6，39.837s。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_attachments tests.test_group_requests_schema.GroupRequestNodeCompatibilityTests.test_workspace_delete_cleans_request_nodes_and_task_after_running_guard tests.test_workspaces_api.WorkspacesApiTests.test_workspace_delete_requires_owner_and_protects_default_workspace tests.test_task_attachments.TaskAttachmentTests.test_upload_list_download_and_delete_attachment tests.test_migrations_discipline.TestMigrationDiscipline.test_each_migration_is_idempotent_on_its_own -v
Ran 15 tests in 81.886s
OK (exit 0)
```

覆盖基本上传/私有草稿/下载/Range/删除、空文件/超限/MIME伪装、真实成员与工作区权限、不同原始格式保存但不分析、过期/失败unlink重试、工作区删除、上传途中撤权、下载中撤权关闭FD、符号链接和配额、重复迁移/同会话FK/安全down；回归工作区保护、请求节点清理与旧任务附件。

真实浏览器联调暴露SSE同步MySQL会阻塞ASGI。修复SSE三处DB调用后，同类风险也在async上传中修复：reserve/finalize/abandon都在线程内拥有独立Session，上传解析/读写期间不保留请求Session或数据库锁。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_sse_concurrency tests.test_group_attachments.GroupAttachmentTests.test_revocation_between_stream_write_and_finalize_abandons_upload tests.test_group_attachments.GroupAttachmentTests.test_upload_private_draft_download_range_delete_and_durable_cleanup -v
Ran 4 tests in 41.149s
OK (exit 0)
```

此时concurrency模块有真实单worker Uvicorn的SSE与上传锁等待两项：MySQL工作区行锁被另一线程持有时，无关HTTP路由仍能响应，释放锁后原请求正常完成。SSE的独立RED→GREEN/旧事件回归见T03-3增补。py_compile及目标diff-check exit0。

后续T09-1b才接消息原子绑定、附件集合幂等、附件状态与事件/Redis水位；媒体理解仍由后续任务单独验收。共享migrations/models注册/group_chat_api已交还主代理推进T07，后续b优先只改service/test。

补充后台清理线程专项目令：`python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_sse_concurrency.BackgroundCleanupThreadTests -v`，1/1，0.530s，exit0。确认整轮清理位于非ASGI线程并可取消等待。
