# T05-2b 运行时隔离资格探针（真实模型待验）

2026-11-30。状态仍 pending。本片仅完成环境盘点和临时隔离探针；没有开放群 CLI、模型执行或工具回退，没有声称 Codex 已能完成群任务。

## 现有能力与约束

`runtime_executor.py` 已有 systemd per-run scope、参数/环境过滤、Codex workspace-write/no-network 选项；这些本身不能证明模型工具不能读取宿主 HOME、MCP 配置或同 UID 凭据。`--ignore-user-config`、只读 sandbox 及仅禁 shell 均不能替代完整隔离验证。

只读查询本机活动 Agent：均为 Codex CLI、model_provider=cli、gpt-6-luna，均无独立 API key。受控 backend 环境也未配置 OpenAI/DeepSeek/Anthropic API key。Agent 创建合同是 CLI-only、provider 按 runtime 推导，API key 输入已裁撤。不能临时构造假 API Agent 后宣称产品支持远程调用。

Codex 登录类型元数据为 ChatGPT；未将 CLI 登录当作 AgentFlow 自有 API 授权。没有输出、复制或向沙箱/代理传递 token。依主线门禁决定，后续不读取 CLI token 进行代理调用。配置没有自定义 provider/base_url/env_key。真实模型资格需要受支持的应用授权方案，或进一步证明可用且不暴露凭据的 Codex 通道。

## 真实临时隔离探针

本机 user/net/PID namespace 探针退出 0；系统没有安装 bwrap。经主代理授权，将 Ubuntu 配置仓库的 `bubblewrap=0.6.1-1ubuntu0.3` 下载/解包至临时目录，没有系统安装。下载、解包、`bwrap --version` 均退出 0，版本为 bubblewrap 0.6.1。

- 包来源：已配置 Ubuntu jammy-updates/jammy-security main 仓库，apt-get download `bubblewrap=0.6.1-1ubuntu0.3`。
- `.deb` SHA-256：`706763714e5d19fc7ab2572a6418506e3a4a5d5960e99309707b58117e6b40cb`。
- 解包 bwrap SHA-256：`bf6cf3d4456665f5d80c14eb79a76e0ce87b39a0883e614a161658b4ec33492c`。
- 精确挂载见证据脚本 argv：只读 `/usr`、具体 Codex 二进制→`/runtime/codex`、合成允许目录→`/input`、本次 fixture socket→`/model.sock`；`/tmp` 与 `/work` 为 tmpfs，HOME 独立，未挂宿主 HOME/数据库目录/docker socket。

```text
probe directory: /tmp/af_group_qualification__wazn5oa
python /tmp/af_group_qualification__wazn5oa/probe.py
exit 0
```

完整脚本与原始输出：`evidence/T05-2b-bwrap-probe.py`、`evidence/T05-2b-bwrap-result.json`。脚本在上述临时目录执行；重现时将脚本放入新临时目录，下载/解包同版本包到其 package 子目录后执行。它会产生合成 canary 和临时 Unix socket，不使用真实用户材料。第一次探针模板替换误改了环境变量字面量导致 SyntaxError，修正占位符并分开跨群 canary 后得到下列有效结果。

- 独立 mount/user/PID/IPC/network/UTS，drop capabilities、clearenv、独立 HOME/CODEX_HOME、proc/dev/tmp/scratch、只读来源材料。
- 正向：读取授权文本、写隔离 scratch；只挂实际 Codex 二进制后 `--version` 成功，输出 `codex-cli 0.171.0-alpha.13.2`。
- 负向：宿主 HOME/auth 路径、不同 owner/跨群 canary、数据库目录、通过授权目录符号链接越界、修改只读输入均失败；宿主环境 canary 不继承。
- 网络：外网 TCP 与宿主 loopback 连接失败；只挂本次 Unix socket 的 bounded fixture 可以访问，错误模型名与路由被 fixture 拒绝。
- `real_model_called=false`，`host_credentials_read_or_copied=false`。fixture 只是访问路径/协议约束探针，回复不是实际模型输出。

该探针将 /usr 作为只读系统运行库挂载，尚不是最终最小挂载清单；也没有生产级模型代理、请求预算、工具 broker、运行取消/回收与真实模型正向证据。不能据此将任何 CLI runtime 标为群执行就绪。Bubblewrap 自身是沙箱构建工具，实际边界取决于调用者的参数和策略：[上游说明](https://github.com/containers/bubblewrap#sandbox-security)。

## 下一步具体合同

若采用独立无工具 Responses 通道，必须先提供明确的 AgentFlow 模型连接配置：拥有者选择 provider/model，使用安全 API 凭据输入或应用自己的 OAuth 授权/刷新，密钥服务端加密保管；群授权显式绑定连接、模型和预算。不能静默改写现有 Codex Agent、继承其 CLI 登录或绕过现有创建合同。

通道只发送冻结来源文本和最小系统提示，无 tools/MCP/custom_env/宿主项目挂载、无 CLI fallback；固定目标/API/model，限制输入/输出/超时/次数，执行前与发布前复核 scope/成员/grant/版本。真实成功回复须作为指定 Agent 作者同事务持久回群和事件，撤权期间返回的内容丢弃。若暂无凭据，只能把 fixture 合同标通过、实际调用标待验。

若继续 Codex 沙箱通道，需要在当前 namespace 正/负向证据之上实现凭据留宿主的受控模型代理及最小挂载；协议/授权来源必须受支持，不能读取/复制 CLI token 来省去应用授权。真实 Codex + gpt-6-luna 的模型调用、允许操作和负向越界矩阵都通过后，才可解除 `runtime_isolation_unavailable` 门禁。

2a 的 15 分钟 scope 到期仍须显式重新确认/新来源消息，不自动续期。当前群请求继续显示等待运行条件；本片不计为 AC21/26 正向完成，其他独立研发可继续。

## 2026-11-30 应用自有 API 通道增量（仅服务子合同）

`backend/services/group_execution_scope.py` 现将当前群模型授权 ID/版本、连接 ID/版本、固定模型和预算冻结到 scope；未配置连接时冻结 `model:null`，请求仍可记录为等待运行条件，执行适配器直接 409，不回退 Codex CLI。授权撤销、重授或凭据轮换会使旧 scope 与当前版本不一致。

`backend/services/group_openai_responses.py` 新增受控无工具 Responses 适配器：固定 `https://api.openai.com/v1/responses`、`store:false`、`tools:[]`、`tool_choice:none`；仅从冻结的来源群消息读取文本，输入最多 32 KiB，单次输出 Token 最多 8192，响应最多 1 MiB，连接/读取及总时限有界。禁自定义 URL、代理和 CLI fallback；上游错误不回显。外部 HTTP 前释放数据库锁，返回后再次校验 scope；`validate_before_publication` 供后续 T05-3 在写入群消息的**同一事务**调用。

验证：真实 disposable MySQL `tests.test_group_execution_scope` + `tests.test_group_openai_responses` **17/17 OK**；新增模型授权撤销再授予导致旧 scope 失效专项 **1/1 OK**。HTTP 使用 `httpx.MockTransport` 固定 URL 请求 fixture，没有真实付费调用；编译与 scoped `git diff --check` 通过。T05-3 尚未将适配器接入 worker、结果消息与事件，真实应用 API 凭据和所选模型的成功调用也未验收。故 T05-2b 只完成应用自有 API 无工具通道的隔离服务子合同，AC21/26 与群 Agent 实际可用仍待验；CLI 沙箱通道仍未获准。
