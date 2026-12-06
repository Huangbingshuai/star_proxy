# 渠道能力调研

官方资料核对日期：2026-12-03。此矩阵覆盖当前模型目录中允许跨供应商配置的模型，以及 Vega 凭证区分的 TokenHub/VOD 两种传输。它区分供应商文档、项目适配器实现和账号级未知信息；文档记载不代表项目账号已开通，也不等于端到端验证。没有进行真实供应商调用或付费测试。

## 判定规则

- **支持**：供应商文档说明该操作或字段可用，且本项目适配器实现了对应契约。
- **不支持**：供应商文档或本项目适配器明确拒绝。该渠道不进入本次请求的候选集。
- **未知**：静态请求内容无法确认的账号权限、远程 URL 素材大小、供应商瞬时可用性或文档没有说明的限制。未知能力不作为正向能力承诺；所有操作请求体都有项目级字段白名单，视频适配器会在选路前校验已知参数。

文本模型使用项目公开的 Chat/Responses 字段白名单；未知字段返回 422。已知的供应商差异在选路前筛选，选中后的上游拒绝不会跨渠道重试。图片、视频、音频和向量接口也有各自字段白名单及适配校验。

## 多供应商模型及可判断差异

| 模型与渠道 | 支持 | 不支持或有差异 | 当前筛选/无法静态判断 |
|---|---|---|---|
| `deepseek-v4.1-flash`：火山方舟、DeepSeek 官方 | 两侧均开放 Chat、Responses、流式和图片输入。DeepSeek Flash 的官方 Vision/Responses 文档说明支持 HTTP(S)、Base64 和 Files API 图片输入。DeepSeek 专属 `deepseek_web_search` / `deepseek_read_url` 仅用于 Flash；`tool_search` 仅允许客户端执行。 | DeepSeek inline 图片单图上限 32 MiB、最多 600 张；方舟该模型文档说明单图上限 50 MB、最多 3600 张。DeepSeek Files API 的 `file_id` 只由 DeepSeek 官方渠道支持。DeepSeek Chat 的 `frequency_penalty` / `presence_penalty` 不再生效，本项目明确拒绝；DeepSeek 专属搜索工具不能与普通工具混用或通过 `tool_choice` 强制调用。 | 本项目按可解码 Data URL 大小及图片数量排除超限渠道；远程 URL 的真实大小不可预知。`file_id` 无法由本项目获知文件大小，仍可能被 DeepSeek 上游拒绝。未知工具类型不进入候选。 |
| `deepseek-v4-pro`：火山方舟、DeepSeek 官方 | 两侧均开放 Chat、Responses 和流式；两侧都不声明图片输入。DeepSeek 官方 Responses 的 `web_search` 工具属于 V4 Pro。 | `deepseek_web_search` / `deepseek_read_url` 与 `tool_search` 属于 Flash 能力，不转发到 V4 Pro。DeepSeek 的 `safety_check`、`title` 扩展不在本站公开 Responses 字段白名单内。 | 本项目按模型与工具类型筛选渠道；未能从请求和官方文档确认的工具能力不推断支持。账号级工具权限未知。 |
| `dreamina-seedance-2.5`：BytePlus、ModelTop | 两侧均支持异步视频任务；4–30 秒（含智能时长）、图片/视频/音频参考及返回末帧。 | BytePlus 基础版支持 480p/720p/1080p/4K、最多 30 图/10 视频/10 音频、mp4/mov，并支持仅音频参考。ModelTop 当前映射为 480p/720p/1080p；其本项目适配器不接受 `output_format`。`seed` 仅允许 ModelTop。 | `camera_fixed`、`frames`、`draft` 和 `service_tier=flex` 均不进入此型号候选。通过完整视频适配器预构造请求筛选分辨率、素材种类/数量和字段。供应商账号权限及远端素材访问仍未知。 |
| `dreamina-seedance-2.0`：BytePlus、ModelTop | 两侧均支持 4–15 秒或智能时长、480p/720p/1080p/4K、最多 9 图/3 视频/3 音频参考、返回末帧；音频参考须搭配图片或视频。BytePlus 输出 mp4。 | `seed` 仅允许 ModelTop；ModelTop 适配器不接受 `output_format`。2.0 系列不支持仅音频参考、`camera_fixed`、`frames`、`draft` 或 `service_tier=flex`。 | 4K 是 2.0 基础版能力，不应套用到 Fast/Mini。通过适配器预构造请求筛选；资源所属的供应商账号不能从普通 HTTP(S) URL 判断。 |
| `dreamina-seedance-2.0-fast`、`dreamina-seedance-2.0-mini`：BytePlus、ModelTop | 两侧均支持 4–15 秒或智能时长、480p/720p、最多 9 图/3 视频/3 音频参考及返回末帧；BytePlus 输出 mp4。 | 4K、仅音频参考、`camera_fixed`、`frames`、`draft`、`service_tier=flex` 不支持；`seed` 仅允许 ModelTop。ModelTop 适配器不接受 `output_format`。 | 按型号分辨率、请求字段和参考素材预构造请求筛选；账号权限及远端素材访问未知。 |
| `vega-1.0-lite`：腾讯 TokenHub；旧任务为腾讯云点播 VOD | 新任务用 Bearer TokenHub API Key，固定调用 `POST /v1/wand/vega-videos/tasks`；支持 4–15 秒、768P/1080P/2K/4K、指定画幅、HTTP(S) 图片/视频/音频引用以及 `options.return_last_frame`。查询使用 TokenHub 任务接口，结果 URL 有效期 12 小时。 | VOD SecretId/SecretKey、SubAppId、TC3 签名和 `asset://` 不是 TokenHub 请求凭证/输入；不把 VOD 资源接口当作 TokenHub 能力。 | 本项目只把包含单独 `apiKey` 的活动凭证加入新请求候选；多渠道组中的 `asset://` 返回明确错误并要求 HTTP(S)，避免随机选到不拥有素材的渠道。TokenHub 查询响应没有可计费视频秒数，实际秒数与供应商成本仍记为未知；不按请求时长估算，保留已配置客户销售价。 |
| `vega-image-1.0-lite`、`flash`、`pro`：腾讯 TokenHub | 新任务使用 TokenHub WAND 图片生成及查询接口；按供应商实际返回的 `usage.total_tokens` 记录真实 Token，用 HTTP(S) 素材 URL；结果 URL 有效期 12 小时。 | VOD SecretId/SecretKey、SubAppId、TC3 签名、Data URL 及 VOD 素材/活体写操作不属于当前 TokenHub 契约。 | 参考图片大小和账号访问权限由 TokenHub 检查；没有真实供应商调用验证。销售价保留，TokenHub 成本不沿用旧 VOD 价格。 |
| `gpt-image-2`：ModelTop | 当前模型目录仅保留 ModelTop 映射；最大 `n`、尺寸和输出能力按 ModelTop 适配器契约筛选。 | MaxModel 已退役，不再是候选或可新建渠道。 | 不存在跨供应商候选；历史 MaxModel 任务、用量和账单保持原归属。 |

