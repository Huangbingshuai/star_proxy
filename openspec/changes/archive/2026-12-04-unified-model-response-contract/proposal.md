# Proposal

## Why

当前模型适配器会透传不同渠道的用量结构和响应细节；供应商缺字段时客户账单还会进入待核算，渠道切换也可能改变客户看到的 `usage`、错误和媒体 URL。平台应按自有销售规则精确计量，不把供应商成本或其 usage 作为客户账单依据，并在所有已开放模型接口上保持渠道无关的响应契约。

## What Changes

- **BREAKING** 为当前所有已开放模型别名及其每种推理操作定义平台自有、可复现的计量规则。文本 Token 使用按公开模型别名固定且版本锁定的本地 tokenizer，基于规范化后的客户输入和公开输出计算；缓存 Token 不再是客户计费必需项，也不拆分客户输入价格。
- 使用同一平台计量结果生成客户响应 `usage` 和销售账单。渠道返回的 usage、缓存字段和供应商费用不改变客户用量或价格。平台计量值可以在本地重算；它准确代表平台定义的计费单位，不承诺等于供应商内部 Token、费用或隐藏处理量。
- 覆盖同步和流式文本、向量、图片、异步图片、视频、语音合成、录音识别和音频生成。每个模型/操作明确可直接从规范化请求、公开结果或本地媒体解析得到的计量单位；无法计算所需计量值时不得静默按零、供应商费用或未经定义的估算结算。
- 对每个公开 API 操作保持其协议形状，同时规范用量字段、平台请求/任务 ID 和错误结构；响应体、头和错误不得泄露所选供应商、渠道名、上游模型 ID 或供应商请求 ID。图片、视频和音频结果直接返回供应商提供的 HTTPS URL，不下载或写入 TOS；因此结果域名及供应商签名参数可能对客户可见，URL 有效期由供应商决定。
- 保留已确认历史账单金额和历史来源。新计量规则从明确生效时间起用于新请求，不能静默重算旧账。
- 明确文本/工具调用、图片、音视频内容和失败/中断请求的计量边界；异步操作成功完成后补齐最终用量，失败或取消任务不结算。

## Capabilities

### New Capabilities

- `model-response-normalization`: 所有已开放模型接口的渠道无关响应格式和平台自有用量计量。

### Modified Capabilities

无。响应规范化与平台计量作为独立能力定义；路由算法和渠道选择规则不变。

## Impact

影响 `backend/app/provider_relay.py`、模型目录与能力映射、响应序列化、流式响应、图片/视频/音频任务、受控媒体代理、`backend/app/billing.py`、SQLite 用量记录和迁移、客户 API 文档及前后端用量展示。管理员仍需看到实际渠道以便审计，但客户响应不显示渠道。当前未归档的 `deepseek-channel-unified-model-pricing` 明确要求只使用供应商真实用量且将缓存 Token 纳入销售规则；这些条款与本提案冲突，实施时必须同步解决，避免两套计费规范并存。

## 参考实践

- LiteLLM 将多供应商调用映射到统一的 OpenAI 风格接口，同时按端点翻译请求与响应；其本地 tokenizer 计数属于估算/回退能力，不能代表供应商实际计费值。[LiteLLM SDK](https://docs.litellm.ai/docs/python_sdk) · [端点支持与转换](https://docs.litellm.ai/docs/supported_endpoints) · [Tokenization](https://docs.litellm.ai/docs/tokenize)
- OpenRouter 的用量对象跟随调用的 API 协议，Token 统计采用模型原生 tokenizer。该模式适合透明展示供应商语义；本平台销售价格由自己制定，因此采用版本锁定的平台计量规则，并明确它不是供应商账单副本。[OpenRouter Usage Accounting](https://github.com/OpenRouterTeam/docs/blob/main/cookbook/administration/usage-accounting.mdx)
