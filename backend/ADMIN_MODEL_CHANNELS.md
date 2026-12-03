# 项目模型渠道组管理接口

仅普通管理员会话可调用；写操作必须通过同源 Cookie 和 CSRF 校验。渠道属于项目，由超级管理员管理凭证；本接口不返回凭证明文。

`GET /api/internal/project/{projectName}/models` 返回每个模型的 `manufacturer`（模型厂商）、`provider`（目录默认接入类型）、`channels`（渠道成员）和 `version`。未配置模型的版本为 0。成员包括 `channelId`、名称、接入类型、状态和 `weight`。

`routingMode` 为 `manual` 或 `automatic`，旧数据和新绑定默认为 `manual`。自动模式返回 `weightUpdatedAt`、`weightError` 及各成员 `dynamicWeight`：`factor` 为有效系数，`effectivePercent` 为全部已显示成员的比例，`sampleCount`、`successRate`、`averageResponseMs` 和 `status` 解释近 60 分钟的评分。状态包括 `ready`、`insufficient`、`comparison_insufficient`、`error`；失败时按手动基准分配。实际请求会先筛选可用和能力兼容的候选，再对剩余有效权重归一化。

渠道成员还包含脱敏的 `health` 摘要：`state` 为 `healthy`、`open`（冷却中）或 `half_open`（单个真实请求试探中）；`failureCount` 为连续故障数；`lastErrorClass`、`lastFailureAt`、`cooldownUntil` 和 `probeExpiresAt` 用于查看最近故障及试探时间。渠道 `status` 仍表示超级管理员的手动启停，手动停用优先于健康恢复；摘要不包含供应商凭证或上游响应正文。

供应商返回 HTTP 401 时，`lastErrorClass` 记录为 `authentication`，默认连续三次进入冷却；客户业务 Key 的鉴权失败不会计入渠道故障。401 不触发同一请求的自动重发。

每个模型的 `channelMetering` 按接入类型返回 `status`（`compatible`、`unknown` 或 `incompatible`）、`message` 和 `missingMetrics`，仅表示配置时的保守判断；实际请求缺少真实用量时仍会待核算。销售价格按模型统一设置，渠道官方价格只供参考。

普通管理员可在草稿账单详情查看 `pendingItems` 中的来源、原因和 `requiredRules`。对可补录的真实用量，`POST /api/internal/billing/statements/{statementId}/pending/{itemId}/resolve` 接受 `currentPassword`、非空 `evidence` 和 `measurements` 数组（每项为 `metric`、`dimension`、十进制字符串 `quantity`）。指标和维度必须属于用量发生账期的销售规则，且每类指标至少填写一项；结果未知的上游操作和价格冲突不能通过补录绕过。操作需要管理员会话、CSRF 和当前密码，原子保存依据及审计；账单随后重新核算，已确认账单不允许修改。

模型用量记录通过 `GET /api/internal/inference/usage` 查询。记录的 `provider` 与 `channelName` 标识实际成功渠道；`platformMeasurement` 在该请求已完成平台计量时包含 `status`、`metrics`、`meterVersion`、`tokenizerVersion`、`method` 和 `pendingReason`。平台计量切换生效后，`platformMeasurement.metrics` 是客户响应及销售账单的共同计量来源；顶层历史 Token/媒体字段和供应商 usage 仅供兼容或诊断，不应据此重算新规则账单。`pending` 表示仍需核对该条平台计量，详情见[计费 API 的平台计量说明](ADMIN_BILLING_API.md#23-平台计量切换与新价目)。

`PUT /api/internal/project/{projectName}/models/{model}/channels` 使用读取到的版本更新单个模型：

```json
{
  "version": 1,
  "enabled": true,
  "routingMode": "automatic",
  "channels": [
    {"channelId": "channel-id-a", "weight": 70},
    {"channelId": "channel-id-b", "weight": 30}
  ]
}
```

渠道必须属于当前项目、支持该模型且不重复，权重为 1–10000 的整数。新请求先筛选可用且能力兼容的渠道，再按候选权重的相对比例随机分配；权重不是请求上限。成功返回 `projectName` 和更新后的 `model`。版本过期返回 `409 model_binding_conflict`，客户端应重新读取后由管理员确认更改。跨项目、无效权重和不兼容组合均拒绝整次更新。

`routingMode` 可省略，省略时保留既有模式。自动模式每 60 秒按需刷新整组评分，使用最近 60 分钟已知结果的成功率和平均响应时长；未知结果不参与评分，单渠道少于 20 次或整组不足两个渠道达标时沿用基准。系数限定在 0.5–2 倍，不修改保存的 `weight`。查询失败回退基准；该进程内快照遵循单实例、单 worker 部署假设。

旧的 `PUT /api/internal/project/{projectName}/models` 以及包含主渠道字段的渠道组写入返回 `409 channel_group_update_required`，客户端须升级后使用渠道组接口。删除仍被渠道组引用的渠道会被拒绝。
