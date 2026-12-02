# T09-4 视频隔离预处理首片

2026-11-30。新增 `backend/services/group_video_processing.py`、`backend/tests/test_group_video_processing.py` 和本总结；未修改 conversation_media/config/README/共享API、模型或数据库。没有生产迁移、重启或模型调用。

## 行为与复用

检索 `rg --files backend/services | rg '(video|ffmpeg|media_processing)'` 未发现既有视频处理服务。使用本机 `/usr/bin/ffprobe`、`/usr/bin/ffmpeg`（实测版本4.4.2-0ubuntu0.22.04.1），标准库管理子进程和临时目录，沿用文档/语音服务的有限资源工作模式。

同步上下文接口：

```python
with preprocess_video(path, limits=VideoLimits(), timeout=90, cancel=event) as result:
    # 在本作用域复制/消费需要保留的派生文件，退出后文件即删除。
    frames = result['frames']
    audio = result['audio']
```

也可使用 `fd=已经过权限校验的文件描述符` 代替path。每次从描述符起点分块复制成私有稳定输入，使用pread，不关闭原描述符或改变其位置；生成SHA256。路径方式拒绝最终符号链接、非普通文件及URL。调用方负责当前群/工作区/源附件授权；输出尚未入数据库或继承持久ACL，不能直接暴露临时路径为下载API。

默认最大100MiB、600秒、单边4096像素且总像素不超过4096×2160、8条流；额度可通过显式对象降低，不能放大。先探测、拒绝超限，再解码。无视频流明确no_video；损坏文件/不支持容器/无法确定时长明确失败，不猜测处理成功。

初次最多60帧，默认至少10秒间隔；结合duration/max_frames扩大间隔，不静默只取开头60帧。选择实际解码帧后从showinfo取得PTS，附相对视频首帧起点的秒数；不是把请求seek时间冒充实际帧位置。JPEG缩放最长边768，保留比例。返回 `coverage:sparse_frames_only` 和 `sparse_frames_not_full_visual_coverage` 缺口，绝不报告完整看过每一帧。

存在音轨时仅选第一条并提取16kHz/mono/PCM16 WAV，验证格式、长度与实际字节；包含相对于视频流起点的audio start_offset及duration，状态extracted，缺口audio_not_transcribed。没有音轨时状态absent，仍提取画面，不伪造语音转写。没有ASR、图像理解、场景语义、摘要或Agent请求接线。

## 进程边界

固定本机可执行文件、无shell；file协议白名单和mov/matroska/webm/avi/mpegts/ogg/mpeg容器白名单，禁网络/HLS/concat等清单。MOV外部轨道引用与绝对别名关闭。ffprobe接受通用MOV选项，但ffmpeg只在实际MOV容器传这些私有选项，避免WebM报“Option enable_drefs not found”。

Python exec wrapper在启动原生解码器前设置2GiB地址空间、120CPU秒、24MiB单文件、禁core；每个应用进程最多同时2个上下文，满额busy。总墙钟默认90秒、最多120秒，覆盖复制/探测/抽帧/抽音轨；支持Event取消。私有目录每个子进程检查日志/JSON各256KiB、JPEG单帧1MiB、派生总量64MiB。仅传最小线程环境，不继承应用凭据/代理。错误不回显ffmpeg原始日志。

所有子进程独立进程组；成功、超时、取消和失败均先kill/reap，再清临时文件。调用方在context内抛异常同样清理。接口需在线程运行，不能直接阻塞ASGI event loop。资源限制和协议白名单不是操作系统文件系统安全沙箱；可信部署二进制和已授权来源仍是前提。

## 验证证据

真实FFmpeg lavfi生成160×96、2秒测试视频，分别包含静音画面、AAC正弦音轨；另真实转为WebM和仅音轨MP4。没有用视频文件名或stub冒充媒体处理。

RED：新增测试在实现前因缺少 `services.group_video_processing` 失败。首批7/7通过，1.629s。追加活动取消、WebM和并发后，10项中9项通过，WebM因MOV私有选项失败（6.133s）；诊断仅打印自己生成的测试媒体日志，定位到 `Option enable_drefs not found`，修正按容器设置选项。

定向修复验证：

```text
cd backend
/home/malizhi/ai/agentflow-data/venv/bin/python -m unittest tests.test_group_video_processing.VideoProcessingTests.test_real_webm_and_audio_only_container tests.test_group_video_processing.VideoProcessingTests.test_real_video_audio_is_bounded_pcm_and_caller_exception_cleans -v
Ran 2 tests in 1.913s
OK (exit 0)
```

10个专项均已有通过证据，来自上述分批执行，不声称一次命令10/10。未重复无关已通过检查。最终目标py_compile、git diff --check exit0。

覆盖实际JPEG及PTS（0.0/0.7/1.4秒）、无声状态、WAV采样率/声道/位深、context正常与异常清理、FD位置保留、大小/时长/分辨率拒绝、损坏/URL/HLS/本地concat拒绝、符号链接、上限不能放大、超时、预取消与执行中取消/回收、缺二进制、并发限额与恢复、WebM、纯音轨无视频拒绝。

## 后续接线

附件当前授权及删除复核、派生文件持久化与清理账本、视觉模型、音轨分片ASR、来源时间引用进入Agent上下文、群结果回传与UI仍待后续。音轨最长600秒，而当前语音ASR适配每片60秒，需分片和偏移合并；不能直接将整轨提交。必须用真实有声/无声视频及对应模型验证理解后，才能认定AC14视频理解完成。

接口依据：[ffprobe官方说明](https://ffmpeg.org/ffprobe.html)、[FFmpeg容器选项](https://ffmpeg.org/ffmpeg-formats.html)。本机选项通过 `ffprobe -h full` 核对，以上真实文件验证不代替最终模型资格。
