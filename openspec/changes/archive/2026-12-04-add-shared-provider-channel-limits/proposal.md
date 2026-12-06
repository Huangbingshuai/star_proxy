# Proposal

## Why

同一项目的多个业务 Key 共用模型渠道池，但现有限流主要按 Key 或项目计数，无法限制这些 Key 汇集到同一供应商渠道后的总 QPS 和并发数。上游限额因此可能被突发流量突破，造成 429、延迟或服务中断。

## What Changes

- 为每个供应商渠道增加可选的共享 QPS 和最大并发配置，按渠道凭证跨模型、跨业务 Key 生效；未配置时保持不限制，兼容现有渠道。
- 选路时原子预留渠道容量，再在兼容、健康且仍有容量的候选中沿用现有手动/自动权重。无可用渠道容量时不排队，返回带 `Retry-After` 的 HTTP 429，且不调用上游。
- 在超级管理员渠道管理界面提供限额配置和状态展示，写操作沿用现有再认证、CSRF 与审计保护。
- 区分本地容量拒绝和供应商错误；本地拒绝不计为渠道故障、成功率样本或供应商用量。

## Capabilities

### New Capabilities

- `provider-channel-capacity-limits`: 按渠道凭证跨模型和业务 Key 共享 QPS、并发容量，并在容量不足时安全改选或明确限流。

### Modified Capabilities

无。现有 API Key 模型 QPS、项目模型渠道组权重和渠道故障切换保持原契约；新增能力在其上增加渠道级容量约束。

## Impact

- 后端：`backend/app/provider_relay.py`、渠道健康/选路附近组件、`backend/app/routers/providers.py`、`backend/app/database.py`，新增或扩展渠道容量协调器。
- 控制台：`app/provider-channels-panel.tsx` 及其请求类型，为超级管理员增加渠道容量设置。
- 测试与文档：覆盖 SQLite 幂等升级、跨 Key/模型共享、并发竞争、容量满载重选、`Retry-After`、取消/异常释放和权限审计；同步内部 API、部署及渠道管理文档。
- 不新增运行时依赖；沿用当前 FastAPI、SQLite、React/TypeScript 和单实例部署边界。
