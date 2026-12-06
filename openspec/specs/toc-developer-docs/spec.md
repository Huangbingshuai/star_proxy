# toc-developer-docs Specification

## Purpose

让客户在注册前也能查看 ToC 接入方式，并从准确、可复制的 API 示例开始集成，同时不暴露账户、业务 Key 或供应商路由信息。

## Requirements

### Requirement: 公开开发文档
系统 SHALL 在 /workspace/docs/ 提供无需登录即可访问的接入文档和调用示例。

#### Scenario: 未登录客户打开文档
- **WHEN** 未登录客户打开 /workspace/docs/
- **THEN** 系统展示公开接入说明，不要求客户会话，也不读取账户私有数据

#### Scenario: 从文档进入工作台
- **WHEN** 客户选择登录或创建账户入口
- **THEN** 浏览器导航至 /workspace/app/，文档页面不要求先登录

### Requirement: 文档示例遵循当前接口能力
系统 SHALL 仅记录当前 ToC 已开放的接口、模型能力、请求限制和用量规则，不把未验证或未开放的能力描述为可用。

#### Scenario: 复制模型调用示例
- **WHEN** 客户复制模型调用示例
- **THEN** 示例使用公开接入地址、当前目录中的模型 ID 或明确的模型 ID 占位符，并符合该模型已公开的调用能力和限制

#### Scenario: 查看不支持的调用方式
- **WHEN** 当前目录未确认所选模型支持某种接口或模式
- **THEN** 文档不会为该组合提供暗示可用的调用示例

### Requirement: 文档不得包含真实凭证或内部路由
系统 SHALL 在文档和示例中使用 API Key 占位符，并仅说明客户可见的公开接入地址。

#### Scenario: 客户复制鉴权示例
- **WHEN** 客户复制需鉴权的代码示例
- **THEN** 示例仅使用 <YOUR_API_KEY> 等占位值，且不会包含真实凭证、渠道信息、内部 Base URL 或上游模型 ID
