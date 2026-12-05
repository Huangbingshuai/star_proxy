# 公网 API 服务器部署

此目录是一个可独立部署的 FastAPI 服务，不依赖内部控制台的运行进程。

## 1. 配置

复制 `.env.example` 为 `.env`，至少填写：

- `VOLCENGINE_ACCESS_KEY`、`VOLCENGINE_SECRET_KEY`
- `TOS_BUCKET`、`TOS_PUBLIC_BASE_URL`（需要文件中转时）
- `ADMIN_COOKIE_SECURE=true`
- `CORS_ORIGINS=https://你的用户门户域名`

### ToC 自助工作台前置条件

ToC 需要额外设置 `TOC_SHARED_PROJECT_NAME`、`TOC_PUBLIC_BASE_URL` 和独立的 `TOC_EMAIL_SMTP_*`/`TOC_EMAIL_FROM` 事务邮件参数。工作台通过 `/workspace/` 发布；生产环境 `TOC_COOKIE_SECURE=true` 且公网地址必须使用 HTTPS。不要把事务邮件授权码写入仓库或前端环境变量。

`TOC_SHARED_PROJECT_NAME` 必须指向已在本地控制台创建并验证过的**平台专用项目**。该项目不得关联任何 ToB API Key，也不得在当前或未来账期启用 B2B 月结，否则 ToC 启动就绪检查会关闭工作台；已有 ToB 项目和调用不受影响。平台管理员仍通过现有项目模型渠道组统一控制 ToC 可用模型。

ToC 邮件用于邮箱验证和密码找回，配置与磁盘告警发件账号、收件人及其加密密钥相互独立。邮件未配置、共享项目不存在、项目仍有 ToB Key 或月结启用时，ToC 注册与调用保持不可用；不会自动创建火山项目。管理员在控制台手动发放账户免费余额，不配置在线充值。

多供应商模型中转始终开启，旧配置 `MULTI_PROVIDER_ENABLED` 不再控制功能。升级后，原先依靠该开关关闭中转的环境中，已启用且有可用渠道的项目模型将可由有效业务 Key 调用；升级前应检查项目权限。回滚到旧版本前需重新核对旧开关及模型访问状态。如果没有通过部署 Secret 提供 `PROVIDER_CREDENTIAL_ENCRYPTION_KEY`，服务会在 SQLite 同目录自动生成 `provider_credentials.key` 并在后续启动时自动加载。该密钥不得复用 `ADMIN_TOTP_ENCRYPTION_KEY`，不得写入仓库、镜像或日志。生产环境仍推荐使用部署 Secret；使用自动密钥文件时必须确认数据库目录位于持久卷。SQLite 备份只包含供应商凭证密文，不包含主密钥；灾备时必须分开保管并同时恢复，否则已有渠道凭证无法解密。

新增静态服务 `toc-workspace` 发布 `toc-portal/` 的生产构建。HTTPS 网关将 `/workspace/` 转发到该服务，将 `/api/customer/*` 同源转发到 API 并强制禁止缓存；管理员接口、业务 API、控制台根路径和微信支付回调仍走各自原路由。Compose 启动顺序会等待该静态服务启动后再启动 `api-gateway`。ToC 浏览器会话不承担模型鉴权，客户模型请求仍使用独立业务 Key。

供应商渠道的 QPS/并发上限按渠道凭证跨模型和同项目有效业务 Key 共享。容量状态仅由当前 API 进程维护，不持久化；生产部署必须使用单个 API 副本和单个 Uvicorn worker。若所有健康且兼容渠道满载，客户请求收到本地 `429 provider_channel_capacity_limited` 和 `Retry-After`；管理字段、权限与降低上限后的行为见[供应商渠道容量管理](ADMIN_PROVIDER_CHANNELS.md)。

生产环境保持 `ENABLE_API_DOCS=false`。所有火山凭证只存在此服务器的环境变量中。管理员不再使用共享万能令牌，环境中不应继续配置 `CONSOLE_ADMIN_TOKEN`。

数据库初始化后，通过服务器终端创建首位超级管理员：

```bash
docker compose exec api-server python -m app.admin_cli create \
  --username admin --display-name "系统管理员"
```

