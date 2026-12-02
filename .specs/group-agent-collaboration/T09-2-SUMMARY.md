# T09-2 带来源位置的文档与表格解析服务

2026-11-30。本批完成解析服务子合同：PDF页、MD/TXT/代码行、DOCX正文段和表格单元格、CSV记录与物理行、XLSX工作表与单元格。复用 `services/document_ingestion.py`，旧 `extract_text`/`chunk_text`/`SUPPORTED_EXTENSIONS` 的合同不变。未新增路由、迁移、持久解析任务或Agent材料执行接线；不声称用户已能通过群聊完成附件理解。未做生产迁移、服务重启或提交。

## 新合同与限制

`extract_document(path, ext, *, fd=None, limits=None, timeout=15)` 返回 `segments`（text+location）、`gaps`、`status`、`coverage: text_only`。complete只表示本入口支持的文本范围提取完毕，不表示图片/版式/图表已被理解；partial有明确缺口，empty没有可用文本。超限、损坏、加密、非UTF8、缺依赖、超时和资源耗尽抛带稳定code的 `DocumentParseError`，不返回貌似成功的截断全文。

- PDF逐页保留1起始页码；加密文档拒绝，少于20个非空字符的页标记 `page_requires_vision`，XObject标记视觉内容未解析。真实图片页PDF专项验证未伪造正文。
- MD/TXT/代码保留原行号和非空行内容，不运行代码或渲染Markdown。无效UTF8显式失败，旧接口的replace解码行为保留。
- DOCX按正文顺序输出段号或表/行/列；嵌套表、页眉/页脚/脚注/尾注/嵌入媒体列出缺口。既有旧接口仍只返回原段落文本。
- CSV使用标准库严格解析，多行字段保留记录行/列及物理line_start/line_end。公式形式字段仅作为字符串。
- XLSX用openpyxl只读双视图读取公式与已保存缓存值，`keep_links=False`，不运行宏、访问外链或重算公式。公式条目同时返回formula、cached_value和`cached_not_recalculated`来源，缺缓存与未重算均有gap。读取实际行避免伪造dimension隐藏后续单元格；表格图形/外链列出缺口。

默认硬上限：输入100MiB、PDF200页、表格总访问10000单元格、10000行/256列/20工作表、20000文本片段、500000字符；ZIP1000条目、总展开64MiB、单条16MiB，展开压缩比不超过1000。调用方只可降低这些限制。Office容器先检查ZIP/XML；拒绝路径穿越、宏、DTD/实体/外部实体和加密容器，不将ZIP解压到磁盘。

每次解析在独立Python子进程，CPU10秒、墙钟最多15秒、地址空间512MiB、禁core dump；每个服务进程最多2个并发解析，满额显式返回资源限制。传入最小环境和唯一获准输入FD，不传数据库/运行时凭据；只解析本地常规文件，拒绝符号链接。该措施是文档解析的资源边界，不是Codex运行时隔离资格证明。

`conversation_media.parse_group_attachment` 在短事务中核验当前群/工作区权限及私有草稿规则，打开既有安全下载FD，释放数据库锁后解析；返回前重新核验成员代次、附件状态和hash。解析时删除附件或退出再加入均丢弃旧结果，返回404。每个片段/缺口位置补attachment_id，source只包含附件ID、展示名与hash。调用方需放后台线程，本批未新增ASGI路由或后台调度。

## 依赖与验证环境

新增requirements：`openpyxl>=3.1.5,<4`、`defusedxml>=0.7.1,<1`。只在 `/tmp/af_docenv_brum7s6w` 隔离venv安装并验证openpyxl3.1.5/defusedxml0.7.1/et_xmlfile2.0.0；它只读复用现有venv依赖。现有运行venv没有安装变更，部署仍须按requirements装依赖。

公式与缓存值语义依据 [openpyxl 官方load_workbook文档](https://openpyxl.readthedocs.io/en/stable/api/openpyxl.reader.excel.html)。

## 测试证据

使用真实文件字节，不mock解析器；涉及鉴权的测试用随机 `af_test_*` MySQL及临时私有文件目录。所有命令的python为上述隔离venv；数据库runner凭据从已有环境文件读入，不打印。

RED：正确backend工作目录下新增MD用例，ImportError缺少extract_document，1项/0.003s。一次错误工作目录导致的import错误不计功能RED。首轮文件8项出现1个PDF夹具问题：PyPDF2 add_blank_page返回对象不同于writer保存对象，夹具实际写成空页；已修真实页对象并直接读取确认文字，不改解析逻辑绕过。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_documents -v
Ran 11 tests in 37.260s
OK (exit 0)
```

覆盖真实文字PDF页码/加密/损坏/空页、MD行及旧行为、DOCX段表、CSV多行与编码、XLSX公式缺缓存、输入/页/单元格/输出/ZIP限制、XML实体/宏拒绝、超时/符号链接，以及私有草稿/当前群/工作区/非成员权限和解析后删除/退出重加失效。

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_documents.LocatedDocumentTests.test_xlsx_cached_formula_and_cell_budget_use_real_workbook tests.test_group_documents.LocatedDocumentTests.test_missing_docx_parts_and_pdf_page_budget_are_explicit -v
Ran 2 tests in 1.387s
OK (exit 0)

python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_documents.LocatedDocumentTests.test_real_image_only_pdf_reports_vision_gap tests.test_project_memory_documents.TestProjectMemoryDocumentModels.test_shared_document_extraction_and_chunking -v
Ran 2 tests in 0.395s
OK (exit 0)
```

后两组补足真实缓存公式值、不重算、XLSX单元格预算、Word页眉缺口、默认201页拒绝、Office加密容器签名识别、真实image-only PDF和既有项目知识提取入口回归。累计14个新专项+1个旧回归通过；没有把初始11项记录改写成一次全量15项命令。py_compile和目标diff-check均exit0。

主代理随后将 `openpyxl 3.1.5` 与 `defusedxml 0.7.1` 安装进当前运行虚拟环境，并用该环境重新运行 `tests.test_group_documents`，14/14通过（32.765秒）。独立安全复审未发现确定阻断；父进程读取子进程输出的峰值缓冲依赖子进程输出预算，后续真实大文件压测仍需观察。

## 待交付范围

解析结果暂不持久化，没有进度/重试API、前端解析状态、材料预览、引用跳转或冻结至Agent scope的接线。群附件请求仍明确409，不能把解析函数通过等同于Agent已理解附件。扫描PDF/图片视觉、视频、ASR与真实模型调用分别待后续任务；未处理内容保留缺口。大规模文件延迟/内存峰值和部署重启后的实际解析任务未做运行验收。
