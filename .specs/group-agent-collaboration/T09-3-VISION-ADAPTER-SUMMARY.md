# T09-3 独立受控视觉模型适配

2026-11-30。新增 `backend/services/group_vision_inference.py`、`backend/tests/test_group_vision_inference.py` 和本总结；未改 group_openai_responses/group_requests/group_run_worker/group_chat_api/migrations。只使用隔离MySQL与假HTTP，不调用付费API、不读取CLI凭据。

## 官方协议与输入合同

官方Responses支持 `input_image`，其中image_url可以是base64 data URL；多图通过content数组输入。依据：[OpenAI图像输入说明](https://developers.openai.com/api/docs/guides/images-vision)、[Responses创建接口](https://developers.openai.com/api/reference/resources/responses/methods/create)。本片只使用官方支持形式中的内嵌JPEG，拒绝远程URL、file_id和任意文件路径；本地限额比供应商通用上限更低。

```python
connection = GroupVisionConnection(SessionFactory, user_id, workspace_id, conversation_id, agent_id)
result = infer_group_images(connection, prompt, [VisionImage(jpeg_bytes, attachment_uuid, page_number)])
```

输入必须来自上游已鉴权的预处理JPEG；照片page为None，PDF页码为1–200，来源为规范UUID，同来源同页不得重复。适配器不接受raw API key，也不根据Agent CLI配置猜测凭据。它只检查JPEG魔数/SOF/EOI和已限制尺寸，完整解码仍由隔离视觉预处理器负责；这不是用请求头代替真正图片验证。

每次1–8张，单图2MiB、合计8MiB；单边1536、合计12MP；提示32KiB。发送源ID/页码标签与 `data:image/jpeg;base64,...`、detail=high，返回材料manifest包含源ID/页码/尺寸/SHA256。不会发送Agent名称、系统提示、custom_env或CLI内容。分批PDF的遗漏页和来源权限仍由上游保留，适配器只列本次实际发送的材料，不宣称看过其他页。

## 授权与传输

注入对象只有数据库factory及用户/工作区/群/Agent标识。函数当前读并锁定：群与工作区成员、Agent群成员、chat grant、model grant、应用连接；连接必须同workspace且owner等于Agent owner，授予者也须Agent owner，provider=openai/auth_kind=api_key，未撤销且catalog_verified，双方版本一致。之后才解密应用连接凭据，没有读取或复制CLI auth文件的代码路径。

外部HTTP前释放DB锁，调用后重新比较成员代次、Agent身份、chat/model/connection版本及模型/预算指纹；撤权、退出重加、连接轮换或授权变化后拒绝旧结果。`revalidate_vision_authorization(db, connection, fingerprint)` 可供后续发布事务复核；调用方仍必须在同一事务复核源附件可见性、删除/版本及请求scope。这一辅助函数不等价于完整GroupRequest执行授权。

端点固定 `https://api.openai.com/v1/responses`，禁重定向/环境代理，tools=[]、tool_choice=none、store=false。固定使用当前群授权model_slug；输出最多2048 tokens且不超过owner授予预算。该限制是输出预算，不声称覆盖T06的输入计费、整链成本或并发预算。

HTTP各I/O阶段至多5秒，传输总截止默认30秒、可降低；逐收到的数据块检查截止，最坏停止时间还包含一次至多5秒的阻塞读。请求Accept-Encoding=identity，其他响应压缩编码拒绝，响应最多1MiB。复用现有受控文本响应解析，最多48KiB答复；只接受assistant文字，reasoning不返回，tool/function输出拒绝；上游异常不回显密钥、响应正文或原始错误。

结果 `capability_qualified:false`。catalog可用不代表该模型确有视觉能力；不支持图像时明确失败，不回退CLI或纯文本路径。

## 测试证据

真实随机 `af_test_*` MySQL，应用连接使用明确测试密钥，HTTP通过httpx.MockTransport且仍走真实请求构造/解析。2×2红色JPEG由真实Pillow预处理生成，嵌入测试为固定字节；HTTP返回“红色方块”只是明确fixture，不能作为真实模型理解证据。

首次直接unittest命令因未配置MySQL环境失败，这是测试启动配置问题，不记作产品RED；改用授权隔离runner后，初6项：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_vision_inference -v
Ran 6 tests in 95.382s
OK (exit 0)
```

覆盖应用owner连接与冻结模型预算、来源页码/data URL、无工具/无store/无私有配置、无grant/无成员时零HTTP、连接轮换拒绝、URL/坏JPEG/页数/像素/字节/提示上限、重定向/401/工具输出/大响应拒绝、reasoning隐藏及发布前撤权复核。

追加慢速小HTTP块时获得确定RED：固定65536字节缓冲迭代先消费10个块，超过3秒deadline才返回；断言 `10 not less than or equal to 2`，1项/38.172s。改为逐transport chunk检查后，定向验证：

```text
python scripts/run_backend_mysql_tests.py -m unittest tests.test_group_vision_inference.VisionInferenceTests.test_slow_small_http_chunks_do_not_bypass_total_deadline tests.test_group_vision_inference.VisionInferenceTests.test_member_rejoin_during_http_cannot_revive_old_result tests.test_group_vision_inference.VisionInferenceTests.test_other_owner_connection_is_rejected_even_if_grant_points_to_it tests.test_group_vision_inference.VisionInferenceTests.test_real_application_grant_builds_bounded_data_images_and_page_labels tests.test_group_vision_inference.VisionInputBoundaryTests -v
Ran 5 tests in 30.029s
OK (exit 0)
```

补充成员退出重加、数据库grant误指向其他owner连接也拒绝、聚合字节/像素上限在DB/HTTP之前拒绝。累计10个专项分批通过，不声称一次命令10/10；最终目标py_compile/diffcheck exit0。

## 尚未接通与资格

没有真实应用API key授权，未调用实际视觉模型；图片、扫描PDF、视频帧的真实正向理解均待验。源附件授权/删除代次接线、视觉材料冻结进请求scope、T06预算、持续任务发布与群UI还未接此适配器；原群worker维持已有纯文本和附件等待合同。本片只能作为独立可测试传输组件，不可标记图片/PDF/视频理解端到端完成。