命令生成高强度一次性初始密码并仅显示一次。首次登录必须修改密码并绑定 TOTP；恢复码只显示一次。系统只允许一个由 CLI 初始化的 `super_admin`，且该账号只能管理账号、安全告警、会话和备份，不能访问项目、API Key、额度等业务功能。后续账号由超级管理员创建并固定为普通 `admin`，日常业务必须使用普通管理员账号。

生产环境先生成并持久化 TOTP 加密主密钥：

```bash
docker compose run --rm api-server python -m app.admin_cli generate-totp-key
```

把输出保存为受保护的 `ADMIN_TOTP_ENCRYPTION_KEY`，不要写入仓库或日志。若不显式配置，程序会在 SQLite 同目录生成 `admin_totp.key`，该文件必须与数据库分别保管并一同纳入灾备。超级管理员密码遗失时执行 `reset-password`；TOTP 设备与恢复码均遗失时执行：

```bash
docker compose exec api-server python -m app.admin_cli reset-totp --username admin
```

两种恢复操作都会撤销该超级管理员的全部旧会话，下一次登录必须重新完成安全设置。

超级管理员可在“安全管理 → TOTP验证器”切换本人账号的免TOTP登录策略，默认关闭。GET/PUT `/api/internal/admin/security/login-policy` 只接受超级管理员Session，写入仍校验CSRF、当前密码和新TOTP验证码；不能替其他账号设置。开启后密码登录不会被标记为已完成MFA，敏感操作原有再认证要求不变。修改会撤销其他会话并记录安全审计，保留当前已重新验证的会话。CLI `reset-totp` 同时关闭此策略。

该策略只通过数据库保存，不增加环境变量。启动时为 `admin_users` 幂等增加 `login_totp_bypass` 字段，默认0，存量和新账号均不会自动开启；重新初始化不覆盖已保存选择。部署前按原流程备份数据库与TOTP密钥，验证旧账号仍要求TOTP，再由管理员自行选择是否开启；不涉及客户API或邮件配置迁移。

已有有效登录会话时，不需要服务器操作：在控制台“安全管理 → TOTP验证器”中输入当前密码，扫描 10 分钟有效的新二维码并输入新验证码即可完成换绑，无需旧验证器验证码。确认前旧密钥不变；确认后系统废弃旧恢复码、撤销其他会话并一次性生成新恢复码。修改密码也只需校验当前密码，成功后全部登录会话失效。无法登录且设备和恢复码均遗失时仍使用上述 CLI 应急恢复。

## 2. 启动

```bash
docker compose up -d --build
```

该命令会一并构建并启动 `toc-workspace`。发布前确认 Compose 中 API 的 `env_file`、持久卷、HTTPS 证书挂载和 `PUBLIC_BASE_URL` 已按目标服务器设置；不要把生产环境文件复制进仓库。仅更新工作台静态资源时，可在服务器从目标版本构建并重建 `toc-workspace`，再更新 `api-gateway` 使新路由生效。发布后检查 `/workspace/` 能加载模型广场、`/health` 返回成功，以及客户接口返回 `Cache-Control: no-store`。

健康检查：

```bash
curl https://api.example.com/health
```

## 3. 对外暴露

使用 Nginx、Caddy 或云负载均衡器终止 HTTPS，再转发到容器的 `8000` 端口。用户业务接口为 `/api/asset-*`、`/api/asset-group/*`、`/v1/*` 和 Seedance 的 `/api/v3/contents/generations/tasks*`。ToC 工作台通过 `/workspace/` 同源发布，其邮箱、模型目录、Key、钱包和用量会话接口位于 `/api/customer/*`；客户模型调用仍走原业务 API。

`/api/internal/*` 使用服务端 Session、`HttpOnly` Cookie 和 CSRF 校验。控制台必须通过 HTTPS 提供，并把 `/api/internal/*` 同源反向代理到 API 容器；当前火山部署由 `https://api.richbest.cn/` 同时提供控制台页面和客户 `/api/*`，管理 Cookie 仅作用于 `/api/internal`。

仓库内的火山部署配置遵循以下边界：

