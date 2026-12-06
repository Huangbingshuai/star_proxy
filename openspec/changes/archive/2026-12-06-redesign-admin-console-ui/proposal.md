# Proposal

## Why

当前控制台将角色导航、业务数据、操作表单与安全管理密集放在单一页面骨架中。已有改动主要调整了色彩、图标和局部状态，管理员与超级管理员各工作区仍沿用旧的信息层级和组件构成，未达到用户提出的“整个控制台完全重构”。

## What Changes

- 对 app/ 管理控制台进行结构级重做，覆盖共享外壳、登录与安全流程、普通管理员全部工作区、超级管理员全部工作区及其子组件。
- 重新组织角色分组导航、页面标题与操作工具栏、概览重点、数据筛选、列表、表单、空状态和对话框；每个工作区形成适合其任务的新布局，不以换色或换图标代替重构。
- 概览以服务请求链路作为视觉中心，节点只展示后端已有统计或明确标注的静态流程；参考 Landing Page Animation 的留白、柔光渐变、细连线、错峰和弹簧手感，不照搬原作文案、品牌或布局。
- 使用 SpaceDesign 指定的 MingCute Line/Fill 图标系统承载导航与关键状态图标；保留许可来源，不增加 UI 框架或图标依赖。
- 保留所有现有 API、认证、CSRF、角色授权、业务操作、加载/错误/空数据语义与敏感信息处理。

## Capabilities

### Modified Capabilities
- 管理员控制台：重新设计所有登录后工作区与共享导航、交互状态和响应式呈现。
- 超级管理员控制台：重新设计全部安全、账号、供应商、价目、监控、备份和审计工作区。

### Unchanged Boundaries
- 客户工具 user-portal、后端 API 契约、数据库、部署网关和业务安全策略不在本变更范围。
- 管理端仍通过同源 /api/internal/*、HttpOnly Session Cookie、CSRF 与现有再认证流程访问管理接口。

## Impact

- 主要实现区域：app/page.tsx、app/admin-sections.ts、app/admin-panel.tsx、app/globals.css，以及普通管理员和超级管理员面板组件与共享组件。
- 相关验证：tests/console.test.tsx、各面板测试、SSR 敏感信息检查及浏览器响应式验收。
- 开发沿用 React、TypeScript、Vinext/Vite 和现有 CSS 体系；不引入第二套 UI 框架。
