# 仓库目录整理

按 CodeKit 压缩路径执行，本文件合并最小需求与设计。目标是清理根目录临时脚本、无依赖的空锁文件和可再生缓存，给目录/脚本增加准确导航；不重构生产模块或改动部署入口。

引用检查：全仓隐藏文件检索已排除.git、依赖、工作树和原始证据；根目录临时脚本、backend/test_import.py、backend/_init_db.py没有生产/CI引用。两个域手工脚本仍有历史参考价值，移入scripts/manual/legacy；demo.gif为English README依赖，移入docs/assets并更新链接。backend/package-lock.json只有空packages且后端没有package.json，删除。

历史工作树含未提交文件，使用git worktree move移到项目外归档，核对移动前后的Git状态字节一致；保留主仓原始证据checkout。清理缓存前确认systemd运行目录为主仓backend/frontend，依赖及运行数据保持原位。
