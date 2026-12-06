# Proposal

## Why

ToC 客户工作台目前只有一个 Vite/React 单页入口：客户登录后在同一工作台里查模型、管理 API Key、查看额度与用量、阅读接入示例。它缺少公开产品首页和独立文档页，登录与工作台页面也没有形成清楚的页面层级。此次重构把客户首次了解、接入和日常使用连成完整路径，同时保留现有业务流程。

## What Changes

- **BREAKING** 将 ToC 静态站的公开首页设为 /workspace/，将登录及工作台迁至 /workspace/app/，新增公开文档页 /workspace/docs/。邮箱验证和密码重置继续使用 /workspace/ 下的现有路径；管理控制台与站点根路径不在范围内。
- 新增产品介绍首页和 API 文档/调用示例页，按 SpaceDesign 的「weelinking模型中转站」重组页面层级和导航，不沿用其视觉风格。
- 彻底重建工作台页面组织与组件表达：登录、注册及找回密码、模型广场、模型详情、API Key、额度与用量、账号安全均保留原有操作。
- 以「Claude 暖陶纸感官网」为视觉基准，采用暖米纸底、陶土红主色、衬线展示标题和 MingCute 圆润双态图标；为首页加入克制的柔和渐变与弹簧式过渡，并支持减少动态效果设置。
- 按 humanizer-zh 重写全部面向客户的页面文案，保留可验证的产品事实，删去无助于操作的眉题和细小说明，不新增未经证实的数字、客户评价或供应商承诺。
- 对当前目录中能够明确对应的模型，优先使用供应商官方品牌图标；没有可核实的官方资源时才复用本地供应商品牌 SVG 并保留其许可与商标声明；未匹配的供应商使用 MingCute 模态图标。纳入 ip-as-logo 的 3 个角色方向与 6 个独立候选，最终标识由用户选择后再接入。
- API 契约、认证方式和业务规则不变：账户仍用同源 Cookie/CSRF；模型接口仍只接受 vap_live_* Bearer Key；完整 Key 仍只显示一次；余额、预占、真实用量和停用 Key 历史照旧。

## Capabilities

### New Capabilities

- toc-product-site：公开产品首页、进入工作台和访问文档的路径。
- toc-developer-docs：公开接入文档、调用示例和安全说明。

### Modified Capabilities

- toc-model-marketplace：为模型广场增加独立模型详情页的导航与返回路径，继续展示相同的已开放模型、能力、价格和安全示例。

## Impact

- 主要代码范围：toc-portal/src/App.tsx、toc-portal/src/styles.css、toc-portal/index.html、toc-portal/src/App.test.tsx，以及新增的公开首页、文档、模型详情和图标组件/资源。
- 同步更新 toc-portal/README.md 和根 README.md 的公开、登录、文档入口说明。
- 后端 API 与数据库不变；Vite 继续使用当前 /workspace/ 生产 base，客户 API 仍通过现有同源路径调用。生产静态路由和邮件验证/重置链接需针对新入口做回归检查。
- 实施时使用独立工作树和 codex/redesign-toc-workbench 分支，保留当前工作区中与管理控制台相关的未提交改动。