- `edge` 是控制台的同源代理，并对所有管理响应强制 `Cache-Control: no-store`；
- `api.richbest.cn` 的 `/api/internal/*` 仅接受管理员 Session 和 CSRF，响应强制禁止缓存；
- IP 地址只记录到登录、会话和审计信息，不用于登录限制、白名单或账号权限判断；
- Cookie 的 `Secure` 属性在生产必须开启。本地纯 HTTP 验收时才临时设置 `ADMIN_COOKIE_SECURE=false`。
- `toc-workspace` 只提供静态资源，不保存账户或 API Key。`/api/customer/*` 的客户 Session Cookie 与 `/api/internal/*` 管理员 Cookie 相互隔离，工作台前端不会把完整业务 Key 写入浏览器持久存储。

### ToC 发布与回滚

- 发布前完成 ToC 共享项目、销售价、项目渠道和独立事务邮件配置检查，并确认共享项目没有 ToB API Key、没有启用 B2B 月结。生产启用 `TOC_COOKIE_SECURE=true`，`TOC_PUBLIC_BASE_URL` 必须是工作台实际访问的 HTTPS 根地址。
- 使用 `docker compose up -d --build` 构建发布。验证 `/workspace/`、注册/登录页面静态资源、`/api/customer/*` 的同源路由及 no-store 响应头，并回归健康检查、控制台、`/api/*`、`/api/internal/*`、`/v1/*` 和微信支付回调代理。
- 若工作台静态页面发布异常，恢复上一版 `toc-workspace` 镜像并重建/重载网关；若需要关闭 ToC，可清空 `TOC_SHARED_PROJECT_NAME` 或撤销事务邮件配置后重启 API，使 ToC 就绪检查关闭功能。两种方式都保留 SQLite 中的 ToC 账户、Key、钱包及历史，不要手工删除迁移表或回滚数据库；ToB 项目和业务 Key 不受影响。

## 4. 持久化与扩容

默认数据库为挂载在 `/app/data` 的 SQLite，适合单实例部署。不能让多个容器共享同一个 SQLite 文件；需要多实例高可用时，应先把 API Key、项目和日志存储迁移到 PostgreSQL 等共享数据库。

### 模型 QPS 限流

模型 QPS 限流随 SQLite 幂等迁移创建配置和分钟聚合表，默认开启，不新增环境变量。上线前应根据近期开销日志评估各项目/Key 的模型调用峰值并告知客户：旧日志粒度不足以精确还原每秒 QPS，因此不能保证完整预测默认限流影响。基础默认值为文本/向量 5 QPS、快速变体 10、图片/语音 2、视频创建 1、异步查询 5、任务取消 2；普通管理员可在控制台按 Key 调整，最大值分别为 50、20、10、20、20 QPS（详见客户文档）。

限流桶使用 API 进程内存，生产必须保持一个 API 实例、一个工作进程；禁止用多个 Uvicorn worker 分摊同一业务流量。进程重启会清空瞬时桶并从满桶启动，短时间内可能接受一个桶容量的突发请求。监控后台每分钟批量落库、保留 30 天；尚未落库的当前分钟在进程异常退出时会丢失，队列溢出或持久化异常会显示监控不完整，但不阻断客户请求。

默认开启会对存量客户生效。发布前应结合日志、渠道容量及客户峰值确认默认值，必要时预先配置 Key 覆盖。若观察到业务影响，普通管理员可在控制台关闭“模型限流”总开关，立即停止本地 QPS 拦截；项目模型权限、原 QPM/并发额度和账单流程不变。优先通过此开关回滚功能，保留新增配置和监控数据；若需回滚应用镜像，新表为追加式迁移，不要手工删除业务数据库中的限流数据。

#### 上线前影响核对清单

- 核对 `/opt/avatar-proxy` 当前只运行一个 API 容器。仓库 Compose 仅定义一个 `api` 服务；后端镜像默认启动单个 Uvicorn worker，没有 `--workers` 参数。不要在本次发布中增加副本或 worker。
- 用近 30 天调用日志按项目、Key、公开模型和操作检查峰值、突发和失败重试；旧日志不一定保留足够精度，无法还原时标记为未知并联系高流量客户确认，不把未知当作安全余量。
- 将各 Key 默认 QPS 与供应商账号级限制、现有渠道权重和熔断策略一起核对。权重只影响渠道选择，不扩大上游账号容量；必要时先给特定 Key 配置不超过硬上限的覆盖值。
- 备份持久卷中的 SQLite 数据库，确认限流配置表和指标表迁移后仍在同一持久卷；保存当前 API/控制台镜像版本和可用的应用回滚步骤。
- 发布后检查本地限流 429、上游 429、监控完整性和刷新时间。若客户请求受影响，普通管理员先关闭总开关；保留配置和历史聚合，不用删除数据库表的方式回滚。

