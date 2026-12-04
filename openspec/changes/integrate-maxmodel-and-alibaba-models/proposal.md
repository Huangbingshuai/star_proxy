# Proposal

## Why

项目当前主规范将 MaxModel 标记为退役并禁止新渠道，而官方仍提供包含多个厂商与接口类型的完整模型目录；现有阿里百炼直连渠道也只登记了万相视频模型。恢复 MaxModel 新渠道并补全其当前模型目录，同时把目录中的阿里巴巴模型接到现有阿里百炼官方渠道，可让项目按同一公开模型名使用聚合渠道或阿里官方渠道。

## What Changes

- 恢复新建和使用 MaxModel 渠道的能力，固定使用官方 API 根地址 `https://api.maxmodel.com/v1`，仍由超级管理员再认证后管理加密凭证；不自动启用或迁移已退役渠道及旧凭证。
- 以 MaxModel 官方机器可读目录作为模型清单来源，按本次核对时的全部 113 个条目建立模型别名、厂商分组、接口类型和能力；保持当前客户 API 路径及响应契约，不新增 Claude/Gemini 原生协议。
- 保留完整的 15 个 MaxModel「阿里巴巴」目录 ID；只将其中阿里官方当前仍可调用、且 ID 同名的 11 个模型登记为阿里百炼候选。四个已下线模型只保留在 MaxModel 目录，不进入阿里百炼渠道。
- 移除当前禁止 MaxModel 新建、启用和绑定的规范要求，保留既有任务、用量、账单及退役渠道历史；项目模型仍按现有渠道组、能力校验、幂等和计费规则运行。
- 沿用现有渠道管理与模型厂商筛选界面，补齐 MaxModel 选项及当前目录涉及的厂商标签、图标和说明，并同步公开 API 与部署/使用文档。

## Capabilities

### New Capabilities

- `maxmodel-channel`: MaxModel 渠道管理、当前模型目录及按目录接口类型转发。
- `aliyun-bailian-models`: 阿里百炼官方渠道对 MaxModel 阿里巴巴组中当前可调用同名模型的直连映射。

### Modified Capabilities

- `model-weighted-routing`: 移除“退役 MaxModel 渠道”的禁止性要求；保留旧记录并允许新渠道进入既有加权渠道组和能力校验流程。

## Impact

涉及 `backend/app/provider_relay.py`、`backend/app/database.py`、供应商路由和模型目录、现有阿里百炼与 MaxModel 图片/视频/Embedding/音频转发适配、超级管理员渠道表单和厂商筛选、后端迁移与模拟上游测试、`backend/CLIENT_API.md`、根 README 及相关模型说明。MaxModel 目录在核对日每日更新；本变更纳入核对时的完整目录快照，未来新增模型通过版本更新审核，不在服务启动时自动引入外部目录内容。
