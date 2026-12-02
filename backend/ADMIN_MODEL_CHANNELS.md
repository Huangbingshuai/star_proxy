# 项目模型渠道组管理接口

仅普通管理员会话可调用；写操作必须通过同源 Cookie 和 CSRF 校验。渠道属于项目，由超级管理员管理凭证；本接口不返回凭证明文。

`GET /api/internal/project/{projectName}/models` 返回每个模型的 `manufacturer`（模型厂商）、`provider`（当前接入类型）、`channels`（渠道成员）和 `version`。未配置模型的版本为 0。成员包括 `channelId`、名称、接入类型、状态、`weight` 和 `primary`。

每个模型的 `channelMetering` 按接入类型返回 `status`（`compatible`、`unknown` 或 `incompatible`）、`message` 和 `missingMetrics`，仅表示配置时的保守判断；实际请求缺少真实用量时仍会待核算。销售价格按模型统一设置，渠道官方价格只供参考。

普通管理员可在草稿账单详情查看 `pendingItems` 中的来源、原因和 `requiredRules`。对可补录的真实用量，`POST /api/internal/billing/statements/{statementId}/pending/{itemId}/resolve` 接受 `currentPassword`、非空 `evidence` 和 `measurements` 数组（每项为 `metric`、`dimension`、十进制字符串 `quantity`）。指标和维度必须属于用量发生账期的销售规则，且每类指标至少填写一项；结果未知的上游操作和价格冲突不能通过补录绕过。操作需要管理员会话、CSRF 和当前密码，原子保存依据及审计；账单随后重新核算，已确认账单不允许修改。

`PUT /api/internal/project/{projectName}/models/{model}/channels` 使用读取到的版本更新单个模型：

```json
{
  "version": 1,
  "enabled": true,
  "channels": [
    {"channelId": "channel-id-a", "weight": 70, "primary": true},
    {"channelId": "channel-id-b", "weight": 30, "primary": false}
  ]
}
```

渠道必须属于当前项目、支持该模型且不重复，权重为 1–10000 的整数，必须恰有一个主渠道；权重只保存，不参与请求分配。成功返回 `projectName` 和更新后的 `model`。版本过期返回 `409 model_binding_conflict`，客户端应重新读取后由管理员确认更改。跨项目、无效权重、主渠道错误和不兼容组合均拒绝整次更新。

旧的 `PUT /api/internal/project/{projectName}/models` 在项目存在新版渠道组后返回 `409 channel_group_update_required`，防止旧客户端覆盖渠道组；旧项目仍可使用单渠道更新。删除仍被渠道组引用的渠道会被拒绝。
