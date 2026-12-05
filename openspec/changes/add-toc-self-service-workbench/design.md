# Design

## Context

See `proposal.md` for the ToC scope and `specs/` for user-visible requirements. The backend already separates administrator Session authentication from customer Bearer API Key authentication, and model requests, real usage collection, model sale prices and project billing are implemented. The existing `user-portal/` is a separate API-Key-based tool. The production gateway routes the console and customer APIs on one origin. The database is SQLite and assumes one application instance.

ToC account credit is a separate accounting path from B2B monthly bills. The ToC shared project must have project-level monthly billing disabled to prevent charging the same model usage both to a customer wallet and a B2B invoice. The existing model usage record remains the source of actual provider usage; unknown measurements remain unknown.

## Goals / Non-Goals

**Goals:**

- Add customer identity and account-level wallet boundaries without using administrator sessions as customer sessions.
- Bind every ToC business Key to one configured platform project and its owning account while preserving existing ToB Key behavior.
- Make the model marketplace the workbench's default destination and derive its public catalog, supported modes and effective prices from the shared project.
- Safely reserve the highest bounded charge before forwarding each supported request and settle from actual successful usage.
- Keep the implementation on the repository's pinned FastAPI, React, TypeScript and Vite stack.

**Non-Goals:**

- Per-account project provisioning, user-controlled model permissions, customer-managed provider channels or an online playground.
- Online payment, top-up, credit card handling or changes to B2B monthly invoice behavior.
- Replacing the existing `user-portal/` API-Key login and media/video tools.
- Multi-instance SQLite support or cross-project routing for ToC.

## Decisions

### 隔离 ToC 身份、会话和事务邮件

- 在后端增加 ToC 账户、客户会话及一次性邮箱令牌数据；密码沿用现有安全哈希策略，邮箱令牌和会话凭证只保存不可逆摘要。登录限速和验证/找回令牌单次消费由服务端执行。
- 工作台 API 使用 `/api/customer/*`；工作台静态入口使用 `/workspace/`。Cookie 与管理员 Cookie 使用不同名称和服务端存储，采用 `Secure`、`HttpOnly`、`SameSite=Lax`、`Path=/`，并在生产 HTTPS 环境配置；所有已登录写请求还需校验会话绑定 CSRF Token 和请求来源。浏览器只在内存中保留 CSRF Token。
- 邮箱验证和密码找回使用独立事务邮件配置、队列及发送器。不得复用磁盘告警邮件队列或把账户安全邮件并入磁盘告警用途。新增 Secret 使用受保护配置类型，不进入响应或日志。
- 客户账户停用属于账户与安全管理，由超级管理员操作；免费余额发放和账务调整属于日常业务，由普通管理员操作，必须验证当前密码并写入审计。客户身份既不授予管理员接口权限，也不替代业务 Key。

**考虑过的方案：**复用管理员认证和其 Cookie 会减少代码，但会混淆两类用户的会话与权限边界，因此采用独立客户身份数据和认证路由，并复用已验证的密码哈希、限速和 CSRF 实现模式。

### 在现有业务 Key 上增加账户归属，固定绑定一个 ToC 项目

- 新增 nullable 的 `toc_account_id` 到业务 Key 记录，仅 ToC 创建的 Key 填写该字段；历史 ToB Key 保持 `NULL`，不做猜测式回填。
- 新增 `TOC_SHARED_PROJECT_NAME` 配置，指向已有且已验证的本地项目记录。工作台启动就绪检查确认项目存在、是平台指定 ToC 项目、项目月结费率关闭且模型渠道组就绪；配置缺失或不一致时，ToC 创建 Key、目录和模型调用均失败关闭。不会在首次用户注册时自动创建火山项目。
- ToC Key 创建沿用现有业务 Key 哈希和 Bearer 鉴权实现，由服务器固定写入共享项目名及所属账户。客户不能提交 `projectName`。所有 Key 管理、停用、用量和账本查询均按会话账户过滤。停用账户或 Key 时立即撤销后续业务鉴权，但保留历史关联。
- 现有 `/v1/*` 仍只解析 `Authorization: Bearer vap_live_*`。ToC 会话 Cookie 仅访问 `/api/customer/*`，不会被模型或素材接口当作业务凭证。

