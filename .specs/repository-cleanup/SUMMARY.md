# 整理结果（2026-12-02）

- 删除8个无生产/CI引用的一次性验证脚本或空依赖锁：根目录5个 `_test_models.py` / `_verify_*.py`；backend/test_import.py、backend/_init_db.py、backend/package-lock.json。删除前的原文件已放在项目外归档；Git亦可回读原版。
- 两个域手工测试从根目录移到scripts/manual/legacy；演示图移到docs/assets并更新English README。逐字节核对3个移动文件与原提交一致。
- 4个旧工作树使用git worktree move迁到项目外；含未提交内容，移动前后Git状态字节一致。保留原始验收证据checkout及现有/specs路径。旧会话笔记和遗留audit同样归档。
- 删除22处生成缓存/空目录；补充忽略规则。node_modules、运行数据、现有构建输出保持可用。
- 重写两份README的过期目录树，移除不准确的模块数量和虚构嵌套agentflow目录；新增scripts和docs导航。

本机归档：/home/malizhi/ai/agentflow-data/archives/repository-cleanup-20261202-154023/。manifest.json记录原位置与新位置，obsolete-files保存删除前原件。项目目录由约4.3GiB降到约1.1GiB，主要通过移出3.2GiB旧工作树实现；这不代表释放了同等磁盘空间。

验证：
- 三个移动文件内容一致；新增Markdown本地链接逐一存在；English README演示图目标存在。
- bash -n 两个迁移的手工脚本通过，未执行其资源写入操作。
- git diff --check及cached --check通过。
- 仅保留main分支；4个旧工作树位于外部归档、保持detached且内容保留。
- agentflow-backend/frontend systemd服务均active；5173返回200，8000受保护接口返回401（认证正常拦截）。
- 本次是目录/文档/无引用脚本清理，未重复运行全量业务测试。
