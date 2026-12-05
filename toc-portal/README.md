# ToC 客户工作台

独立的客户自助工作台，默认进入模型广场。客户账户 Cookie 只访问同源 `/api/customer/*`；模型调用仍使用单独创建的 `vap_live_*` Bearer Key。完整 Key 只在创建响应后临时显示，不写入浏览器存储。

## 本地启动

需要 Node.js 20.19+ 或 22.12+。前端开发服务器监听 `127.0.0.1:3003`，并将 `/api/customer/*` 和 `/v1/*` 代理到本地 FastAPI `127.0.0.1:8000`。

1. 按根目录和 `backend/DEPLOYMENT.md` 说明启动后端，并配置有效的 ToC 共享项目、事务邮件和安全 Cookie 设置。
2. 安装并启动工作台：

   ```bash
   cd toc-portal
   npm ci
   npm run dev
   ```

3. 打开 <http://127.0.0.1:3003/>。本地若尚未配置可用共享项目，认证与模型目录接口会按后端就绪状态返回错误；前端不会绕过后端设置。

## 检查

```bash
npm test
```

该命令运行 ESLint、Vitest、TypeScript 检查和 Vite 生产构建。测试使用模拟响应，不调用真实火山服务、TOS、邮件服务器或线上接口。

## 生产路径

静态产物使用 `/workspace/` 作为 Vite base，由 `deploy/volcengine` 中的独立静态服务提供；API 继续同源经 HTTPS 网关转发。详细部署步骤、共享项目准备、邮件配置、月结关闭和回滚方式见根目录 `README.md` 与 `backend/DEPLOYMENT.md`。
