# toc-product-site Specification

## Purpose

为 ToC 客户提供无需登录即可了解模型接入服务的公开入口，并清楚区分产品介绍、客户工作台和开发文档。

## Requirements

### Requirement: 公开产品首页与入口
系统 SHALL 在 /workspace/ 提供无需客户会话即可访问的产品首页，并链接到客户工作台和公开文档。

#### Scenario: 未登录客户访问首页
- **WHEN** 未登录客户打开 /workspace/
- **THEN** 系统展示公开产品介绍，不要求客户会话，也不返回工作台私有数据

#### Scenario: 从首页前往工作台或文档
- **WHEN** 客户选择首页上的工作台或文档入口
- **THEN** 浏览器分别导航至 /workspace/app/ 或 /workspace/docs/

### Requirement: 首页介绍使用可核实的产品信息
系统 SHALL 只使用现有工作台、客户 API 和当前文档能够支持的产品信息，不展示虚构的模型数量、客户评价、性能指标或供应商承诺。

#### Scenario: 首页展示接入能力
- **WHEN** 首页介绍模型发现、API Key 或调用方式
- **THEN** 所述能力与当前 ToC 工作台和公开接口一致，且价格、模型和能力状态不被描述为超出当前目录的保证
