# Tasks

## 1. 数据模型与启用配置

- [x] 1.1 在 `backend/app/database.py` 添加 ToC 账户、会话、邮件令牌、钱包、账本、预占表及 Key 账户归属列，保证旧库升级和重复初始化幂等；新增 `backend/tests/test_toc_migrations.py` 覆盖旧数据保留、索引唯一性和重复初始化。
- [x] 1.2 在 `backend/app/config.py`、`backend/.env.example` 实现共享项目和独立事务邮件配置，并校验 ToC 项目存在、专用且未启用 B2B 月结；新增 `backend/tests/test_toc_config.py` 覆盖缺失配置、错误项目和 Secret 脱敏，同时更新 `backend/DEPLOYMENT.md` 的启用前置条件。

## 2. 邮箱账户和会话

- [x] 2.1 实现注册、验证邮件、登录、限速、密码找回和单次令牌消费；使用 Mock SMTP，新增 `backend/tests/test_toc_auth.py` 覆盖重复邮箱不可枚举、令牌过期/重放和邮件失败。
- [x] 2.2 实现独立客户 Session Cookie、会话过期/撤销、CSRF 和 `/api/customer/*` 鉴权；新增 `backend/tests/test_toc_sessions.py` 覆盖 CSRF、会话撤销及客户 Cookie 不能访问管理员或 `/v1/*`。
- [x] 2.3 在超级管理员接口与控制台加入 ToC 账户查询和停用，停用时撤销会话及业务 Key 并保留历史；覆盖角色拒绝、密码/TOTP 要求和审计的后端及 `tests/console.test.tsx` 用例。
- [x] 2.4 在 `backend/CLIENT_API.md` 记录 ToC 注册、会话、CSRF、错误响应和管理员/业务 Key 隔离规则，并用文档审阅确认路径与实现一致。

## 3. 多 API Key 和账户归属

- [x] 3.1 实现已验证账户创建多个 Key、服务端绑定共享项目和账户、仅创建响应显示完整密钥、列表脱敏及客户停用；新增 `backend/tests/test_toc_api_keys.py` 覆盖一次性展示、跨账户拒绝和 Key 历史保留。
- [x] 3.2 在业务 Key 鉴权中即时拒绝已停用账户或 Key，并保持无 `toc_account_id` 的 ToB Key 原行为；用 `backend/tests/test_toc_api_keys.py` 和 `backend/tests/test_api.py` 验证两条认证路径。
- [x] 3.3 更新 `backend/CLIENT_API.md` 中 Key 创建、鉴权头、一次性密钥展示和停用说明，并核对客户请求不能提交或覆盖 `projectName`。

## 4. 模型广场目录 API

- [x] 4.1 实现共享项目模型目录服务，从当前渠道可用性、能力目录和有效销售价生成脱敏 DTO；新增 `backend/tests/test_toc_model_catalog.py` 覆盖无渠道、未验证能力、缺价、内部路由字段过滤和账户间目录一致。
- [x] 4.2 实现客户会话保护的模型列表与详情接口，缺少计量价格或无法安全预占的模式不进入可调用目录；在 `backend/CLIENT_API.md` 记录字段、模型能力、价目单位及可调用限制，并用接口测试校验响应结构。

## 5. 账户钱包与管理员额度管理

- [x] 5.1 实现整数微元账户钱包、不可变账本和原子额度发放/调整服务，保证同一来源幂等且更正只追加反向记录；新增 `backend/tests/test_toc_wallet.py` 覆盖并发更新、余额边界和重复操作。
- [x] 5.2 实现普通管理员手动发放和更正额度的接口及控制台页面，要求当前密码、权限检查和审计；覆盖 `backend/tests/test_toc_wallet.py`、`backend/tests/test_billing.py` 与 `tests/console.test.tsx` 的角色、再认证和审计用例。
- [x] 5.3 实现客户自己的余额、预占与按日期/Key/模型过滤的用量查询；新增 `backend/tests/test_toc_wallet.py` 覆盖跨账户隔离、未知用量状态和停用 Key 历史，更新 `backend/CLIENT_API.md` 的响应及计量说明。

## 6. 预占、真实用量结算与恢复

- [x] 6.1 为拟向 ToC 开放的文本、图片和视频模式定义硬请求上限与有限最高费用估算；新增 `backend/tests/test_toc_wallet.py` 用不同输入边界证明超限、缺价和无法估算的请求在上游调用前被拒绝。
- [x] 6.2 将同步及流式模型请求接入原子预占、真实用量结算和失败释放；新增 MockTransport 用例覆盖成功结算、流式完成、明确未受理、客户端断开结果未知及重复回调不重复结算。
- [x] 6.3 将异步视频任务创建、查询、取消及后台恢复接入同一预占生命周期；在 `backend/tests/test_provider_relay.py` 或新增 ToC 专项测试覆盖成功用量、确认失败、未知结果保留预占、进程重启恢复和超上限异常冻结。
- [x] 6.4 更新 `backend/CLIENT_API.md` 中 ToC 余额不足、计量单位、待核对状态和不支持计费模式的客户响应，并检查 B2B 账单仍只按既有配置工作。

## 7. ToC 工作台前端

- [x] 7.1 创建独立 `toc-portal/` React、TypeScript、Vite 应用和同源 API 客户端，实现注册、邮件验证、登录、密码找回与会话失效流程；添加前端测试并编写 `toc-portal/README.md` 的本地启动说明。
- [x] 7.2 按 `ui-prototype.png` 实现默认首页模型广场，包括搜索、模态筛选、模型详情、能力限制、运行时价目及占位 Key 示例；测试模型目录加载、筛选、无数据和错误状态，确保不硬编码原型中的模型数或余额。
- [x] 7.3 实现多 Key 管理、完整密钥一次性展示、余额/预占和用量历史页面；测试复制后隐藏、跨页面状态、加载/空/错误/停用状态及账户数据只来自当前会话。

## 8. 生产路由与文档

- [x] 8.1 在 `deploy/volcengine/compose.yaml` 和 HTTPS 网关配置中部署 ToC 静态前端，配置 `/workspace/` 与 `/api/customer/*` 同源路由；验证 Nginx 配置，并回归 `/health`、`/api/*`、`/api/internal/*`、`/v1/*`、控制台及支付回调路由。
- [x] 8.2 更新根 `README.md`、`backend/DEPLOYMENT.md`、`backend/.env.example`、`backend/CLIENT_API.md` 和 `toc-portal/README.md`，核对事务邮件、共享项目、月结关闭、启动及回滚说明与配置一致。

## 9. 跨层集成验收

- [ ] 9.1 执行后端完整测试、控制台 Vitest、ToC 前端 `npm test` 和 `npm run test:all`，修复回归并确认测试未连接真实火山、TOS、SMTP 或线上服务器。
- [x] 9.2 用模拟上游验证端到端模型广场目录、多个 Key 共用余额、真实成功用量结算、余额不足拒绝、角色隔离与部署路由；检查 `git diff --check` 及敏感信息扫描无凭证或真实 Key 泄漏。

## Workflow follow-up

- 用户审核模型广场原型与 OpenSpec 产物后，再执行 `/openspec-apply-change` 开始实现。
- 实现并验收完成后，按 OpenSpec 流程归档该 change。