## 单渠道模型目录及字段边界

下表中的别名和操作来自当前 `BUILTIN_MODEL_CATALOG`、项目公开模型参考与相应适配器；供应商来源只确认文档中明确的操作与模型族。某字段未在适配器白名单中，即为项目“不支持”；项目适配器未声明而官方文档也未说明时记为“未知”，不参与未来新增渠道的兼容推断。下表与前面的跨渠道差异表合起来覆盖目录内全部别名。

| 当前别名（完整列举） | 渠道 / 操作 | 已确认的请求字段与值边界 | 不支持 / 未知 | 官方资料与项目依据 |
|---|---|---|---|---|
| `glm-5.2`、`doubao-seed-2.1-pro`、`doubao-seed-2.1-turbo`、`doubao-seed-2.0-pro`、`doubao-seed-2.0-lite`、`doubao-seed-2.0-mini`、`doubao-seed-evolving`、`doubao-seed-character`、`doubao-seed-2.0-code` | 火山方舟；Chat、Responses、流式；仅目录标记视觉输入的型号支持图片 | 项目 OpenAI 兼容 Chat/Responses 公共字段白名单、消息与工具结构、图片 URL/Data URL 格式；固定上游模型 ID | 模型专属 token 上限、工具清单、视觉图片远端大小与账号开通状态如未写入模型能力/适配器即未知。目录未声明的参数拒绝 | [方舟模型目录](https://docs.volcengine.com/docs/ark/model-list?lang=en)、[图片理解](https://docs.volcengine.com/docs/ark/image-understanding?lang=zh)、[Responses API](https://docs.volcengine.com/docs/ark/create-model-responses-api?lang=en)；`provider_relay.py`、`openai_compat.py` |
| `doubao-seed-translation` | 火山方舟；仅 Responses，翻译能力 | 项目允许的 Responses 输入字段；模型别名固定映射至 `doubao-seed-translation-250915` | Chat、流式及视觉输入不支持；专业翻译词表、语种限制和账号开通状态未由本站静态确认 | [方舟模型目录](https://docs.volcengine.com/docs/ark/model-list?lang=en)；模型目录 capabilities 与文本操作筛选 |
| `doubao-seedream-5.0-pro`、`doubao-seedream-5.0-lite`、`doubao-seedream-5.0`、`doubao-seedream-4.5`、`doubao-seedream-4.0` | 火山方舟；图片生成，可按型号支持参考图、连续组图、输出格式或联网搜索 | 请求字段经图片适配器白名单和型号 capability 筛选；提示词、参考图、张数、尺寸/比例和响应类型按公开目录逐项验证 | 非目录允许字段拒绝。远程图片读取权、实际字节大小、账号是否开通可从请求体未知 | [方舟图片生成 API](https://docs.volcengine.com/docs/ark/image-generation-api?lang=zh)；`_volcengine_image` 与模型目录 |
| `dola-seedream-5.0-pro`、`dola-seedream-5.0-flash`、`dola-seedream-5.0-lite` | BytePlus ModelArk；图片生成和参考图 | 模型目录固定上游 ID；图片生成参数按适配器白名单筛选；Lite 另有项目显式建模的 sequential images 能力 | 账号可用区、输入图可访问性及文档未列明的每个型号限制未知；不透传未知字段 | [BytePlus 图片生成 API](https://docs.byteplus.com/en/docs/modelark/image-generation-api)；`provider_relay.py`、模型目录 |
| `doubao-seedance-2.5`、`doubao-seedance-2.0`、`doubao-seedance-2.0-fast`、`doubao-seedance-2.0-mini`、`doubao-seedance-1.0-pro`、`doubao-seedance-1.0-pro-fast` | 火山方舟；异步视频 | 各别名按 `capabilities_json` 中的时长、分辨率、输入模态、参考数量、音频生成、末帧和草稿能力筛选；字段由视频适配器转换到固定模型 ID | 不同版本能力不得互相推断；目录未声明的 `seed`、`draft`、`camera_fixed`、`frames` 等明确拒绝或按型号限定。供应商账号权限与远端素材状态未知 | [方舟模型目录](https://docs.volcengine.com/docs/ark/model-list?lang=en)；`_volcengine_video_submit_payload`、`model_catalog` |
| `dreamina-seedance-2.5`、`dreamina-seedance-2.0`、`dreamina-seedance-2.0-fast`、`dreamina-seedance-2.0-mini` | BytePlus ModelArk；异步视频 | 先前跨渠道表列出每个型号的已确认输入模态、时长、清晰度、素材数、音频和末帧差异；固定 `/api/v3` 创建/查询契约 | 不能根据 BytePlus 文档推断 ModelTop 的支持值；模型特有字段不进白名单即拒绝。账号/远端 URL 可用性未知 | [BytePlus 视频任务 API](https://docs.byteplus.com/en/docs/modelark/create-video-generation-task-api)、[Seedance 2.0](https://docs.byteplus.com/en/docs/ModelArk/seedance-2-0)、[Seedance 2.5](https://docs.byteplus.com/en/docs/modelark/seedance-2-5?redirect=1) |
| `wan3.0-video` | 阿里云百炼；异步视频 | 项目适配器映射 prompt、图片输入、参数和异步任务 ID/状态；只开放适配器允许字段 | 参考视频、音频、文件、网页搜索等上游文章列举能力不是本站已确认能力，不纳入请求；账号权限与素材读取状态未知 | [万相 3.0 视频 API](https://help.aliyun.com/zh/model-studio/wan3-video-generation-api-reference)；`_aliyun_video_submit_payload` |
| `minimax-h3` | MiniMax；异步视频 | 固定 H3 上游模型及项目视频请求字段白名单；使用 MiniMax 异步任务创建/查询映射 | 未列出的模型参数拒绝；账号权限、实际任务时长和未由响应返回的计量值未知 | [MiniMax H3 视频 API](https://platform.minimax.cn/docs/api-reference/video-generation-v2-create)；`_minimax_video_submit_payload` |
| `doubao-embedding-vision` | 火山方舟；多模态 Embeddings | 项目适配器定义文本和支持的图像/视频输入形状、固定向量接口和返回 embedding 用量 | 未经适配器建模的媒体形态与扩展参数拒绝；维度/用量字段若上游未返回则不推测 | [方舟多模态向量 API](https://docs.volcengine.com/docs/ark/multimodal-vectorization-api?lang=zh)；`embeddings` 适配器 |
| `doubao-seed-tts-2.0`、`doubao-seedasr-2.0`、`doubao-seed-audio-1.0` | 火山语音；分别为 TTS、ASR、音频生成 | 三个不同操作使用独立适配器、key 与字段白名单；TTS 文本/说话人/音频格式，ASR 文件或异步任务，音频生成音频参数由各适配器校验 | 不在某操作适配器白名单的字段拒绝；采样率、语种/说话人和音频时长能力以目录及响应明确值为准，账号可用权限未知 | [豆包音频生成 API](https://docs.volcengine.com/docs/doubao-voice/audio-generation-http?lang=zh)；`volcengine_speech` 适配器 |
| `gpt-image-2`、`gpt-image-2.5-flare`、`gpt-image-2.5-sunburst` | ModelTop；图片生成 | 适配器白名单约束提示词、尺寸、张数、输出格式及已显式声明的 token 用量能力 | 退役 MaxModel 不再是候选；未返回的图片 token 或尺寸能力未知，不估算 | [ModelTop GPT Image 系列](https://modeltop.ai/docs/modelhub/openai/gpt-image-series.html)；`MODELTOP_MODELS` |
| `dreamina-seedance-2.5-filter-off`、`dreamina-seedance-2.0-filter-off`、`dreamina-seedance-2.0-fast-filter-off`、`dreamina-seedance-2.0-mini-filter-off` | ModelTop；异步视频 | 与前面跨供应商表列出的 ModelTop 分辨率、素材数、`seed`、音频和末帧边界一致 | `output_format`、不支持的时长/分辨率及其他未知字段拒绝；ModelTop 账号或供应商可用性未知 | [ModelTop Seedance 2 系列](https://modeltop.ai/docs/modelhub/doubao/sd-2.html)；`_video_submit_payload` 与 ModelTop capability 表 |
| `vega-1.0-lite`、`vega-image-1.0-lite`、`vega-image-1.0-flash`、`vega-image-1.0-pro` | 腾讯云 TokenHub；异步视频/图片 | 前述表给出官方端点、Bearer API Key、固定模型 ID、媒体输入、分辨率/尺寸、状态和结果 URL | 不接受 VOD SecretId/SecretKey、TC3、Data URL 或素材组 ID；未知账号权限不视为通过 | [TokenHub WAND 视频](https://cloud.tencent.com/document/product/1823/138195)、[WAND 图片](https://cloud.tencent.com/document/product/1823/137203) |
| `vega-1.0-pro`、`vega-1.0-pro-fast`、`vega-1.0-pro-mini`、`vega-1.5-pro`、`wand-vega-vl-1.0-lite`、`wand-vega-vl-1.0-flash`、`wand-vega-vl-1.0-pro` | 仅历史目录/账单身份；已退役 | 保留历史 alias、上游模型、真实用量和价格维度以核账；不生成新请求 | 不提供 VOD/VL 运行连接；未完成任务返回 410 | 代码 `vega.py`、`vega_vl.py` 的历史数据结构与 OpenSpec 退役契约 |

运行时总约束：当前别名字段和能力的权威表是模型目录与适配器，不把供应商文档中的可选参数默认为项目支持。未知输入字段、未知值、当前账号权限和远端素材是否可读要分别处理；静态矩阵不代表真实账号验收。

2026-12-03 官方资料核对：[方舟图片生成 API](https://docs.volcengine.com/docs/ark/image-generation-api?lang=zh)、[BytePlus 图片生成 API](https://docs.byteplus.com/en/docs/modelark/image-generation-api)、[方舟多模态向量 API](https://docs.volcengine.com/docs/ark/multimodal-vectorization-api?lang=zh)、[豆包音频生成 API](https://docs.volcengine.com/docs/doubao-voice/audio-generation-http?lang=zh)、[万相 3.0 视频 API](https://help.aliyun.com/zh/model-studio/wan3-video-generation-api-reference)及 [MiniMax H3 视频 API](https://platform.minimax.cn/docs/api-reference/video-generation-v2-create)。供应商文档列出的能力不自动成为本站能力：例如万相的参考视频、音频、文件和网页能力不在现有适配器白名单内。

跨供应商分流以“请求兼容的候选集”为分母，权重仅表示比例，不是限额。请求如包含渠道专属的合法功能，先排除不支持该功能的渠道，再对剩余权重随机抽取。一个渠道失败后不自动切换；`asset://` 在多渠道组里无法确认所属渠道时返回 422，改用 HTTP(S) URL。远程素材 URL 的访问权限、文件大小和上游瞬时状态无法提前判定。

## 官方资料

- [DeepSeek 图像理解](https://api-docs.deepseek.com/guides/vision/)、[Responses API](https://api-docs.deepseek.com/guides/responses_api/)、[Responses API 参考](https://api-docs.deepseek.com/api/create-response/)、[DeepSeek Web Tools](https://api-docs.deepseek.com/guides/web_tools/)
- [火山方舟模型目录](https://docs.volcengine.com/docs/ark/model-list?lang=en)、[图片理解](https://docs.volcengine.com/docs/ark/image-understanding?lang=zh)、[Responses API](https://docs.volcengine.com/docs/ark/create-model-responses-api?lang=en)
- [BytePlus 视频任务创建 API](https://docs.byteplus.com/en/docs/modelark/create-video-generation-task-api)、[Seedance 2.0 系列说明](https://docs.byteplus.com/en/docs/ModelArk/seedance-2-0)、[Seedance 2.5 说明](https://docs.byteplus.com/en/docs/modelark/seedance-2-5?redirect=1)
- [ModelTop Seedance 2 系列](https://modeltop.ai/docs/modelhub/doubao/sd-2.html)、[GPT Image 系列](https://modeltop.ai/docs/modelhub/openai/gpt-image-series.html)
- [腾讯 TokenHub WAND 视频](https://cloud.tencent.com/document/product/1823/138195)、[WAND 图片](https://cloud.tencent.com/document/product/1823/137203)、[TokenHub 模型目录](https://cloud.tencent.com/document/product/1823/130051)

来源核对仅说明文档契约。本项目未执行真实供应商推理、账号权限检查或付费端到端验收。
