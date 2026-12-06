import { lazy, Suspense, useEffect, useState } from "react";

import {
  type CustomerAccount,
  type WalletSnapshot,
  clearCustomerSessionState,
  customerApi,
  setCustomerCsrfToken,
} from "./api";
import type { AuthView, CustomerSession } from "./auth-page";
import { DeveloperDocsPage } from "./developer-docs-page";
import { LandingPage } from "./landing-page";
import { MarketplacePage } from "./marketplace-page";
import { ModelDetailPage } from "./model-detail-page";
import { Brand } from "./portal-brand";
import { BarChart3, BarChart3Filled, Code2, Code2Filled, KeyRound, KeyRoundFilled, LoaderCircle, Menu, ShieldCheck, ShieldCheckFilled, Sparkles, SparklesFilled, Wallet, type MingCuteIcon } from "./icons";
import { friendlyError } from "./portal-utils";
import { KeysPage, QuickstartPage, SecurityPage, UsagePage } from "./workspace-pages";

type WorkspaceView = "marketplace" | "keys" | "usage" | "quickstart" | "security";
type PortalRoute =
  | { kind: "home" | "docs" | "app" | "verify-email" | "reset-password" | "not-found" }
  | { kind: "model-detail"; modelId: string };

const AuthPanel = lazy(async () => {
  const module = await import("./auth-page");
  return { default: module.AuthPanel };
});

function resolvePortalRoute(pathname: string): PortalRoute {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  if (path === "/workspace" || path === "/") return { kind: "home" };
  if (path === "/workspace/docs") return { kind: "docs" };
  if (path === "/workspace/app") return { kind: "app" };
  if (path === "/workspace/verify-email") return { kind: "verify-email" };
  if (path === "/workspace/reset-password") return { kind: "reset-password" };
  const detailMatch = path.match(/^\/workspace\/app\/models\/([^/]+)$/);
  if (detailMatch) {
    try {
      return { kind: "model-detail", modelId: decodeURIComponent(detailMatch[1]) };
    } catch {
      return { kind: "not-found" };
    }
  }
  return { kind: "not-found" };
}

function Sidebar({ active, onChange, mobileNav }: { active: WorkspaceView; onChange: (view: WorkspaceView) => void; mobileNav: boolean }) {
  const nav: Array<{ key: WorkspaceView; label: string; icon: MingCuteIcon; activeIcon: MingCuteIcon }> = [
    { key: "marketplace", label: "模型广场", icon: Sparkles, activeIcon: SparklesFilled },
    { key: "keys", label: "API Keys", icon: KeyRound, activeIcon: KeyRoundFilled },
    { key: "usage", label: "额度与用量", icon: BarChart3, activeIcon: BarChart3Filled },
    { key: "quickstart", label: "快速接入", icon: Code2, activeIcon: Code2Filled },
    { key: "security", label: "账号安全", icon: ShieldCheck, activeIcon: ShieldCheckFilled },
  ];
  return (
      <nav className={`workspaceNav ${mobileNav ? "mobileOpen" : ""}`} aria-label="工作台导航">
        {nav.map((item) => {
          const Icon = active === item.key ? item.activeIcon : item.icon;
          return <button key={item.key} className={`navItem ${active === item.key ? "active" : ""}`} aria-current={active === item.key ? "page" : undefined} onClick={() => onChange(item.key)}><Icon size={18} strokeWidth={2.1} /><span>{item.label}</span></button>;
        })}
      </nav>
  );
}

function AppHeader({
  account,
  availableYuan,
  loadingBalance,
  onCreateKey,
  onShowWallet,
  onShowSecurity,
}: {
  account: CustomerAccount;
  availableYuan: string | null;
  loadingBalance: boolean;
  onCreateKey: () => void;
  onShowWallet: () => void;
  onShowSecurity: () => void;
}) {
  return (
      <div className="headerActions">
        <button className="balancePill" onClick={onShowWallet}>
          <Wallet size={16} /><span>可用额度</span><strong>{availableYuan ? `¥${availableYuan}` : loadingBalance ? "读取中" : "查看"}</strong>
        </button>
        <button className="button primary createKeyTop" onClick={onCreateKey}><span>＋</span>新建 API Key</button>
        <button className="avatarButton" aria-label={`账户 ${account.email}`} title={account.email} onClick={onShowSecurity}>{account.email.slice(0, 1).toUpperCase()}</button>
      </div>
  );
}