业务接口会按可识别的业务 API Key 写入脱敏调用明细。完整 JSON 请求与 JSON/SSE 返回文本固定滚动保留近 30 天，过期明细清理后累计请求和累计异常计数仍保留；控制台可按已选 Key 流式导出保留窗口内的 CSV。日志不保存鉴权头、完整 Key、供应商凭证、Cookie、签名、幂等键原文、文件正文、Data URI、Base64 或媒体二进制，这些内容仅记录脱敏标记或体积元数据。`/v1/media/{token}` 路由在 API 调用日志和 Nginx access log 中关闭记录，因为短链本身是临时读取凭证。上线前应根据实际请求量评估 SQLite 持久卷增长，并将数据库备份和日志导出文件视为包含客户业务内容的敏感数据。

默认每 24 小时通过 SQLite 在线备份 API 生成一份一致性数据库快照和一份管理员审计 JSONL，并在落盘前执行 `PRAGMA integrity_check`，保留最近 30 组。使用 `ADMIN_BACKUP_INTERVAL_SECONDS`、`ADMIN_BACKUP_RETENTION` 和 `ADMIN_BACKUP_DIRECTORY` 调整策略。备份目录必须位于持久卷，并同步到独立磁盘或对象存储；同机备份不能替代异地灾备。控制台中的“立即备份”同样要求超级管理员再次输入当前密码。

恢复演练至少验证：数据库快照完整性、审计 JSONL 可读、显式 `ADMIN_TOTP_ENCRYPTION_KEY` 或 `admin_totp.key` 可用，以及超级管理员能够用 TOTP 登录。不要只恢复数据库而遗漏 TOTP 加密主密钥。

控制台支持恢复服务器自动生成的数据库快照，但不支持上传外部数据库。操作路径为“备份与恢复 → SQLite与审计自动备份”：先校验目标备份，再输入当前超级管理员密码、新一组 TOTP 和确认短语。服务会进入维护状态并排空在途请求，先生成当前数据库回滚快照，再使用 SQLite Backup API 覆盖并执行迁移、`PRAGMA integrity_check` 和 TOTP 密钥解密校验；失败时自动恢复回滚快照。成功或失败均写入恢复记录、审计和 Critical 安全告警，成功后撤销全部管理员 Session。

该在线恢复流程仅保证单进程、单实例部署。多实例环境必须在负载均衡层停止流量并确保所有实例停写后再恢复。备份文件和 `admin_totp.key` 必须来自同一套环境；恢复会同时恢复项目、API Key、管理员账号与密码等全库状态，恢复后要使用备份时间点有效的凭证登录。

## 5. 控制台连接

磁盘告警的邮件参数由超级管理员在监控面板中设置，无需重启。邮件配置整体加密保存在 `system_monitor_email_settings`，加密主密钥位于数据库同目录的 `smtp_settings.key`，需与TOTP和供应商密钥分别保管、单独备份。数据库快照仅包含邮件密文，不包含主密钥；恢复时必须保留同环境的密钥文件。

邮件配置v2支持10套发件账号、一个活动发件账号及最多50个混合服务收件人。QQ、163、126、Yeah预设参数由后端匹配，客户端不能覆盖预设服务器、端口或登录账号；企业邮箱继续使用自定义SMTP。旧单账号密文在读取时兼容转换，首次保存写入v2密文，不增加数据库表或重新生成密钥；旧配置及授权码保留。新面板需要同时发布新版API，不能只更新前端。旧版单账号写接口继续兼容并保留其他账号，但v2保存后不应回滚至不认识v2密文的旧镜像；需回滚时先安全备份当前配置并制定单账号恢复方案，不得直接覆盖线上数据库。

