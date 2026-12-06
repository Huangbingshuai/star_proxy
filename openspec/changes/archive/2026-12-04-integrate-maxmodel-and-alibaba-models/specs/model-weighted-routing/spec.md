# Spec Delta

## REMOVED Requirements

### Requirement: 退役 MaxModel 渠道
系统 MUST 禁止创建、启用、绑定或向 MaxModel 发送新推理请求，并移除管理界面的该渠道选项；系统 SHALL 保留历史渠道、任务、用量和账单关联。

#### Scenario: 旧渠道与历史记录
- **WHEN** 旧数据库包含 MaxModel 渠道及其历史任务、用量或账单
- **THEN** 系统保留历史记录和归属，不向该渠道发送新请求或自动转移凭证

#### Scenario: 创建新渠道
- **WHEN** 客户端尝试创建、启用或绑定 MaxModel 渠道
- **THEN** 系统明确拒绝且不创建或修改渠道配置

**Reason**: 本次需求经用户确认取代 MaxModel 退役策略，MaxModel 作为新渠道重新开放。

**Migration**: 保留现有历史渠道、任务、用量和账单。现有退役渠道继续禁用，不能自动恢复或迁移凭证；需要由超级管理员按新官方端点重新创建渠道。新请求按 `maxmodel-channel` 及既有项目渠道组要求路由。
