# T09-3 视觉预处理首片

2026-11-30。只新增 group_vision_processing.py、test_group_vision_processing.py 与本总结；未改共享API、请求/worker、媒体授权、schema、配置或requirements。没有读取CLI凭据、调用视觉模型、生产迁移或重启。

## 环境与复用

应用venv无Pillow/pypdfium2，本机也没有pdftoppm/pdfinfo；不得声称应用已具备渲染依赖。在临时独立 `/tmp/af-vision-venv-5c2pz_j_` 安装并实测 **Pillow12.3.0、pypdfium2 5.15.2**；PyPDF2 3.0.1仅用于生成真实加密PDF测试夹具（复用项目现有测试库版本），不是生产预处理依赖。没有修改应用venv或系统安装。

复用 `group_video_processing._copy_source` 的已授权FD分块复制、普通文件限制、SHA256与deadline检查，不修改原模块；原FD位置保持不变。图像/PDF原生库只在独立Python worker加载，避免PDFium跨线程并发。可显式传 `python=隔离环境解释器`，未安装依赖时返回dependency_unavailable，不下载、不回退云端。

## 接口

```python
with prepare_visual_material(path_or_none, fd=authorized_fd_or_none,
        content_type='application/pdf', pages=[3, 1], python=vision_python) as result:
    images = result['images']
```

path与fd必须二选一。调用方负责当前附件ACL；当前函数不读取数据库、不发布下载URL。派生文件只在context内存在，消费/复制完退出即删除，调用方异常同样清理。同步接口须offload至线程。

- PNG/JPEG：真实魔数必须匹配声明类型，再实际解码验证；上限20MiB/40MP。损坏、截断和APNG多帧明确拒绝，不能静默将动画首帧当完整图。纠正EXIF方向、透明区合成白底、缩至1536最长边，重新编码JPEG并去除原EXIF/描述/ICC。输出附源SHA256、实际尺寸，图片page为null。
- PDF：最大100MiB/200页；真实PDFium逐页渲染，密码加密或损坏明确拒绝。默认最多渲染前20页，也可显式选择最多20个合法唯一页码，保留调用顺序和原1起始页码。每页渲染前检查页面几何，按最大1536边缩放；不初始化交互表单或JavaScript。
- 返回page_count、images、omitted_pages、complete_render及缺口。complete_render只表示本次全部页均已生成图片；始终 `understood:false`、`coverage:rendered_images_only`，缺口明确pages/image_not_interpreted与interactive_forms_not_rendered，预算未覆盖时还有page_budget_incomplete。不得把渲染当OCR或视觉理解。

## 资源与失败

每应用进程并发2，满额busy。私有临时目录、独立进程组、最小环境，无应用凭据/代理；2GiB地址空间、120CPU秒、5MiB单输出文件、禁core；墙钟默认60秒最多120秒，含复制与处理。结果JSON256KiB、派生总量64MiB，父进程轮询输出/取消。默认额度只可降低。

超时/取消/失败先kill/reap再删除临时文件。成功在yield文件前就回收worker，关闭重复PID kill回调，避免调用方持有context很久后PID复用风险。父进程校验派生文件名、尺寸、非symlink和JPEG头，不接受worker提供任意路径。

错误用稳定code，不回显原库错误、PDF路径或内容。资源限制不等于OS文件系统安全沙箱；可信解释器/库和调用方源授权仍是前提。

## 测试

真实Pillow生成PNG/JPEG和3页扫描PDF，PDF页分别红/绿/蓝，实测选[3,1]输出蓝/红图及正确页码；并用PyPDF2生成密码加密PDF。

RED：服务不存在时ImportError。首7项通过/1.649s；补加密/损坏PDF、APNG、缺依赖与busy后：

```text
cd backend
/tmp/af-vision-venv-5c2pz_j_/bin/python -m unittest tests.test_group_vision_processing -v
Ran 10 tests in 1.344s
OK (exit 0)
```

成功回收时间补强后仅定向验证新测试和取消边界：

```text
/tmp/af-vision-venv-5c2pz_j_/bin/python -m unittest tests.test_group_vision_processing.VisionProcessingTests.test_completed_worker_reaped_before_yield_not_again_on_context_exit tests.test_group_vision_processing.VisionProcessingTests.test_symlink_missing_runtime_timeout_and_cancel -v
Ran 2 tests in 0.339s
OK (exit 0)
```

共11个专项有分批通过证据；最终py_compile与目标diff-check exit0。覆盖魔数/像素/大小、真实色块和页码/遗漏页、EXIF方向与清理、缺依赖、并发、symlink、FD位置、超时/正在运行取消/回收、context异常清理。没有数据库逻辑，不建MySQL测试schema。

## 待接线

应用部署依赖/固定版本、群附件权限复核与派生物清理账本、WebP支持、文档材料合并、受限Responses视觉合同/HTTP测试及真实模型正向均未在本批实现。图片/扫描PDF只是可供后续模型消费的材料；AC图片理解和扫描PDF理解仍待验，不使用CLI登录或纯文本假装完成。

依据：[Pillow官方Image接口](https://pillow.readthedocs.io/en/stable/reference/Image.html)、[pypdfium2官方Python接口](https://pypdfium2.readthedocs.io/en/stable/python_api.html)。PDFium官方要求避免跨线程同时调用，本片以独立worker进程处理。