内部接口仍为 `PUT /api/internal/admin/system-monitor/email/settings`，新请求包含 `enabled`、`accounts[]`（`id/provider/fromEmail/password`，自定义账号另含SMTP参数）、`activeAccountId`、`recipients[]` 和 `currentPassword`。编辑账号按其原ID保留授权码，新增或更换身份不能复用其他账号的密钥。所有写入、账号切换和测试均保留超级管理员、CSRF及当前密码校验；客户素材、模型API与用户门户不使用这些内部接口，不需要修改客户API文档。

邮箱绑定可选。多账号接口允许 `accounts: []`、`activeAccountId: null` 或 `recipients: []` 保存未绑定状态，缺少发件账号或收件人时自动保存为 `enabled: false`，不修改磁盘监控开关。删除全部发件账号后密文配置仍保留为空的面板文档，重启不会重新导入旧SMTP环境变量。重新绑定后需主动启用通知；未绑定时测试邮件返回 `409 alert_email_not_configured`。如仍有账号却选择无效的活动账号，或提供无效邮箱/授权码，继续拒绝写入。此变更不需要迁移或修改服务器环境文件。

旧SMTP环境变量会在首次启动时幂等导入，但不会覆盖已保存的面板配置。升级时先备份数据库、密钥和旧环境文件，再通过 `python -m scripts.migrate_monitor_email --env-file <服务端环境文件> --remove-legacy` 验证导入并移除旧邮件变量，随后重新创建API容器以清除进程内旧变量。该命令不发送邮件、不输出配置值；面板的测试邮件按钮才会发送真实邮件。

内部控制台与用户门户分别构建和发布。控制台构建变量仍可设置为客户业务 API 的公开地址：

```dotenv
NEXT_PUBLIC_API_BASE_URL=https://api.example.com
```

该变量仅供视频调试与接入示例使用。管理员登录和管理请求固定访问同源 `/api/internal/*`，由控制台网关转发。

用户门户构建变量设置为：

```dotenv
VITE_API_BASE_URL=https://api.example.com
```

API 服务同时设置：

```dotenv
CORS_ORIGINS=https://video.example.com
```

同源控制台请求不依赖 CORS。只有确实跨域访问业务 API 的浏览器前端需要加入 `CORS_ORIGINS`。

## 6. 数据库升级和回滚准备

升级前停止写入并备份 SQLite 文件，随后执行完整性检查：

```bash
cp /opt/avatar-proxy/data/avatar_proxy.db \
  /opt/avatar-proxy/backups/avatar_proxy-before-admin-auth.db
sqlite3 /opt/avatar-proxy/backups/avatar_proxy-before-admin-auth.db 'PRAGMA integrity_check;'
```

应用启动会幂等创建管理员账号、TOTP、恢复码、会话、安全告警、备份状态和审计所需表，不会自动生成管理员，也不会把旧共享令牌转换为账号。创建首位 `super_admin`，完成首次改密与 TOTP 绑定，再由它创建普通管理员；使用普通管理员验证原有项目/API Key 数据后，再移除旧环境变量。此次本地验收阶段不执行线上升级。

启动时还会幂等写入内置官方价目，各由一条 `app_migrations` 记录控制，只执行一次：

- `official-volcengine-rates-2026-09-04`：国内火山官方价目，生效账期 `2026-09`。
- `official-byteplus-rates-2026-10-14`：海外 BytePlus 官方美元公示价按冻结汇率 `1 USD = 6.705025 CNY` 折算后写入，生效账期 `2026-10`，不叠加加价。
- `official-modeltop-rates-2026-10-15`：ModelTop市场美元公示价按冻结汇率 `1 USD = 6.706494 CNY` 折算，生效账期 `2026-10`，55条规则使用 `modeltop:` 计价维度隔离，保留已有原厂与其他渠道价格。

ModelTop升级会幂等重建 `provider_channels` 的供应商CHECK约束，保留渠道及其凭证、绑定和任务外键；新增6条不重复模型目录行，不创建任何项目渠道或模型绑定。升级前必须保存一致性SQLite备份、独立加密密钥和原镜像，并在隔离的数据库副本上执行迁移与外键检查。本地供应商Key、项目绑定与测试数据库不得上传生产。

价目写入只新增 `billing_model_rates` 行，不改写、不删除既有行；某个别名不在 `model_catalog` 时会被跳过而不是报错。模型目录写入在价目写入之前完成，因此同一次启动内新增的模型和对应价目都会就位。汇率与官方价是代码中的常量，调整它们需要同时提升价目版本号，否则已升级过的库不会再次写入；超级管理员仍可在控制台按账期覆盖单价。