**考虑过的方案：**为每个 ToC 账户创建本地或火山项目，会增加资源、权限及配置面；用户已选择共用一个火山项目，因此使用一个平台托管项目，并以账户归属列隔离客户 Key 与用量。

### 由共享项目生成模型广场目录

- 增加仅使用客户会话认证的模型目录 API。后端按 `TOC_SHARED_PROJECT_NAME` 读取当前模型渠道组、可用模型能力和共享项目生效中的销售价，生成不含供应商、渠道、内部 Base URL、权重或上游真实模型 ID 的公开 DTO。
- 只公开有可用渠道、有已确认接口能力、能按当前 ToC 价目计费且可计算有限最高费用的模型和调用模式。模型权限是平台统一控制的；账户之间目录一致。价格或能力缺失时隐藏相应模型/模式并在管理侧留待配置，不把缺价解释为免费。
- `toc-portal/` 使用 React、TypeScript 和 Vite，默认进入模型广场；提供搜索、模态筛选、详情、限制说明、当前价目和示例代码。示例只使用公开模型 ID、公开业务 API 地址和 `<YOUR_API_KEY>`。Key、账户余额、用量历史由独立工作台页面提供。
- `ui-prototype.png` 是界面方向样稿。图中的“18 个模型”和 `¥168.40` 只是视觉占位，成品必须使用目录和余额接口的运行时数据；模型卡片名称只在后端当前目录确认可用时显示。

**考虑过的方案：**直接在浏览器调用 `/v1/models` 和 `/v1/pricing` 会要求已经持有业务 Key，并可能暴露客户调用凭证；因此由同源工作台 API 使用服务端配置读取共享项目，再返回经过字段筛选的目录。

### 建立独立的账户余额、预占和结算账本

- 新增账户钱包余额、不可变账本和用量预占记录。金额以整数微元存储、以 `Decimal` 计算；每个预占保存模型/计量项、有效售价快照、上限、业务 Key、真实用量记录来源和幂等来源键。账本关联既有真实用量记录，不复制或改写 `inference_usage`。
- 对每种对 ToC 开放的模型和接口，在转发前根据请求硬限制、计量单位和价目计算有限最高费用。文本请求须限制输入体积/消息数量及最大输出 Token；图片请求须限制张数和计费规格；视频请求须限制时长等计费参数。没有可验证上限的模型、模式或无有效价目的模型不开放给 ToC。限制必须与转发给上游的请求一致，避免客户端绕过预占上限。
- SQLite 的短写事务原子扣减账户可用额、增加预占额、写预占和唯一账本来源；事务提交后再调用上游，不在网络请求期间持有数据库写锁。相同账户的不同 Key 共用同一余额和预占总额。
- 上游成功且用量已知时按真实用量计算最终金额，消费预占并释放差额；确认未受理、失败或取消且没有成功用量时释放预占。结果可能已被上游受理但用量未确认时保留预占并进入待核对，不能推定为零。重放或重复后台回调由唯一来源键保证不重复扣款、释放或发放。
- 价格取请求受理时的有效售价快照，防止价目修改改变在途请求的费用。客户页面显示可用余额和预占金额；管理员更正使用新的反向或调整账本记录，保留原始记录。若上游用量异常超过已强制执行的请求上限，停止该账户的新调用并进入管理员核对，不能静默截断真实用量或将差额当作零。
- 对已支持的同步、流式和异步任务分别接入预占生命周期。服务重启后扫描未终结预占并恢复可查询任务；对结局未知的请求继续持有余额，直到完成核对或有确定未受理证据。