function App() {
  const [initialRoute] = useState(() => ({
    path: window.location.pathname,
    route: resolvePortalRoute(window.location.pathname),
    search: window.location.search,
    token: new URLSearchParams(window.location.search).get("token") ?? "",
  }));
  const [authView, setAuthView] = useState<AuthView>(() => {
    if (initialRoute.route.kind === "reset-password") return "reset";
    if (initialRoute.route.kind === "verify-email") return "login";
    if (initialRoute.route.kind === "app" || initialRoute.route.kind === "model-detail") return "checking";
    return "login";
  });
  const [resetToken, setResetToken] = useState(initialRoute.token);
  const [account, setAccount] = useState<CustomerAccount | null>(null);
  const [authNotice, setAuthNotice] = useState(() => initialRoute.path.endsWith("/verify-email") && !initialRoute.token
    ? "验证链接无效或已过期，请重新申请验证邮件。"
    : "");
  const [activeView, setActiveView] = useState<WorkspaceView>("marketplace");
  const [wallet, setWallet] = useState<WalletSnapshot | null>(null);
  const [balanceLoading, setBalanceLoading] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);

  useEffect(() => {
    let current = true;
    const route = initialRoute.route;
    const token = initialRoute.token;
    if (route.kind === "verify-email") {
      window.history.replaceState(null, "", "/workspace/app/");
      if (!token) {
        return () => { current = false; };
      }
      void Promise.resolve().then(() => current
        ? customerApi<CustomerSession>("/api/customer/auth/verify-email", {
          method: "POST", body: JSON.stringify({ token }),
        })
        : undefined).then((data) => {
        if (!current || !data) return;
        setCustomerCsrfToken(data.csrfToken);
        setAccount(data.account);
        setAuthNotice("");
        setBalanceLoading(true);
        setActiveView("marketplace");
        setAuthView("authenticated");
      }).catch((caught: unknown) => {
        if (!current) return;
        setAuthNotice(friendlyError(caught, "邮箱验证失败，请重新申请验证邮件。"));
        setAuthView("login");
      });
      return () => { current = false; };
    }
    if (route.kind === "reset-password") {
      window.history.replaceState(null, "", "/workspace/reset-password");
      return () => { current = false; };
    }
    if (route.kind !== "app" && route.kind !== "model-detail") {
      return () => { current = false; };
    }
    void Promise.resolve().then(() => current ? customerApi<CustomerSession>("/api/customer/auth/session") : undefined)
      .then((data) => {
        if (!current || !data) return;
        setCustomerCsrfToken(data.csrfToken);
        setAccount(data.account);
        setBalanceLoading(true);
        setAuthView("authenticated");
      })
      .catch(() => { if (current) setAuthView("login"); });
    return () => { current = false; };
  }, [initialRoute]);

  useEffect(() => {
    const expire = () => {
      clearCustomerSessionState();
      setAccount(null);
      setWallet(null);
      setAuthNotice("登录已过期，请重新登录。");
      setAuthView("login");
    };
    window.addEventListener("customer-session-expired", expire);
    return () => window.removeEventListener("customer-session-expired", expire);
  }, []);

  useEffect(() => {
    if (authView !== "authenticated") return;
    let current = true;
    void Promise.resolve().then(() => customerApi<{ wallet: WalletSnapshot }>("/api/customer/wallet"))
      .then((data) => { if (current) setWallet(data.wallet); })
      .catch(() => { if (current) setWallet(null); })
      .finally(() => { if (current) setBalanceLoading(false); });
    return () => { current = false; };
  }, [authView]);

  function login(session: CustomerSession) {
    setCustomerCsrfToken(session.csrfToken);
    setAccount(session.account);
    setAuthNotice("");
    setBalanceLoading(true);
    setActiveView("marketplace");
    setAuthView("authenticated");
  }

  async function logout() {
    try { await customerApi("/api/customer/auth/logout", { method: "POST" }); }
    catch { /* Expired sessions are cleared locally below. */ }
    clearCustomerSessionState();
    setAccount(null);
    setWallet(null);
    setAuthView("login");
    setAuthNotice("已退出工作台。");
  }

  if (initialRoute.route.kind === "home") {
    return <LandingPage />;
  }
  if (initialRoute.route.kind === "docs") {
    return <DeveloperDocsPage />;
  }
  if (initialRoute.route.kind === "not-found") {
    return <main className="publicRoutePlaceholder" data-testid="not-found-route"><h1>找不到这个页面</h1><a href="/workspace/">返回首页</a></main>;
  }

  if (authView === "checking") return <main className="authScreen checkingScreen"><Brand /><div className="checkingMessage"><LoaderCircle className="spin" size={22} />正在检查登录状态…</div></main>;
  if (authView !== "authenticated" || !account) {
    const authPanelView = authView === "authenticated" ? "login" : authView;
    return (
      <Suspense fallback={<main className="authScreen" aria-busy="true"><div className="authCard"><p>正在加载账户页面…</p></div></main>}>
        <AuthPanel view={authPanelView} setView={(view) => setAuthView(view)} resetToken={resetToken} notice={authNotice} onNotice={setAuthNotice} onResetComplete={() => setResetToken("")} onLogin={login} />
      </Suspense>
    );
  }

  if (initialRoute.route.kind === "model-detail") {
    return <ModelDetailPage modelId={initialRoute.route.modelId} returnSearch={initialRoute.search} />;
  }

  return (
    <div className="workspaceShell">
      <header className="workspaceHeader">
        <div className="workspaceIdentity"><Brand /><span>开发者工作台</span></div>
        <Sidebar active={activeView} onChange={(view) => { setActiveView(view); setMobileNav(false); }} mobileNav={mobileNav} />
        <AppHeader account={account} availableYuan={wallet?.availableYuan ?? null} loadingBalance={balanceLoading} onCreateKey={() => setActiveView("keys")} onShowWallet={() => setActiveView("usage")} onShowSecurity={() => setActiveView("security")} />
        <button className="mobileMenuButton" aria-label={mobileNav ? "关闭导航" : "打开导航"} aria-expanded={mobileNav} onClick={() => setMobileNav((open) => !open)}>{mobileNav ? <ShieldCheck size={18} /> : <Menu size={19} />}</button>
      </header>
      {mobileNav && <button className="mobileNavBackdrop" aria-label="关闭导航" onClick={() => setMobileNav(false)} />}
      <div className="workspaceMain">
        <main className="workspaceContent">
          {activeView === "marketplace" && <MarketplacePage initialSearch={initialRoute.search} />}
          {activeView === "keys" && <KeysPage />}
          {activeView === "usage" && <UsagePage />}
          {activeView === "quickstart" && <QuickstartPage />}
          {activeView === "security" && <SecurityPage account={account} onLogout={() => void logout()} />}
        </main>
      </div>
    </div>
  );
}

export default App;
