# T11-1 本地语音服务：有界适配子合同

2026-11-30。本批只实现 `backend/services/speech_service.py` 和 `backend/tests/test_speech_service.py`；未改 config/main/requirements/API/migrations。没有生产安装、迁移或重启。依赖与模型由主代理在独立 speech-venv 准备，真实中文质量、模型加载与延迟资格由其另行验收。

## 复用与接口

检索 `rg --files backend | rg '(speech|audio|voice)'` 未发现可复用语音服务；参考现有 `document_ingestion` 的独立 Python worker、最小环境、超时与资源限制模式，未修改该模块。采用标准库 subprocess/wave/tempfile，应用环境不导入语音原生依赖。

`SpeechConfig(python=None, asr_model=None, tts_model=None)` 只接受部署者显式注入的绝对路径，不硬编码本机目录、自动下载模型或回退云端。Piper `.onnx.json` 与 `.onnx` 同名旁置；ASR 目录要求 model.bin/config.json/tokenizer.json。`LocalSpeechService(config)` 提供：

- `health()`：分别检查本地文件和隔离 Python 的依赖导入/版本。成功仅 `dependencies_ready`，仍 `model_loaded:false`、总 `qualified:false`，不能当真实中文资格。
- `transcribe(audio_bytes, timeout=90, cancel=None)`：接受 PCM16、mono、16 kHz WAV，最多60秒；返回 `complete/no_speech`、中文文本、分段起止秒与原音频时长。拒绝损坏、截断、过长和格式不符音频，检查返回时间戳/文本一致性。
- `synthesize(text, timeout=90, cancel=None)`：固定配置音色，最多2000字符/8000 UTF-8字节；返回 `audio` WAV字节、采样率/时长及content_type。拒绝空文本、NUL和非法Unicode。输出须PCM16 mono，8–48 kHz、最多120秒、12MiB。

接口同步且面向有限音频片段，调用方须 offload 至线程，不能在 ASGI event loop 直接等待。取消参数为线程Event兼容对象；不是WebSocket/实时音频协议，也没有临时字幕提交/response_epoch/回声打断实现。

## 资源与错误

每个应用进程同时最多2个worker，满额立即 `busy`。独立子进程会话，未继承应用凭据、代理和自定义环境；HOME/TMPDIR只指向自动清理的0700临时目录。请求文本放临时JSON，不放命令参数。stdin/stdout/stderr均不输出原生依赖错误。模型读取来自可信部署配置；这不是文件系统或网络安全沙箱。

worker应用：4GiB虚拟内存、120 CPU秒、12MiB单文件、禁core；墙钟上限120秒（health15秒），25ms轮询取消与输出尺寸。结果JSON最大256KiB、ASR最多256段/16000字符。超时/取消/输出超限先终止并回收进程组，再删除输入/输出临时文件并释放并发名额。faster-whisper指定本地模型、local_files_only、CPU/int8/2线程、beam1、中文、VAD；Piper指定本地音色和CPU。环境同时设置HF离线标志，不主动下载。

`SpeechError.code` 为稳定安全错误：not_configured、runtime_unavailable、model_unavailable、dependency_unavailable、invalid_input/input_limit、invalid_timeout、timeout、cancelled、busy、output_limit、invalid_output、worker_failed。上游原异常、路径、文本和凭据不进入对外错误。

## 测试证据

RED：`tests.test_speech_service` 在服务实现前因缺少 `services.speech_service` 失败。首批8项边界测试通过/3.046s；随后补取消清理、输出与模型缺失测试并修正清理顺序及Unicode输入处理。

最终定向命令（无数据库逻辑，不建立无意义MySQL schema）：

```text
cd backend
/home/malizhi/ai/agentflow-data/venv/bin/python -m unittest tests.test_speech_service -v
Ran 11 tests in 1.110s
OK (exit 0)
```

测试运行真实短生命周期Python子进程，通过明确fixture返回文本/WAV，覆盖未配置、输入限额、格式、ASR时间段和静音、TTS WAV、最小环境、超时、取消/回收/临时文件删除、并发满额/恢复、损坏和超大输出、错误脱敏、依赖健康语义；不是实际模型推断。目标py_compile与diff-check另行完成。

## 后续资格与接线

实际模型加载/中文准确率/首音延迟/内存由主代理实测后追加证据。本批不证明持续语音、真实中文可用、群录音发送或Agent已理解附件。浏览器webm/mp3及Piper非16k输出需后续媒体规范化；鉴权、成员撤权、原声存储、转写修订、轮次幂等、输出流与打断仍由T09/T11-2/T12接线。每次调用冷启动模型的延迟是明确待测项，不能提前宣称满足连续对话门槛。

API依据：[Piper官方Python接口](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md)、[faster-whisper官方说明](https://github.com/SYSTRAN/faster-whisper/blob/master/README.md)。文档支持本地模型和Python调用方式，不代替本机资格证据。

## 主代理真实本地探针（2026-11-30）

以下为主代理提供的独立实测结果，本代理未重复运行：隔离 speech-venv 的 faster-whisper **1.2.1** 与 Piper **1.4.1** 均返回 `dependencies_ready`。

- 官方 `zh_CN-huayan-x_low` Piper 模型合成“你好，这是群聊语音功能的测试。”成功；输出 **2.688 秒、16 kHz WAV、86060 字节**。这证明本机真实合成路径可调用，不代表首音延迟、自然度及连续语音体验已验收。
- faster-whisper **tiny** 对该音频的原始识别结果为：“你好者是群了與英功能的測試”。相较测试句存在多处替换/漏字，**中文质量尚未达到资格要求，qualified=false**。
- 后续主代理以相同 **base** 模型对同一 2.688 秒 Piper 合成音频识别，原始结果为：“你好者是群聊與英功能的測試”，墙钟 **3.18 秒**。比 tiny 改善“群聊”两字，但仍错认“这是”“语音”，且简繁混用。该单样本不构成中文准确率资格，服务健康标志保持 `qualified:false`；真实人声及首音延迟仍待验。
- 另取官方 `zh_CN-huayan-medium` 模型，同一句合成耗时约 **2.01 秒**、输出 22.05 kHz/2.694 秒/118828 字节 WAV；FFmpeg 转成完整头部 16 kHz WAV 后，以 base ASR 识别为“你好這是群療與應功能的測試”，耗时约 **2.26 秒**。仍有明显错字。首次用 FFmpeg 管道输出的流式 WAV 头部没有最终帧数，适配器按格式限制正确拒绝；改用完整文件后识别成功。这里的自合成音频不足以评定真实人声准确率，`qualified:false` 不变。