**考虑过的方案：**事后扣款无需预占，但多 Key 并发会允许账户花费超过免费余额；因此选用调用前原子预占。只冻结金额、不保存费率与用量来源会难以核对，因此将预占与当时的计费快照及真实用量来源关联。

### 前端和生产路由保持独立

- 新建独立 `toc-portal/`，沿用已有 React、TypeScript、Vite 和样式依赖，不改 `user-portal/` 的 API Key 登录、路由和功能。
- 生产 HTTPS 网关将 `/workspace/` 交给 ToC 静态前端，将 `/api/customer/*` 同源转发到后端；既有控制台、`/api/internal/*`、`/api/*`、`/v1/*` 及微信支付回调路由保持原契约。前端使用相对 API 地址，避免把客户会话发送到其他域名。
- 配置、根 README、`backend/CLIENT_API.md`、`backend/DEPLOYMENT.md` 和新前端 README 同步记录工作台路径、环境配置、鉴权分界、共用项目准备和余额结算语义。

**技术依据：**实现继续使用仓库锁定版本，不为本需求升级框架。会话 Cookie 使用 FastAPI 官方的响应 Cookie 支持；前端采用 React 官方推荐的 React + TypeScript 应用方式和 Vite 官方项目配置指南；会话与 Cookie 属性按 OWASP Session Management 指南设计：[FastAPI Response Cookies](https://fastapi.tiangolo.com/advanced/response-cookies/)、[React: Creating a React App](https://react.dev/learn/creating-a-react-app)、[Vite Guide](https://vite.dev/guide/)、[OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)。

### UI 原型

![ToC 模型广场原型](ui-prototype.png)

原型参考了 maxmodel.com 的模型发现和 API 接入思路，不复制其品牌元素；实际模型、价目、余额和统计数字均由后端数据驱动。

## Risks / Trade-offs

- [Risk] 一个共享火山项目会让 ToC 账户共同受项目层模型权限、上游稳定性和项目级限制影响。→ 将项目设为平台专用；只允许平台管理员控制模型渠道与权限；在工作台模型目录明确展示当前能力与限制。
- [Risk] 预占最高费用会暂时减少余额可用额；未知结果可能长时间保留预占。→ 向客户分开展示可用与预占金额，记录待核对原因，后台恢复扫描不得自动释放结果未知的预占。
- [Risk] 现有模型、模式与计量方式不一定都能在调用前计算有限费用上限。→ 按模型和接口模式逐项开放；缺价、无上限或无法验证的模式失败关闭，不影响现有 ToB 调用。
- [Risk] 新的注册邮件配置错误会阻断 ToC 注册或找回。→ 对 ToC 邮件配置做就绪检查和脱敏状态展示；邮件失败不创建已验证账户或暴露令牌；磁盘告警队列保持独立。
- [Risk] SQLite 只适合当前单实例模型；多个应用实例会破坏预占原子性假设。→ ToC 钱包继续遵循现有单实例 SQLite 约束，正式多实例部署前需迁移到支持行级事务的数据库并重新验证并发协议。

## Migration Plan

1. 增量添加 ToC 账户、会话、令牌、钱包、账本和预占表；为 Key 表添加可空账户归属列。迁移使用幂等建表和列检查，不回填或改写既有 ToB Key、项目、用量和账单。
2. 在部署前由平台管理员选定现有专用共享项目，确认模型组和当前售价，并关闭该项目的 B2B 月结计费；配置 `TOC_SHARED_PROJECT_NAME` 与单独事务邮件环境变量。缺少任何必需条件时 ToC 保持不可用。
3. 部署后端迁移、ToC API 和前端静态服务；通过 `/workspace/` 提供工作台并验证同源客户会话、API Key Bearer 隔离、共享余额并发预占和模型目录脱敏。
4. 回滚时关闭 ToC 路由/前端和注册入口，保留账户、Key、用量、账本及未结预占数据，不回滚或删除用户历史；在恢复功能前处理待核对预占。现有 ToB 项目和调用路径不变。
