# T11-2 音频规范化与分片首片

2026-11-30。仅新增 `backend/services/group_audio_processing.py`、`backend/tests/test_group_audio_processing.py` 和本总结。未改群API、ASR、数据库、配置或既有共享源码；没有生产迁移/重启。

## 复用与合同

复用 `group_video_processing` 的普通文件/FD分块复制与SHA256、受限ffprobe/ffmpeg进程、总deadline检查和回收。无需新依赖；实用本机ffmpeg4.4.2。音频容器白名单独立限定为mov/matroska/webm/ogg/mp3/wav/flac，file协议，MOV外部引用关闭；不接受URL/HLS/concat。

```python
with normalize_group_audio(path_or_none, fd=authorized_fd_or_none,
        limits=AudioLimits(), timeout=90, cancel=event) as result:
    segments = result['segments']
```

path与fd二选一，来源须由调用方先鉴权；fd使用pread保留原位置与生命周期。依据ffprobe实际容器/流检测，不信文件扩展名；支持WebM/OGG/M4A/MP3/WAV/FLAC。只处理单条音轨，多个音轨明确multiple_audio_tracks；实际视频返回video_requires_preprocessing，不能悄悄丢掉画面。MP3封面类attached picture不当视频执行。

默认100MiB/120秒、最多8声道、8–192kHz源采样率。先检查容器及流时长，再完整解码成16kHz、mono、PCM16 WAV。解码使用xerror/err_detect explode，输出上限比可接受时长多一秒，再按真实PCM样本数判定；可检测元数据低报时长，不能把长音轨静默截成120秒后当完整。

分片默认60秒，可显式降低至1–60整数秒；每片为独立可读的完整WAV。返回start_sample/end_sample与除以16000得到的精确start_seconds/end_seconds，最后不足整片的尾部仍保留。分片不做重叠/VAD/丢静音；原始流起点另外保留source_start_seconds。整轨和分片均仅存在于context内。

结果含源内容类型、SHA256、规范化采样信息、总样本数、整轨路径和segments；`coverage:complete_normalized_audio`只表示单条音轨已完整转码，始终 `transcribed:false`。没有调用Whisper、Agent或模型，也没有消息/转写写库。

## 资源与清理

同步接口需线程调用。每应用进程最多2个音频上下文；墙钟默认90秒、最高120秒。复用工作进程2GiB地址空间、120CPU秒、24MiB单文件、禁core；最小环境，不继承应用密钥/代理。日志与probe JSON各256KiB、派生总量64MiB；实际120秒规范化PCM约3.84MiB，复制成分片仍有界，单次分片读写最多1.92MiB。

超时、执行中取消、子进程错误、调用方在context内抛异常均回收进程组和临时文件。稳定AudioError.code不泄露原日志或路径。资源限制不是操作系统沙箱；源授权和可信部署二进制仍是前提。

## 证据

真实ffmpeg生成48kHz立体声2.3秒正弦WAV，再实际编码WebM/Opus、OGG/Opus、M4A/AAC、MP3、FLAC；另生成60.25秒及121秒PCM边界文件、真实带画面视频。测试没有模拟成功媒体解码。

RED：服务实现前新增测试因缺少group_audio_processing而失败。

```text
cd backend
/home/malizhi/ai/agentflow-data/venv/bin/python -m unittest tests.test_group_audio_processing -v
Ran 7 tests in 11.269s
OK (exit 0)
```

覆盖六格式真实内容检测/规范化、样本级连续片段、拼接与整轨PCM逐字节相等、60秒边界及0.25秒尾段、伪扩展名、FD位置、格式/大小/时长拒绝、视频拒绝、超时/执行中取消/回收和context异常清理。

补充边界：

```text
/home/malizhi/ai/agentflow-data/venv/bin/python -m unittest tests.test_group_audio_processing.AudioProcessingTests.test_understated_probe_duration_cannot_silently_clip_long_audio tests.test_group_audio_processing.AudioProcessingTests.test_symlink_missing_binary_and_concurrency_limit -v
Ran 2 tests in 2.529s
OK (exit 0)
```

使用真实121秒文件，第一次按真实元数据拒绝；第二次仅把probe响应中的时长改为1秒，保留真实ffmpeg解码，仍按真实输出样本数拒绝，证明没有静默截断。另验证symlink拒绝、缺二进制明确不可用、并发busy。累计9个专项分批通过；最终py_compile/diff-check exit0。未跑无关全量或MySQL测试。

## 后续

将已授权群附件接入规范化、逐片ASR与时间偏移合并、转写修订与最终轮次幂等、撤权/删除复核、用户确认和消息派发仍待T11/T12后续。此片解决前端120秒录音与ASR单次60秒输入上限的材料边界，不代表语音识别质量达标，也不代表群语音或持续对话整体验收完成。
