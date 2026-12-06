# maxmodel-channel Specification

## Purpose

为项目提供受控的 MaxModel 上游渠道，并按当前审核过的完整模型目录开放其多厂商模型，同时保持项目权限、公开响应、用量账本和历史任务边界。

## Requirements

### Requirement: MaxModel 渠道凭证与官方地址受控
系统 SHALL 允许超级管理员按现有再认证流程创建、轮换、启停和删除 MaxModel 渠道，并使用独立凭证加密保存 MaxModel API Key；上游地址 MUST 固定为官方 HTTPS 主机，客户及管理员配置 MUST NOT 覆盖该地址。

#### Scenario: 创建 MaxModel 渠道
- **WHEN** 超级管理员通过当前密码与 TOTP 再认证提交所属项目、渠道名称和有效 MaxModel API Key
- **THEN** 系统创建项目内 MaxModel 渠道并加密保存凭证，响应、日志和审计记录均不包含凭证明文

#### Scenario: 拒绝自定义上游地址
- **WHEN** 渠道配置或客户请求尝试传入 Base URL、供应商、项目或真实上游模型 ID
- **THEN** 系统拒绝不允许的配置字段，且请求仍只能访问固定的 `https://api.maxmodel.com` 官方主机

#### Scenario: 无推理费用的渠道探测
- **WHEN** 超级管理员执行 MaxModel 渠道测试
- **THEN** 系统只调用官方模型列表接口验证凭证，不创建推理任务、不产生推理用量，也不在响应中返回 API Key

### Requirement: 提供审核过的当前 MaxModel 模型目录
系统 SHALL 提供 2026-12-04 核对的 MaxModel 官方 `models/list.json` 完整目录快照中的全部 113 个模型，并保留每个模型的 ID、名称、厂商分组、能力及接口类型；新模型 MUST 默认不绑定到任何项目。

#### Scenario: 查看当前完整模型目录
- **WHEN** 管理端或客户模型发现接口读取已审核目录
- **THEN** 返回该快照全部 113 个模型，厂商按官方分组显示，接口类型和能力与目录记录一致

#### Scenario: 官方目录后续新增模型
- **WHEN** MaxModel 在线目录在该快照后增加、删除或修改模型
- **THEN** 系统运行时不自动引入未经审核的目录变更，只有经版本更新审核的目录才对客户可见

#### Scenario: 新模型尚未由项目启用
- **WHEN** 项目管理员读取新发布的 MaxModel 模型
- **THEN** 模型显示为项目未启用且无渠道成员，客户不能仅凭其出现在全局目录中调用

### Requirement: 按模型目录接口类型转发
系统 SHALL 按审核目录的 `endpoint` 将模型映射到项目现有的 Chat、Responses、图像、视频、Embedding、语音合成或语音转写操作，并保持各操作既有公开请求、响应、权限和错误契约；MUST NOT 新增 Claude 或 Gemini 原生协议入口。

#### Scenario: 转发 Chat 与 Responses 模型
- **WHEN** 客户调用标记为 `chat` 或 `responses` 的已启用模型
- **THEN** 系统使用 MaxModel 官方对应接口转发，拒绝模型不支持的操作或流式模式，并返回平台既有响应格式

#### Scenario: 转发图像和视频模型
- **WHEN** 客户调用标记为 `image` 或 `video` 的已启用模型
- **THEN** 图像按现有图像任务契约处理；视频提交后以 MaxModel 返回的任务 ID 固定渠道，并按官方查询接口轮询结果，不重复创建任务

#### Scenario: 转发向量与音频模型
- **WHEN** 客户调用标记为 `embedding`、`tts` 或 `transcription` 的已启用模型
- **THEN** 请求分别使用对应官方接口及当前客户 API 操作，不把不兼容的操作路由到 MaxModel

#### Scenario: MaxModel 不支持取消异步任务
- **WHEN** 客户尝试取消 MaxModel 接受且仍在运行的视频任务
- **THEN** 系统返回明确的“不支持上游取消”结果，不调用未文档化的取消路径，也不把任务误报为已取消

### Requirement: MaxModel 调用遵循渠道与账本安全边界
系统 SHALL 通过已启用项目模型和有效业务 Key 授权 MaxModel 请求，按现有能力筛选和渠道组规则选路；成功用量只取平台可信计量或供应商真实返回值，未知用量 MUST 保持未知。

#### Scenario: 项目未授权 MaxModel 模型
- **WHEN** 客户业务 Key 请求未由该项目启用或没有兼容可用渠道的模型
- **THEN** 系统在发送上游请求前拒绝调用

#### Scenario: 上游结果未知
- **WHEN** 请求已可能被 MaxModel 接受但连接中断或结果无法确认
- **THEN** 系统按既有幂等和结果未知规则返回，不自动重复创建图像或视频任务，也不估算未知用量为零

### Requirement: MaxModel 退役历史保持隔离
系统 SHALL 保留退役 MaxModel 渠道、任务、用量、凭证版本关联和冻结账单，不自动启用旧渠道或将历史任务改绑到新凭证；旧记录 MUST NOT 作为新请求候选。

#### Scenario: 部署恢复后的 MaxModel 能力
- **WHEN** 数据库包含本次恢复前已禁用的 MaxModel 渠道及历史记录
- **THEN** 系统保留其历史关联，旧渠道继续禁用，新请求仅可选择经管理员新建的渠道
