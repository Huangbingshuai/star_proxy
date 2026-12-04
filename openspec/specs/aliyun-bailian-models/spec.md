# aliyun-bailian-models Specification

## Purpose

扩展现有阿里百炼官方渠道，使项目能够按 MaxModel 当前阿里巴巴模型组中的同一公开模型 ID，直接使用具备对应地域和能力的阿里官方模型服务。

## Requirements

### Requirement: 阿里百炼直连当前可调用的同名模型
系统 SHALL 在现有 `aliyun_bailian` 渠道类型下提供 MaxModel 当前阿里巴巴分组中仍由阿里官方支持直接调用的模型；公开 ID MUST 与对应官方模型 ID 完全一致，已下线模型 MUST NOT 进入该渠道候选，模型厂商 MUST 显示为阿里巴巴。

#### Scenario: 查看阿里百炼官方渠道支持的模型
- **WHEN** 管理员查看当前模型目录或阿里百炼渠道支持模型
- **THEN** 阿里百炼渠道包含仍可调用的同名模型 `qwen3.7-max`、`qwen3.7-plus`、`qwen3.8-flash`、`qwen3.8-max`、`qwen3-coder-flash`、`qwen3-vl-plus`、`qwen-flash`、`qwen-max`、`qwen-plus`、`text-embedding-v3` 和 `text-embedding-v4`，其厂商均显示为阿里巴巴；Chat 仅开放给前 9 个文本模型，Responses 仅开放给 `qwen3.7-max`、`qwen3.7-plus`、`qwen3.8-flash`、`qwen3.8-max`，视觉输入仅开放给 `qwen3.7-plus`、`qwen3.8-flash`、`qwen3.8-max`、`qwen3-vl-plus`，Embedding 仅开放给两个 `text-embedding` 模型；已下线的 `qwen-image-edit`、`qwen-image-max`、`qwen-image-plus`、`qwen-turbo` 不属于阿里百炼候选，但仍保留 MaxModel 目录记录

#### Scenario: 项目尚未启用新模型
- **WHEN** 项目读取上述新增模型且管理员尚未为项目启用模型并配置渠道
- **THEN** 模型仍显示为项目未启用，不因目录加入而自动对客户开放或开始计费

### Requirement: 阿里百炼请求使用官方凭证和地域端点
系统 SHALL 使用所属项目中已加密保存的阿里百炼 API Key、Workspace ID 和所选地域调用官方端点；模型别名到官方模型 ID 的映射 MUST 有当前官方文档依据，且 API Key 与 Workspace 端点地域 MUST 匹配。

#### Scenario: 调用阿里百炼文本模型
- **WHEN** 客户调用已启用的阿里百炼 Qwen 文本模型
- **THEN** 系统经官方 Workspace 专属 `/compatible-mode/v1` 接口发送请求，使用同一公开别名映射到官方模型 ID，并按模型能力限制 Chat、Responses、流式、视觉输入和地域

#### Scenario: 调用向量模型
- **WHEN** 客户调用已启用的 `text-embedding-v3` 或 `text-embedding-v4`
- **THEN** 系统使用阿里官方 Embedding 接口和对应模型能力，不将其误路由为文本 Chat

#### Scenario: 凭证地域与渠道地域不匹配
- **WHEN** 阿里百炼 API Key 所属地域与渠道请求端点地域不一致
- **THEN** 系统不尝试其他地域、不改写凭证或模型 ID，并返回已脱敏的上游鉴权错误

### Requirement: 阿里百炼模型按已验证能力加入项目渠道组
系统 SHALL 仅将具备官方模型映射且支持当前操作的阿里百炼模型作为候选渠道；能力未知或当前地域不可用 MUST NOT 被视为兼容。

#### Scenario: 同一模型可由 MaxModel 或阿里百炼处理
- **WHEN** 项目模型渠道组包含该模型的 MaxModel 与阿里百炼渠道，且两渠道均已启用并支持本次操作
- **THEN** 系统按既有渠道组权重与请求能力筛选规则选路，客户请求及公开模型别名保持不变

#### Scenario: 阿里百炼不支持该操作
- **WHEN** 客户请求的操作、图像输入或参数超出当前阿里百炼模型经官方确认的能力
- **THEN** 系统在发送请求前排除该渠道；不存在兼容候选时明确拒绝，不静默丢弃参数

### Requirement: 阿里百炼用量遵循既有平台账本
系统 SHALL 按现有平台计量规则记录阿里百炼文本和 Embedding 的成功用量；供应商未返回或平台无法可靠测得的用量 MUST 保持未知，新增模型 MUST NOT 自动获得默认销售价格。

#### Scenario: 返回可核验的成功用量
- **WHEN** 阿里百炼成功响应包含受支持的真实用量字段，或平台本地计量规则可精确确定用量
- **THEN** 系统按既有用量规则记录且仅结算一次，并通过项目已配置销售价格处理

#### Scenario: 用量缺失或销售价格未配置
- **WHEN** 成功响应缺少可核验用量或项目尚未设置该模型销售价格
- **THEN** 系统将未知计量保留为未知或进入现有待核算流程，不将未知当作零用量或自动创建零元价
