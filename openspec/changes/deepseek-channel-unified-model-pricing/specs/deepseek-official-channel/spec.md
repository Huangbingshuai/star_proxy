# Spec Delta

## Purpose

支持项目安全接入 DeepSeek 官方模型服务，明确渠道凭证管理、模型能力映射和客户请求的权限边界。

## ADDED Requirements

### Requirement: 官方渠道管理
系统 SHALL 允许超级管理员为客户项目创建、轮换和管理 DeepSeek 官方渠道，并使用独立主密钥加密 API Key。

#### Scenario: 创建官方渠道
- **WHEN** 超级管理员完成密码与动态验证码再认证并提交项目及有效格式的 API Key
- **THEN** 系统加密保存凭证并在所属项目显示 DeepSeek 官方渠道，响应不包含凭证明文

### Requirement: 官方路由和能力
系统 SHALL 使用固定官方 HTTPS 地址和经官方文档核实的上游模型映射，并根据实际主渠道声明支持的操作和流式能力。

#### Scenario: 官方渠道作为主渠道
- **WHEN** 项目模型绑定兼容的 DeepSeek 官方主渠道且有效业务 Key 调用支持的接口
- **THEN** 请求以对应官方模型 ID 转发，客户不能覆盖地址、凭证或上游模型 ID

#### Scenario: 不支持的接口
- **WHEN** 客户调用官方渠道未支持的模型操作
- **THEN** 系统在请求上游前返回明确的能力不支持错误

### Requirement: 项目权限和渠道隔离
系统 SHALL 仅允许项目内兼容渠道加入该项目的模型渠道组，并按项目共享有效业务 Key 的模型权限。

#### Scenario: 跨项目渠道
- **WHEN** 管理员将其他项目的官方渠道加入渠道组
- **THEN** 系统拒绝更新且原配置保持不变