完成 HTTPS 和同源代理配置后，从仓库根目录执行安全冒烟：

```bash
python deploy/volcengine/verify_admin_auth.py \
  --base-url https://console.example.com --username admin --expect-no-store
```

密码由终端安全提示读取。脚本只登录并退出当前会话，不改动任何业务数据。

## 7. 模型长请求与发布排空

模型接口独立于 `UPSTREAM_TIMEOUT_SECONDS`（仍用于普通查询/轮询）。新增非敏感设置：

| 配置 | 默认 | 范围/作用 |
|---|---|---|
| `MODEL_CONNECT_TIMEOUT_SECONDS` | 10 | >0～60秒，建立供应商连接 |
| `MODEL_GENERATION_TIMEOUT_SECONDS` | 1800 | >0～3600秒，同步图片、非流式文本/音频及视频提交的读等待 |
| `MODEL_STREAM_IDLE_TIMEOUT_SECONDS` | 300 | >0～3600秒，流式响应连续无数据等待 |
| `MODEL_WRITE_TIMEOUT_SECONDS` | 120 | >0～300秒，向供应商发送请求数据 |
| `MODEL_IMAGE_MAX_INFLIGHT` | 16 | 1～128，单实例后台生图上限 |
| `MODEL_CHANNEL_FAILURE_THRESHOLD` | 3 | 1～100，项目模型渠道连续故障熔断阈值 |
| `MODEL_CHANNEL_COOLDOWN_SECONDS` | 60 | 1～86400 秒，渠道熔断冷却时间 |

HTTPX 的读取超时是两次接收数据之间的等待，不是整个请求的总秒数（[官方说明](https://www.python-httpx.org/advanced/timeouts/)）。不要简单把所有超时都关闭；保持短连接超时、较长生成读等待和有界后台并发。`httpx` 不自动重试，两个网关模型路由显式 `proxy_next_upstream off`。

HTTPS模板和8080入口的 `/v1/*` 及视频创建读等待为3660秒，超过允许的最大后端读等待。生图精确匹配路由额外设置 `proxy_ignore_client_abort on`；支付回调、管理员会话、健康检查和素材接口的超时与安全配置保持不变。客户的SDK、外层CDN/负载均衡也必须匹配，否则仍会先断线。

发布API前停止接收新生成请求，等当前请求与后台生图排空，再替换进程；不能把前端断线当作上游取消。正常客户端断开不会取消已提交生图；服务退出则中止后台等待并标记结果未知。单实例启动时幂等标记遗留生图、写入未知用量，但绝不重新提交。恢复后应凭任务和供应商记录人工核对，不能清空幂等记录再试；未知用量不应确认为免费账单。

本地回归仅使用临时SQLite、MockTransport和网关配置检查，不需要真实供应商调用，也不会产生生成费用。

## 8. 控制台初次加载与大日志表

2026-10-21的只读定位发现：概览最近请求查询被SQLite选到以`log_type`开头的过滤索引，随后对大量日志排序再取8条。生产数据上该查询超过8秒仍未完成；项目列表本身约29毫秒，却被前端等待全部请求的逻辑一同拖延。

修复使最近请求查询显式使用倒序rowid扫描，保持HTTP/历史HTTP过滤、原有顺序、Key名称关联及最多8条的语义。同一生产数据上的只读候选查询约0.71毫秒；该数字是单次诊断结果，不是端到端延迟承诺。无需新增索引、迁移表或删除日志。

前端各区域独立应用响应，失败区域不丢弃已成功列表；初次统计用占位符，不再显示假0。会话清理或重新登录使旧加载批次失效，拒绝迟到响应回填；不使用浏览器持久化缓存，不取消Session/CSRF检查。

该修复需要发布API和控制台；仍按上一节排空API在途生成。数据库、邮箱配置及独立密钥保持原样，不为此次发布执行邮箱迁移。回滚仅恢复旧应用镜像，不能覆盖持续写入的生产数据库。验证时检查查询计划没有大范围排序，并分别测量项目、Key和概览响应，不应把一次SQL耗时当作浏览器整页耗时。
