# Design

## Context

见 [proposal.md](proposal.md) 的 Why。当前 `provider_relay.py` 已留有 MaxModel URL、图像错误解析和部分渠道分支，但 `create_channel`、列表、状态、轮换及项目渠道组均拒绝或过滤 `maxmodel`；旧 URL 为 `aiapi.maxmaas.com`。`database.py` 已把旧 MaxModel 渠道禁用，模型目录是 SQLite 中的内置种子；阿里百炼目前有 Workspace/地域配置，目录仅包含 `wan3.0-video`。模型厂商与渠道类型已分开，项目渠道组、平台用量及账单流程已有统一实现。

截至 2026-12-04，MaxModel 的[机器可读目录](https://www.maxmodel.com/models/list.json) `updated_at` 为 `2026-12-03T16:00:11Z`，包含 113 个模型、9 个厂商组和 7 种 endpoint。阿里百炼官方资料确认 Workspace 专属域名与 API Key 按地域绑定；OpenAI 兼容 Chat、Responses、文本 Embedding 分别使用 `/compatible-mode/v1/chat/completions`、`/compatible-mode/v1/responses`、`/compatible-mode/v1/embeddings`。官方模型文档分别列出输入模态、接口与地域；已下线模型从阿里百炼候选排除。实现依据为：[MaxModel API](https://www.maxmodel.com/docs/)、[百炼地域和服务部署范围](https://help.aliyun.com/zh/model-studio/regions/)、[OpenAI 兼容 Chat](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions)、[OpenAI 兼容 Responses](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-responses)、[文本向量 API](https://help.aliyun.com/zh/model-studio/text-embedding-synchronous-api)、[模型下线公告](https://help.aliyun.com/zh/model-studio/model-depreciation)。

## Goals / Non-Goals

**Goals:** 恢复新 MaxModel 渠道；把当前审核快照里的所有模型及厂商/endpoint 元数据加入目录；仅为阿里百炼开放该组中阿里官方当前可调用且同名的模型，已下线模型仅保留 MaxModel 目录记录；保证项目权限、真实用量、旧数据和现有管理界面约束继续生效。

**Non-Goals:** 不新增 Claude `/v1/messages` 或 Gemini `/v1beta` 原生客户协议；不在服务启动时抓取并自动开放不断变化的在线目录；不从上游模型清单复制价格、不自动设置项目销售价或启用项目模型；不迁移旧 MaxModel 凭证；不执行真实付费推理验证。

## Decisions

1. **恢复既有渠道类型，并把旧渠道显式标为历史记录。** 继续使用内部 provider `maxmodel` 和已有加密凭证路径，MaxModel 的 Base URL 固定为 `https://api.maxmodel.com/v1`。创建渠道时不接受 Base URL 等配置字段。SQLite 增加幂等的历史退役标记列；一次性迁移标记部署前已有的 MaxModel 渠道，保留其行、任务、账单和归属。管理端可将旧行显示为“仅历史”，但不能测试、轮换或重新启用；新建渠道使用同一 provider 类型且不带历史标记。这样避免删除历史数据，也避免恢复旧代码后旧凭证意外开始服务。MaxModel 渠道测试只调用官方 `GET /v1/models`，不调用推理。

2. **将完整模型目录作为版本化静态快照。** 在实施开始时重新抓取并审核 `https://www.maxmodel.com/models/list.json`，用其 `id` 作为公开别名与 MaxModel 上游 ID、`name` 作为显示名、`group` 作为厂商归属、`capabilities` 与 `endpoint` 生成模型类型和能力；未知 endpoint 或能力不支持时不猜测为可用。当前研究快照为 113 项：OpenAI 34、Anthropic 15、Google 14、阿里巴巴 15、智谱 12、xAI 9、字节跳动 8、DeepSeek 4、百度 2。endpoint 统计为 Chat 89、Responses 5、图像 8、视频 1、Embedding 5、TTS 3、转写 2。目录后续变更只随代码版本复核后更新，不作启动时网络同步；目录不含可靠销售价，不以其推导账单价格。

3. **按 endpoint 映射到现有客户操作。** MaxModel 文档给出的路径为：

   | 目录 endpoint | MaxModel 官方路径 | 项目现有操作 |
   | --- | --- | --- |
   | `chat` | `/v1/chat/completions` | Chat 与流式 Chat |
   | `responses` | `/v1/responses` | Responses |
   | `image` | `/v1/images/generations` | 幂等图像任务 |
   | `video` | `POST /v1/video/generations`、`GET /v1/video/generations/{task_id}` | 异步视频提交与轮询 |
   | `embedding` | `/v1/embeddings` | 文本向量 |
   | `tts` | `/v1/audio/speech` | 语音合成 |
   | `transcription` | `/v1/audio/transcriptions` | 语音转写 |

   MaxModel 视频没有文档化取消接口，因此保留本地任务状态并明确报告不支持上游取消，不构造猜测路径。图像/视频仍遵循现有幂等键作用域和结果 URL 透传规则，不自动下载到 TOS。SSE 与异步响应按平台契约归一化；上游结果未知时不得重放可能已受理的创建请求。

4. **沿用阿里百炼渠道，不新增第二种阿里供应商。** 从 15 个 Alibaba 组 ID 中仅将阿里官方当前支持直接调用且 ID 同名的 11 个模型加入 `aliyun_bailian` 候选；已下线的 `qwen-image-edit`、`qwen-image-max`、`qwen-image-plus`、`qwen-turbo` 保留在 MaxModel 全目录中，但不进入阿里百炼渠道。公开别名到官方 Model Studio ID 保持同名；按静态目录为每个模型登记已核实的 Chat、Responses、流式、视觉和地域能力。Chat、Responses 与文本 Embedding 使用 Workspace 专属 HTTPS 域名和对应 `/compatible-mode/v1` 路径；仅给官方确认支持视觉输入的模型开放单图 URL 输入。渠道组绑定时校验当前模型地域，禁止客户端覆盖域名。保留现有 `wan3.0-video` 的 DashScope 视频路由。

5. **目录分组使用显式模型元数据，不靠新增前缀猜厂商。** 现有 `_model_manufacturer` 只能识别部分前缀，无法准确覆盖 Google、Anthropic、xAI、百度等目录组。将快照中的厂商归属纳入版本化模型元数据，并由现有厂商过滤器展示；MaxModel 是接入渠道，不作为模型厂商显示。管理界面继续复用现有 provider channel 表单、模型目录筛选和项目渠道组，不引入新的 UI 框架。

6. **新增模型继承现有平台计量、账单和默认关闭规则。** 为每个新别名和 endpoint 登记已实现的平台计量操作与能力；可确定的用量使用当前平台计量规则，供应商缺失或未验证的字段保留 `NULL`/待核算。模型进入全局目录不创建项目绑定，不改变已确认账单；销售价继续由现有计费管理单独配置，缺价不等于零价。客户的阿里百炼调用使用阿里凭证，MaxModel 调用使用 MaxModel 凭证，两者不可互换。

7. **用模拟上游验证所有协议面。** `httpx.MockTransport` 覆盖固定主机、路径、鉴权头、请求模型名、同步/流式响应、图片成功/错误包络、视频 task_id 轮询、Embedding 与音频字段、供应商错误脱敏和真实/未知用量。SQLite 临时数据库验证旧渠道标记、重复初始化、目录新增和无默认项目绑定。前端沿用现有 Vitest 交互测试；不调用线上 MaxModel、阿里百炼或实际推理 API。

## Risks / Trade-offs

- [官方目录每日变化，113 项可能在编码前变化] → 实施时重新取当前目录，记录 `updated_at` 和完整校验数量；更新范围前先比对差异，未知 endpoint 不自动放行。
- [MaxModel 密钥未必开通全部公开模型] → 管理端目录表示渠道类型具备映射，不保证账号授权；请求时按上游权限失败处理，不暴露供应商错误细节或自动改投不兼容渠道。
- [阿里百炼模型按地域和 API Key 隔离] → 依据 Workspace、region 与官方模型列表/端点能力登记候选；凭证不得跨区域重试。
- [部分同名模型在近期有计划下线日期] → 核对日仍可调用的 `qwen-flash`、`qwen-max`、`qwen-plus`、`qwen3-coder-flash`、`qwen3-vl-plus` 暂时开放；上线前需按阿里官方公告再次核实，计划下线后从路由候选移除并保留历史记录。
- [媒体接口成功受理后连接中断可能导致重复扣费] → 沿用本地业务幂等、固定上游 task ID 和“结果未知不重放”策略；缺少上游真实 usage 时不估零。
- [新增 113 个别名涉及平台计量和项目销售价] → 所有别名必须有适用操作的计量规则；价格继续显式配置，不新增默认付费项目绑定。
- [真实模型权限和响应只能由真实账号端到端确认] → 代码测试使用 MockTransport；若之后需要真实付费验证，由用户另行授权并提供自己的 MaxModel Key、阿里百炼 Workspace/地域/API Key，通过系统安全配置输入，不在聊天、仓库或测试快照中提供 Secret。

## Migration Plan

1. 在 `database.py` 增加幂等列/迁移标记，把迁移时已存在的 MaxModel 渠道标成历史退役；确认重复初始化不会把新建渠道再次标旧。
2. 以当前目录快照增加模型与厂商/接口元数据；保留已有 alias、项目绑定、任务、用量、冻结账单和凭证版本，新增模型保持无项目绑定。已有同 ID 模型冲突时先比对映射与历史，不覆盖历史归属。
3. 开放新 MaxModel 渠道管理和路由，启用合适的官方 API host；扩展阿里百炼的官方模型映射与按 endpoint 请求适配。
4. 完成 MockTransport、旧库迁移、API 契约和现有风格管理界面的回归后再部署。部署前备份 SQLite；回滚代码时先禁用新 MaxModel 渠道并保存运行中任务与用量，不能删除新增渠道历史或恢复旧密钥。
