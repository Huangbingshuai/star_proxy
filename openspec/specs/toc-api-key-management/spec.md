# toc-api-key-management Specification

## Purpose

让已验证的 ToC 客户在个人账户下自行管理多个业务 API Key，并在不改变 Bearer Key 调用契约的前提下隔离不同账户及其用量历史。

## Requirements

### Requirement: 账户自助创建多个业务 Key
系统 SHALL 允许已验证且有效的 ToC 账户创建多个业务 API Key，并由服务端把每个 Key 绑定到该账户和平台配置的共享火山项目。

#### Scenario: 创建第二个 Key
- **WHEN** 已验证客户再次创建 Key
- **THEN** 系统创建独立 Key 并保留同账户已有 Key，不要求客户提供或覆盖 `projectName`

#### Scenario: 未验证账户创建 Key
- **WHEN** 未验证或已停用账户尝试创建 Key
- **THEN** 系统拒绝操作且不产生可用业务 Key

### Requirement: 完整密钥只展示一次
系统 SHALL 只在成功创建 Key 的响应中返回完整密钥，持久化不可逆校验值和展示所需前缀。

#### Scenario: 首次显示密钥
- **WHEN** Key 创建成功
- **THEN** 客户可复制一次完整 `vap_live_*` 密钥，并看到仅展示一次的安全提示

#### Scenario: 再次查看 Key
- **WHEN** 客户列出或打开已有 Key
- **THEN** 系统仅返回名称、前缀、状态、创建时间和最近使用信息，不返回完整密钥

### Requirement: Key 归属校验
系统 SHALL 在所有客户 Key 管理及账户用量查询中校验 Key 所属账户，客户不能读取或修改其他账户的 Key。

#### Scenario: 跨账户访问 Key
- **WHEN** 一个账户读取、停用或查询另一个账户的 Key
- **THEN** 系统拒绝请求且不泄露目标 Key 的详细状态

### Requirement: Key 停用与历史保留
系统 SHALL 允许账户停用自身 Key，并在后续业务请求中立即拒绝该 Key，同时保留 Key 关联的历史任务、用量和账务记录。

#### Scenario: 停用后调用
- **WHEN** 客户停用 Key 后使用该 Key 调用客户 API
- **THEN** 系统按现有业务 Key 鉴权契约拒绝调用

#### Scenario: 停用 Key 的历史查询
- **WHEN** 账户查看已停用 Key 的用量历史
- **THEN** 系统继续展示该 Key 已保存的历史用量，不允许历史数据改归其他账户

### Requirement: 业务 Key 和工作台会话分离
系统 SHALL 继续只使用业务 Bearer Key 认证 `/v1/*` 和其他客户业务接口；工作台 Cookie 只能认证账户管理 API。

#### Scenario: 使用工作台 Cookie 调用模型接口
- **WHEN** 浏览器只携带 ToC 账户会话请求模型或素材业务接口
- **THEN** 系统返回未授权响应，不将 Cookie 转换为业务 Key
