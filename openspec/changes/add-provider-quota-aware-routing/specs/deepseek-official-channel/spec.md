# Spec Delta

## ADDED Requirements

### Requirement: 自动查询 DeepSeek 官方账户余额
系统 SHALL 自动使用渠道当前有效的加密 API Key 查询固定 DeepSeek 官方余额接口，并读取其明确返回的可用状态和管理员选择币种的余额。

#### Scenario: 后台查询余额
- **WHEN** 后台额度刷新任务处理有效 DeepSeek 渠道
- **THEN** 系统请求 GET https://api.deepseek.com/user/balance，读取 is_available 与 CNY 或 USD 的 total_balance

#### Scenario: 官方报告账户不可用
- **WHEN** DeepSeek 返回有效响应且 is_available 为 false
- **THEN** 系统保存明确不可用状态并供自动选路排除，不依据本地用量推断余额

#### Scenario: 响应缺少币种或数据无效
- **WHEN** 响应未包含所选币种、金额不是有效非负数或响应结构无效
- **THEN** 系统将本次额度标为未知，不伪造零余额或改变供应商健康状态

#### Scenario: 保持官方请求边界
- **WHEN** 查询 DeepSeek 账户余额
- **THEN** 系统仅访问固定官方 HTTPS 主机，凭证只从加密存储临时解密使用且不得写入日志或响应
