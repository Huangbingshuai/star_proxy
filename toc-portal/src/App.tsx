import {
  AlertCircle,
  ArrowDownUp,
  ArrowRight,
  AudioLines,
  BadgeCheck,
  BarChart3,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDollarSign,
  Code2,
  Copy,
  Eye,
  EyeOff,
  FileCode2,
  Image as ImageIcon,
  KeyRound,
  Layers3,
  LoaderCircle,
  LogOut,
  Mail,
  Menu,
  MessageSquareText,
  Search,
  ShieldCheck,
  Sparkles,
  Wallet,
  X,
} from "lucide-react";
import { FormEvent, useEffect, useMemo, useState } from "react";

import {
  CustomerAccount,
  CustomerApiError,
  CustomerApiKey,
  ModelPrice,
  TocModel,
  WalletSnapshot,
  clearCustomerSessionState,
  customerApi,
  setCustomerCsrfToken,
} from "./api";

type AuthView = "checking" | "login" | "register" | "forgot" | "reset" | "authenticated";
type WorkspaceView = "marketplace" | "keys" | "usage" | "quickstart" | "security";
type CustomerSession = { authenticated: true; account: CustomerAccount; csrfToken: string };
type WalletResponse = {
  wallet: WalletSnapshot;
  ledger: Array<{
    id: string;
    entryType: string;
    amountYuan: string;
    availableDeltaYuan: string;
    reservedDeltaYuan: string;
    reason: string;
    createdAt: string;
  }>;
  reservations: Array<{
    id: string;
    apiKeyId: string;
    apiKeyName: string;
    model: string;
    operation: string;
    reservedYuan: string;
    actualYuan: string | null;
    status: string;
    reviewReason?: string | null;
    createdAt: string;
    updatedAt: string;
    settledAt: string | null;
  }>;
};
type UsageItem = {
  id: string;
  requestId: string;
  taskId: string | null;
  apiKeyId: string;
  apiKeyName: string;
  model: string;
  modality: string;
  status: string;
  usageStatus: "known" | "partial" | "unknown";
  usageUnit: string | null;
  usage: Record<string, number | string | null>;
  reservationStatus: string | null;
  reservedYuan: string | null;
  billedYuan: string | null;
  createdAt: string;
};

const modalityLabels: Record<string, string> = {
  text: "文本",
  image: "图像",
  video: "视频",
  audio: "音频",
  embedding: "向量",
};
const modalityIcons = {
  text: MessageSquareText,
  image: ImageIcon,
  video: FileCode2,
  audio: AudioLines,
  embedding: Layers3,
};
const metricLabels: Record<string, string> = {
  input_tokens: "输入 Token",
  cached_input_tokens: "缓存输入 Token",
  output_tokens: "输出 Token",
  image: "生成图片",
  video_second: "视频时长",
  characters: "输入字符",
  audio_second: "音频时长",
};
const entryLabels: Record<string, string> = {
  grant: "免费额度发放",
  adjustment: "额度更正",
  reserve: "调用预占",
  release: "预占释放",
  charge: "真实用量扣款",
};

function friendlyError(error: unknown, fallback: string) {
  if (error instanceof CustomerApiError) return error.message;
  return error instanceof Error ? error.message : fallback;
}

function timeLabel(value: string | null | undefined) {
  if (!value) return "—";
  const parsed = new Date(value.endsWith("Z") || value.includes("+") ? value : `${value}Z`);
  return Number.isFinite(parsed.getTime())
    ? new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" }).format(parsed)
    : "—";
}

function money(value: string | null | undefined) {
  return value === null || value === undefined ? "待核对" : `¥${value}`;
}

function unitLabel(price: ModelPrice) {
  const count = price.unitSize.toLocaleString("zh-CN");
  const dimension = price.dimension ? ` · ${price.dimension}` : "";
  return `每 ${count} ${price.unit}${dimension}`;
}

function capabilityLabels(model: TocModel) {
  const caps = model.capabilities;
  if (model.modality === "text") {
    return [
      ...(caps.chat ? ["Chat"] : []),
      ...(caps.responses ? ["Responses"] : []),
      ...(caps.stream ? ["流式"] : []),
    ];
  }
  if (model.modality === "image") {
    return [
      ...(caps.generations || caps.imageGeneration ? ["图片生成"] : []),
      ...(caps.imageInput ? ["图片输入"] : []),
      ...(caps.maxInputImages ? [`最多 ${caps.maxInputImages} 张输入图`] : []),
      ...(typeof caps.maxInputImageBytes === "number" ? [`单张输入图最多 ${(caps.maxInputImageBytes / 1024 / 1024).toLocaleString("zh-CN")} MB`] : []),
      ...(caps.maxN ? [`单次最多生成 ${caps.maxN} 张`] : []),
    ];
  }
  if (model.modality === "video") {
    return [
      ...(caps.videoGeneration ? ["视频生成"] : []),
      ...(caps.asyncTasks ? ["异步任务"] : []),
      ...(caps.cancelSupported ? ["支持取消"] : []),
    ];
  }
  return [];
}

function modelDescription(model: TocModel) {
  if (model.modality === "text") return "用于对话、推理与文本生成";
  if (model.modality === "image") return "按当前开放能力生成图像";
  if (model.modality === "video") return "按当前开放能力生成视频";
  return "查看平台当前开放的模型能力";
}

function requestLimitLabel(model: TocModel) {
  const limits = model.requestLimits;
  if (!limits) return "以模型目录能力为准";
  if (model.modality === "text") {
    return `请求体 ≤${Math.round(limits.maxRequestBytes / 1024)} KiB · 最多 ${limits.maxMessages} 条消息 · 输出 ≤${limits.maxOutputTokens} Token · 单次预占 ≤¥${limits.maxReservationYuan}`;
  }
  if (model.modality === "image") {
    return `单次最多 ${limits.maxImagesPerRequest} 张（含参考图）· 输出尺寸 ≤2K · 单次预占 ≤¥${limits.maxReservationYuan}`;
  }
  if (model.modality === "video") {
    const resolutions = limits.supportedResolutions?.join("、") || `≤${limits.maxResolution}`;
    return `时长 ${limits.minDurationSeconds}–${limits.maxDurationSeconds} 秒 · 支持 ${resolutions} · 单次预占 ≤¥${limits.maxReservationYuan}`;
  }
  return "以模型目录能力为准";
}

function modelSnippet(model: TocModel) {
  const prefix = `from openai import OpenAI\n\nclient = OpenAI(\n    base_url="${window.location.origin}/v1",\n    api_key="<YOUR_API_KEY>",\n)\n\n`;
  if (model.modality === "text" && model.capabilities.chat) {
    return `${prefix}response = client.chat.completions.create(\n    model="${model.id}",\n    messages=[{"role": "user", "content": "你好"}],\n)\nprint(response.choices[0].message.content)`;
  }
  if (model.modality === "text" && model.capabilities.responses) {
    return `${prefix}response = client.responses.create(\n    model="${model.id}",\n    input="你好",\n)\nprint(response.output_text)`;
  }
  if (model.modality === "image") {
    return `${prefix}result = client.images.generate(\n    model="${model.id}",\n    prompt="描述你想生成的图像",\n    n=1,\n    extra_headers={"Idempotency-Key": "<UNIQUE_REQUEST_ID>"},\n)\nprint(result.data[0].url)`;
  }
  if (model.modality === "video") {
    const duration = model.requestLimits?.maxDurationSeconds ?? 10;
    const resolutions = model.requestLimits?.supportedResolutions ?? ["720p"];
    const resolution = resolutions.includes("720p") ? "720p" : resolutions[0] ?? "720p";
    return `curl -X POST "${window.location.origin}/api/v3/contents/generations/tasks" \\\n  -H "Authorization: Bearer <YOUR_API_KEY>" \\\n  -H "Content-Type: application/json" \\\n  -H "Idempotency-Key: <UNIQUE_REQUEST_ID>" \\\n  -d '{"model":"${model.id}","duration":${duration},"resolution":"${resolution}","content":[{"type":"text","text":"描述你想生成的视频"}]}'`;
  }
  return `curl "${window.location.origin}/v1/models" \\\n  -H "Authorization: Bearer <YOUR_API_KEY>"`;
}

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className={`brandMark ${compact ? "compact" : ""}`}>
      <span className="brandSymbol"><Sparkles size={20} strokeWidth={2.6} /></span>
      <span>星辰模型开放平台</span>
    </div>
  );
}

function AuthPanel({
  view,
  setView,
  resetToken,
  notice,
  onNotice,
  onResetComplete,
  onLogin,
}: {
  view: Exclude<AuthView, "checking" | "authenticated">;
  setView: (view: AuthView) => void;
  resetToken: string;
  notice: string;
  onNotice: (notice: string) => void;
  onResetComplete: () => void;
  onLogin: (session: CustomerSession) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState(notice);

  const title = {
    login: "登录工作台",
    register: "创建账户",
    forgot: "找回密码",
    reset: "设置新密码",
  }[view];
  const visibleMessage = notice || message;
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    onNotice("");
    try {
      if (view === "login") {
        const data = await customerApi<CustomerSession>("/api/customer/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        setPassword("");
        onLogin(data);
      } else if (view === "register") {
        const data = await customerApi<{ message: string }>("/api/customer/auth/register", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        onNotice(data.message);
        setPassword("");
        setView("login");
      } else if (view === "forgot") {
        const data = await customerApi<{ message: string }>("/api/customer/auth/password-reset/request", {
          method: "POST",
          body: JSON.stringify({ email }),
        });
        setMessage(data.message);
      } else {
        const data = await customerApi<{ message: string }>("/api/customer/auth/password-reset/complete", {
          method: "POST",
          body: JSON.stringify({ token: resetToken, newPassword }),
        });
        onNotice(data.message);
        onResetComplete();
        setPassword("");
        setNewPassword("");
        setView("login");
      }
    } catch (caught) {
      setError(friendlyError(caught, "操作失败，请稍后重试"));
    } finally {
      setBusy(false);
    }
  };

  async function resendVerification() {
    if (!email.trim()) {
      setError("请先填写邮箱地址。");
      return;
    }
    setBusy(true);
    setError("");
    setMessage("");
    onNotice("");
    try {
      const data = await customerApi<{ message: string }>("/api/customer/auth/resend-verification", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setMessage(data.message);
    } catch (caught) {
      setError(friendlyError(caught, "操作失败，请稍后重试"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="authScreen">
      <div className="authGlow" aria-hidden="true" />
      <header className="authBrand"><Brand /></header>
      <section className="authCard" aria-labelledby="auth-title">
        <div className="authCardMark"><Sparkles size={20} /></div>
        <p className="eyebrow">STAR PROXY · DEVELOPER WORKSPACE</p>
        <h1 id="auth-title">{title}</h1>
        <p className="authIntro">
          {view === "login" && "登录后探索可用模型，并管理你的 API Key 与免费额度。"}
          {view === "register" && "使用邮箱创建账户，验证后即可开通多个 API Key。"}
          {view === "forgot" && "输入注册邮箱。若账户有效，我们会发送密码重置链接。"}
          {view === "reset" && "新密码长度需要为 14 到 128 个字符，且不能与邮箱相同。"}
        </p>
        {visibleMessage && <div className="inlineNotice" role="status"><CheckCircle2 size={16} />{visibleMessage}</div>}
        {error && <div className="inlineError" role="alert"><AlertCircle size={16} />{error}</div>}
        <form className="authForm" onSubmit={(event) => void submit(event)}>
          {view !== "reset" && (
            <label>
              邮箱地址
              <span className="inputWrap"><Mail size={16} /><input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></span>
            </label>
          )}
          {(view === "login" || view === "register") && (
            <label>
              密码
              <span className="inputWrap"><KeyRound size={16} /><input type={showPassword ? "text" : "password"} autoComplete={view === "login" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} minLength={view === "register" ? 14 : undefined} maxLength={128} required /><button type="button" className="inputAction" aria-label={showPassword ? "隐藏密码" : "显示密码"} onClick={() => setShowPassword((visible) => !visible)}>{showPassword ? <EyeOff size={16} /> : <Eye size={16} />}</button></span>
            </label>
          )}
          {view === "reset" && (
            <label>
              新密码
              <span className="inputWrap"><KeyRound size={16} /><input type={showPassword ? "text" : "password"} autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} minLength={14} maxLength={128} required /><button type="button" className="inputAction" aria-label={showPassword ? "隐藏密码" : "显示密码"} onClick={() => setShowPassword((visible) => !visible)}>{showPassword ? <EyeOff size={16} /> : <Eye size={16} />}</button></span>
            </label>
          )}
          <button className="button primary authSubmit" disabled={busy || (view === "reset" && !resetToken)}>
            {busy ? <LoaderCircle size={17} className="spin" /> : null}
            {view === "login" ? "登录工作台" : view === "register" ? "创建账户" : view === "forgot" ? "发送重置邮件" : "保存新密码"}
          </button>
        </form>
        <div className="authLinks">
          {view === "login" && <><button onClick={() => setView("forgot")}>忘记密码？</button><button disabled={busy} onClick={() => void resendVerification()}>重发验证邮件</button><span>还没有账户？ <button onClick={() => setView("register")}>立即注册</button></span></>}
          {view === "register" && <span>已有账户？ <button onClick={() => setView("login")}>返回登录</button></span>}
          {view === "forgot" && <button onClick={() => setView("login")}>返回登录</button>}
          {view === "reset" && !resetToken && <button onClick={() => setView("forgot")}>重发密码重置邮件</button>}
        </div>
      </section>
      <footer className="authFoot"><ShieldCheck size={15} />账户会话仅用于工作台；模型调用使用独立 API Key。</footer>
    </main>
  );
}

function Sidebar({ active, onChange, account }: { active: WorkspaceView; onChange: (view: WorkspaceView) => void; account: CustomerAccount }) {
  const nav: Array<{ key: WorkspaceView; label: string; icon: typeof Sparkles }> = [
    { key: "marketplace", label: "模型广场", icon: Sparkles },
    { key: "keys", label: "API Keys", icon: KeyRound },
    { key: "usage", label: "额度与用量", icon: BarChart3 },
    { key: "quickstart", label: "快速接入", icon: Code2 },
    { key: "security", label: "账号安全", icon: ShieldCheck },
  ];
  return (
    <aside className="sidebar">
      <div className="sidebarBrand"><Brand /></div>
      <nav aria-label="工作台导航">
        {nav.map((item) => {
          const Icon = item.icon;
          return <button key={item.key} className={`navItem ${active === item.key ? "active" : ""}`} aria-current={active === item.key ? "page" : undefined} onClick={() => onChange(item.key)}><Icon size={18} strokeWidth={2.1} /><span>{item.label}</span></button>;
        })}
      </nav>
      <div className="sidebarBottom">
        <div className="serviceStatus"><i />服务正常</div>
        <button className="accountMini" onClick={() => onChange("security")}><span>{account.email.slice(0, 1).toUpperCase()}</span><b>{account.email}</b><ChevronDown size={15} /></button>
      </div>
    </aside>
  );
}

function AppHeader({
  account,
  availableYuan,
  loadingBalance,
  onCreateKey,
  onShowWallet,
}: {
  account: CustomerAccount;
  availableYuan: string | null;
  loadingBalance: boolean;
  onCreateKey: () => void;
  onShowWallet: () => void;
}) {
  return (
    <header className="workspaceHeader">
      <div className="mobileBrand"><Brand compact /></div>
      <div className="headerActions">
        <button className="balancePill" onClick={onShowWallet}>
          <Wallet size={16} /><span>可用免费额度</span><strong>{availableYuan ? `¥${availableYuan}` : loadingBalance ? "读取中" : "查看额度"}</strong>
        </button>
        <span className="headerDivider" />
        <button className="button primary createKeyTop" onClick={onCreateKey}><span>＋</span>新建 API Key</button>
        <button className="avatarButton" aria-label={`账户 ${account.email}`} title={account.email}>{account.email.slice(0, 1).toUpperCase()}</button>
      </div>
    </header>
  );
}

function Marketplace({ onDocs }: { onDocs: () => void }) {
  const [models, setModels] = useState<TocModel[]>([]);
  const [month, setMonth] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [query, setQuery] = useState("");
  const [modality, setModality] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let current = true;
    void Promise.resolve().then(() => customerApi<{ month: string | null; data: TocModel[] }>("/api/customer/models"))
      .then((data) => {
        if (!current) return;
        setModels(data.data ?? []);
        setMonth(data.month ?? "");
        setSelectedId(data.data?.[0]?.id ?? "");
        setError("");
      })
      .catch((caught: unknown) => { if (current) setError(friendlyError(caught, "模型目录加载失败")); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, []);

  const modalities = useMemo(() => [...new Set(models.map((model) => model.modality))], [models]);
  const filteredModels = useMemo(() => {
    const normalized = query.trim().toLocaleLowerCase();
    return models.filter((model) => {
      const matchesModality = modality === "all" || model.modality === modality;
      const matchesQuery = !normalized || `${model.id} ${model.displayName} ${model.manufacturer ?? ""} ${capabilityLabels(model).join(" ")}`.toLocaleLowerCase().includes(normalized);
      return matchesModality && matchesQuery;
    });
  }, [models, modality, query]);
  const selected = models.find((model) => model.id === selectedId && filteredModels.some((item) => item.id === model.id)) ?? filteredModels[0] ?? null;
  const snippet = selected ? modelSnippet(selected) : "";

  async function copySnippet() {
    if (!snippet) return;
    try {
      await navigator.clipboard.writeText(snippet);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setError("复制失败，请手动选择并复制示例。");
    }
  }

  const filters = ["all", ...modalities];
  return (
    <div className="marketplacePage">
      <div className="pageTitleRow">
        <div><p className="eyebrow">MODEL CATALOG</p><h1>模型广场</h1><p className="pageSubtitle">浏览平台已开放模型，查看能力、价格与接入示例。</p></div>
        <span className="catalogMonth">{month ? `${month} 价目` : "平台实时价目"}</span>
      </div>
      <div className="marketTools">
        <label className="searchBox"><Search size={18} /><input aria-label="搜索模型" placeholder="搜索模型名称或能力" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <div className="filterChips" role="group" aria-label="筛选模型类型">
          {filters.map((item) => <button key={item} className={modality === item ? "selected" : ""} onClick={() => setModality(item)}>{item === "all" ? `全部 ${models.length}` : modalityLabels[item]}</button>)}
        </div>
        <span className="sortButton"><ArrowDownUp size={15} />平台目录排序</span>
      </div>
      {error && <div className="inlineError pageAlert" role="alert"><AlertCircle size={16} />{error}<button onClick={() => window.location.reload()} aria-label="重新加载模型目录"><ArrowRight size={15} /></button></div>}
      {loading ? (
        <div className="marketLayout"><section className="modelGrid" aria-label="模型加载中">{[1, 2, 3, 4].map((item) => <div key={item} className="modelSkeleton" />)}</section><aside className="detailSkeleton" /></div>
      ) : (
        <div className="marketLayout">
          <section className="catalogColumn" aria-label="已开放模型">
            <div className="catalogHeading"><h2>已开放模型</h2><span>能力和价目由平台统一维护</span></div>
            {filteredModels.length === 0 ? <div className="emptyPanel"><Search size={22} /><b>{models.length ? "没有符合条件的模型" : "暂时没有开放模型"}</b><p>{models.length ? "调整搜索词或类型筛选后再试。" : "平台正在配置可用渠道和价目，稍后再来查看。"}</p>{models.length > 0 && <button className="textButton" onClick={() => { setQuery(""); setModality("all"); }}>清除筛选</button>}</div> : (
              <div className="modelGrid">
                {filteredModels.map((model) => {
                  const Icon = modalityIcons[model.modality];
                  const active = selected?.id === model.id;
                  return <button key={model.id} className={`modelCard ${active ? "selected" : ""}`} data-model={model.id} aria-pressed={active} onClick={() => setSelectedId(model.id)}>
                    <div className="modelCardTop"><span className="modelIcon"><Icon size={18} /></span><span className="modelPills"><i className={`modalityPill ${model.modality}`}>{modalityLabels[model.modality]}</i><i className="openPill"><span />已开放</i></span></div>
                    <h3>{model.displayName}</h3><code className="modelId">{model.id}</code>
                    <p>{modelDescription(model)}</p>
                    <div className="capabilityTags">{capabilityLabels(model).slice(0, 3).map((item) => <span key={item}>{item}</span>)}</div>
                    <div className="modelCardFoot"><span>按真实用量计费 · 查看实时价目</span><b>价格详情 <ChevronRight size={14} /></b></div>
                  </button>;
                })}
              </div>
            )}
          </section>
          {selected && <ModelDetails model={selected} snippet={snippet} copied={copied} onCopy={() => void copySnippet()} onDocs={onDocs} />}
        </div>
      )}
    </div>
  );
}

function ModelDetails({ model, snippet, copied, onCopy, onDocs }: { model: TocModel; snippet: string; copied: boolean; onCopy: () => void; onDocs: () => void }) {
  const modes = capabilityLabels(model);
  return (
    <aside className="modelDetail" aria-label={`${model.displayName} 模型详情`}>
      <div className="detailTitle"><div><span className="eyebrow">MODEL DETAILS</span><h2>{model.displayName}</h2><code>{model.id}</code></div><div className="detailBadges"><span className={`modalityPill ${model.modality}`}>{modalityLabels[model.modality]}</span><span className="openPill"><i />已开放</span></div></div>
      <div className="detailFacts">
        <div><Code2 size={17} /><span>开放接口</span><strong>{modes.join(" / ") || "按目录能力调用"}</strong></div>
        <div><Layers3 size={17} /><span>能力范围</span><strong>{modes.length ? modes.join(" · ") : "以模型目录为准"}</strong></div>
        <div><CircleDollarSign size={17} /><span>计量方式</span><strong>{model.modality === "text" ? "按输入与输出 Token" : model.modality === "image" ? "按生成图片" : model.modality === "video" ? "按输出视频秒数" : "按真实成功用量"}</strong></div>
      </div>
      <div className="priceNotice"><span><CircleDollarSign size={18} /></span><div><b>按实际成功用量结算</b><small>最终扣款以本次真实用量和当前计价规则为准</small></div></div>
      <div className="priceNotice limitNotice"><span><ShieldCheck size={18} /></span><div><b>单次调用限制</b><small>{requestLimitLabel(model)}</small></div></div>
      <div className="priceList">
        <div className="sectionLabel"><b>当前计价</b><span>{model.prices.length} 项</span></div>
        {model.prices.map((price) => <div className="priceRow" key={`${price.metric}:${price.dimension ?? ""}`}><span>{metricLabels[price.metric] ?? price.metric}<small>{unitLabel(price)}</small></span><strong>¥{price.effectivePriceYuan}</strong></div>)}
        <div className="priceFoot">价目适用月份以目录顶部标注为准，人民币税前价。</div>
      </div>
      <div className="codeSample">
        <div className="codeHead"><span><i /> Python</span><button onClick={onCopy} aria-label="复制接入示例">{copied ? <Check size={17} /> : <Copy size={17} />}</button></div>
        <pre><code>{snippet}</code></pre>
      </div>
      <div className="detailActions"><button className="button primary" onClick={onCopy}>{copied ? <Check size={16} /> : <Copy size={16} />}{copied ? "已复制接入示例" : "复制接入示例"}</button><button className="textButton" onClick={onDocs}>查看 API 文档 <ArrowRight size={15} /></button></div>
    </aside>
  );
}

function KeysPage() {
  const [keys, setKeys] = useState<CustomerApiKey[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [name, setName] = useState("");
  const [newSecret, setNewSecret] = useState("");
  const [newKeyName, setNewKeyName] = useState("");
  const [copied, setCopied] = useState(false);

  const load = async () => {
    const data = await customerApi<{ apiKeys: CustomerApiKey[] }>("/api/customer/keys");
    setKeys(data.apiKeys ?? []);
  };
  useEffect(() => {
    let current = true;
    void Promise.resolve().then(load)
      .catch((caught: unknown) => { if (current) setError(friendlyError(caught, "Key 列表加载失败")); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, []);

  async function createKey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setMessage("");
    try {
      const data = await customerApi<{ apiKey: CustomerApiKey; secret: string }>("/api/customer/keys", {
        method: "POST", body: JSON.stringify({ name }),
      });
      setKeys((current) => [data.apiKey, ...current]);
      setNewKeyName(data.apiKey.name);
      setNewSecret(data.secret);
      setName("");
    } catch (caught) { setError(friendlyError(caught, "Key 创建失败")); }
    finally { setBusy(false); }
  }

  async function disableKey(key: CustomerApiKey) {
    if (!window.confirm(`确定停用「${key.name}」？停用后该 Key 将立即无法调用，历史记录会保留。`)) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await customerApi(`/api/customer/keys/${encodeURIComponent(key.id)}/disable`, { method: "PUT" });
      setKeys((current) => current.map((item) => item.id === key.id ? { ...item, status: "disabled" } : item));
      setMessage(`已停用「${key.name}」。`);
    } catch (caught) { setError(friendlyError(caught, "Key 停用失败")); }
    finally { setBusy(false); }
  }

  async function copySecret() {
    try { await navigator.clipboard.writeText(newSecret); setCopied(true); }
    catch { setError("复制失败，请手动选择并复制密钥。 "); }
  }

  return (
    <section className="standardPage">
      <div className="pageTitleRow"><div><p className="eyebrow">API CREDENTIALS</p><h1>API Keys</h1><p className="pageSubtitle">为不同应用创建独立 Key；同一账户下的 Key 共用模型权限和免费额度。</p></div></div>
      {error && <div className="inlineError pageAlert" role="alert"><AlertCircle size={16} />{error}</div>}
      {message && <div className="inlineNotice pageAlert" role="status"><CheckCircle2 size={16} />{message}</div>}
      <section className="panel createKeyPanel"><div><span className="iconBox"><KeyRound size={20} /></span><div><h2>创建 API Key</h2><p>完整密钥只会在创建成功后显示一次。</p></div></div><form onSubmit={(event) => void createKey(event)}><label className="visuallyHidden" htmlFor="new-key-name">Key 名称</label><input id="new-key-name" value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：生产环境" maxLength={100} required /><button className="button primary" disabled={busy || !name.trim()}>{busy ? <LoaderCircle size={16} className="spin" /> : <KeyRound size={16} />}新建 API Key</button></form></section>
      <section className="panel keyListPanel"><div className="sectionHeader"><div><h2>我的 Key</h2><p>{loading ? "正在读取账户 Key" : `${keys.length} 个 Key`}</p></div><span className="secureBadge"><ShieldCheck size={15} />仅当前账户</span></div>
        {loading ? <div className="listLoading"><LoaderCircle className="spin" />正在加载 Key…</div> : keys.length === 0 ? <div className="emptyPanel compactEmpty"><KeyRound size={22} /><b>还没有 API Key</b><p>创建一个 Key，即可在服务端程序中调用开放模型。</p></div> : <div className="keyTable"><div className="keyTableHead"><span>名称</span><span>密钥</span><span>状态</span><span>创建时间</span><span>最近使用</span><span /></div>{keys.map((key) => <div className="keyRow" key={key.id}><div className="keyName"><span className="keyRowIcon"><KeyRound size={16} /></span><b>{key.name}</b></div><code>{key.keyPrefix}</code><span className={`statusBadge ${key.status}`}>{key.status === "active" ? "有效" : key.status === "disabled" ? "已停用" : "已删除"}</span><span>{timeLabel(key.createdAt)}</span><span>{timeLabel(key.lastUsedAt)}</span><span>{key.status === "active" ? <button className="quietDanger" disabled={busy} onClick={() => void disableKey(key)}>停用</button> : null}</span></div>)}</div>}
      </section>
      <div className="keySafetyNote"><ShieldCheck size={17} /><span>完整 API Key 不会写入浏览器存储。请将它保存在服务器端的 Secret 管理工具中，不要放在网页代码、公开仓库或 URL。</span></div>
      {newSecret && <div className="modalBackdrop" role="presentation"><section className="secretDialog" role="dialog" aria-modal="true" aria-labelledby="secret-title"><button className="modalClose" aria-label="关闭密钥提示" onClick={() => { setNewSecret(""); setNewKeyName(""); setCopied(false); }}><X size={17} /></button><div className="secretIcon"><BadgeCheck size={24} /></div><p className="eyebrow">KEY CREATED</p><h2 id="secret-title">保存你的 API Key</h2><p>「{newKeyName}」的完整密钥只显示这一次。关闭后无法再次查看。</p><div className="secretValue"><code>{newSecret}</code><button onClick={() => void copySecret()} aria-label="复制完整 API Key">{copied ? <Check size={17} /> : <Copy size={17} />}</button></div><div className="inlineNotice"><AlertCircle size={16} />请立即复制并安全保存，离开此窗口后将无法找回。</div><button className="button primary secretDone" onClick={() => { setNewSecret(""); setNewKeyName(""); setCopied(false); }}>我已安全保存</button></section></div>}
    </section>
  );
}

function UsagePage() {
  const [wallet, setWallet] = useState<WalletResponse | null>(null);
  const [usage, setUsage] = useState<UsageItem[]>([]);
  const [keys, setKeys] = useState<CustomerApiKey[]>([]);
  const [models, setModels] = useState<TocModel[]>([]);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [keyId, setKeyId] = useState("");
  const [model, setModel] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    const search = new URLSearchParams();
    if (startDate) search.set("startDate", startDate);
    if (endDate) search.set("endDate", endDate);
    if (keyId) search.set("keyId", keyId);
    if (model) search.set("model", model);
    void Promise.resolve().then(async () => {
      const query = search.size ? `?${search.toString()}` : "";
      const [walletData, usageData, keyData, modelData] = await Promise.all([
        customerApi<WalletResponse>("/api/customer/wallet"),
        customerApi<{ usage: UsageItem[] }>(`/api/customer/usage${query}`),
        customerApi<{ apiKeys: CustomerApiKey[] }>("/api/customer/keys"),
        customerApi<{ data: TocModel[] }>("/api/customer/models"),
      ]);
      if (!current) return;
      setWallet(walletData);
      setUsage(usageData.usage ?? []);
      setKeys(keyData.apiKeys ?? []);
      setModels(modelData.data ?? []);
      setError("");
    }).catch((caught: unknown) => { if (current) setError(friendlyError(caught, "额度与用量加载失败")); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [startDate, endDate, keyId, model]);

  return (
    <section className="standardPage">
      <div className="pageTitleRow"><div><p className="eyebrow">CREDIT & USAGE</p><h1>额度与用量</h1><p className="pageSubtitle">所有 API Key 共用账户额度；只按模型返回的真实成功用量结算。</p></div></div>
      {error && <div className="inlineError pageAlert" role="alert"><AlertCircle size={16} />{error}<button className="textButton" onClick={() => window.location.reload()}>重新加载</button></div>}
      {wallet?.wallet.reviewRequired && <div className="inlineError pageAlert" role="alert"><AlertCircle size={16} />账户模型调用已暂停，平台正在核对异常用量{wallet.wallet.reviewReason ? `（${wallet.wallet.reviewReason}）` : ""}</div>}
      <div className="walletStats">
        <article className="panel balanceCard"><span className="balanceIcon"><Wallet size={20} /></span><small>可用免费额度</small><strong>{wallet ? money(wallet.wallet.availableYuan) : loading ? "读取中" : "—"}</strong><span>由平台管理员发放 · 不支持在线充值</span></article>
        <article className="panel reservedCard"><span className="balanceIcon"><ArrowDownUp size={20} /></span><small>正在预占</small><strong>{wallet ? money(wallet.wallet.reservedYuan) : loading ? "读取中" : "—"}</strong><span>请求处理中或等待用量核对的额度</span></article>
        <article className="panel usageInfoCard"><span className="balanceIcon"><CircleDollarSign size={20} /></span><small>结算规则</small><strong>按真实用量</strong><span>未知用量不会按零计费</span></article>
      </div>
      <section className="panel filterPanel"><div className="sectionHeader"><div><h2>模型用量</h2><p>筛选你的请求历史；停用 Key 的历史记录仍会保留。</p></div><span className="countBadge">{loading ? "读取中" : `${usage.length} 条`}</span></div><div className="usageFilters"><label>开始日期<input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} /></label><label>结束日期<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} /></label><label>API Key<select value={keyId} onChange={(event) => setKeyId(event.target.value)}><option value="">全部 Key</option>{keys.map((item) => <option key={item.id} value={item.id}>{item.name}{item.status === "disabled" ? "（已停用）" : ""}</option>)}</select></label><label>模型<select value={model} onChange={(event) => setModel(event.target.value)}><option value="">全部模型</option>{models.map((item) => <option key={item.id} value={item.id}>{item.displayName}</option>)}</select></label></div>
        {loading ? <div className="listLoading"><LoaderCircle className="spin" />正在加载用量记录…</div> : usage.length === 0 ? <div className="emptyPanel compactEmpty"><BarChart3 size={23} /><b>没有匹配的用量</b><p>模型请求成功后，用量记录会出现在这里。</p></div> : <div className="usageTableWrap"><table className="usageTable"><thead><tr><th>时间</th><th>模型</th><th>API Key</th><th>结果 / 用量</th><th>预占金额</th><th>实际扣款</th></tr></thead><tbody>{usage.map((item) => <tr key={item.id}><td>{timeLabel(item.createdAt)}</td><td><b>{item.model}</b><small>{modalityLabels[item.modality] ?? item.modality}</small></td><td>{item.apiKeyName}<small>{keys.find((key) => key.id === item.apiKeyId)?.status === "disabled" ? "已停用 Key" : ""}</small></td><td><span className={`usageStatus ${item.usageStatus}`}>{item.status === "succeeded" ? "成功" : item.status === "failed" ? "失败" : item.status}</span><small>{item.usageStatus === "unknown" ? "真实用量未知" : item.usageStatus === "partial" ? "部分用量未知" : item.usageUnit === "tokens" ? `${item.usage.inputTokens ?? "—"} 输入 · ${item.usage.outputTokens ?? "—"} 输出 Token` : item.usageUnit === "images" ? `${item.usage.generatedImages ?? "—"} 张图片` : item.usageUnit === "seconds" ? `${item.usage.videoSeconds ?? item.usage.audioSeconds ?? "—"} 秒` : "—"}</small></td><td>{money(item.reservedYuan)}{item.reservationStatus === "pending_review" && <small>等待核对</small>}</td><td>{money(item.billedYuan)}</td></tr>)}</tbody></table></div>}
      </section>
      <div className="walletHistoryGrid"><section className="panel historyPanel"><div className="sectionHeader"><div><h2>额度变动</h2><p>每条记录只读保存。</p></div></div>{wallet?.ledger.length ? <div className="historyList">{wallet.ledger.map((entry) => <article key={entry.id}><span className={`historyDot ${entry.availableDeltaYuan.startsWith("-") ? "debit" : "credit"}`}><CircleDollarSign size={15} /></span><div><b>{entryLabels[entry.entryType] ?? entry.entryType}</b><small>{entry.reason || "—"} · {timeLabel(entry.createdAt)}</small></div><strong className={entry.availableDeltaYuan.startsWith("-") ? "negative" : "positive"}>{entry.availableDeltaYuan.startsWith("-") ? "" : "+"}{money(entry.availableDeltaYuan)}</strong></article>)}</div> : <div className="emptyPanel miniEmpty"><p>{loading ? "正在读取账本…" : "暂无额度变动记录"}</p></div>}</section>
        <section className="panel reservationPanel"><div className="sectionHeader"><div><h2>待处理预占</h2><p>结果未确认时，预占会继续保留。</p></div></div>{wallet?.reservations.length ? <div className="historyList">{wallet.reservations.map((item) => <article key={item.id}><span className="historyDot pending"><ArrowDownUp size={15} /></span><div><b>{item.model} · {item.apiKeyName}</b><small>{item.status === "pending_review" ? `待核对${item.reviewReason ? ` · ${item.reviewReason}` : ""}` : "进行中"} · ${timeLabel(item.createdAt)}</small></div><strong>{money(item.reservedYuan)}</strong></article>)}</div> : <div className="emptyPanel miniEmpty"><p>{loading ? "正在读取预占…" : "当前没有待处理预占"}</p></div>}</section></div>
    </section>
  );
}

function QuickstartPage() {
  const [copied, setCopied] = useState(false);
  const [endpointCopied, setEndpointCopied] = useState(false);
  const [copyError, setCopyError] = useState("");
  const sample = `from openai import OpenAI\n\nclient = OpenAI(\n    base_url="${window.location.origin}/v1",\n    api_key="<YOUR_API_KEY>",\n)\n\nresponse = client.chat.completions.create(\n    model="模型广场中的模型 ID",\n    messages=[{"role": "user", "content": "你好"}],\n)\nprint(response.choices[0].message.content)`;
  async function copy() {
    try { await navigator.clipboard.writeText(sample); setCopied(true); setCopyError(""); window.setTimeout(() => setCopied(false), 1800); }
    catch { setCopied(false); setCopyError("复制失败，请手动选择并复制示例。"); }
  }
  async function copyEndpoint() {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/v1`);
      setEndpointCopied(true);
      setCopyError("");
      window.setTimeout(() => setEndpointCopied(false), 1800);
    } catch {
      setCopyError("复制失败，请手动复制接口地址。");
    }
  }
  return <section className="standardPage"><div className="pageTitleRow"><div><p className="eyebrow">QUICKSTART</p><h1>快速接入</h1><p className="pageSubtitle">用兼容 OpenAI 的接口，从服务端安全调用开放模型。</p></div></div><div className="quickstartGrid"><div className="quickSteps"><article><span>01</span><div><h2>选择模型</h2><p>在模型广场查看当前开放的能力与计价规则。</p></div></article><article><span>02</span><div><h2>创建 API Key</h2><p>为不同环境分别创建 Key，并将完整密钥保存在服务端 Secret 中。</p></div></article><article><span>03</span><div><h2>发起请求</h2><p>模型接口使用 <code>Authorization: Bearer vap_live_*</code>，工作台账户 Cookie 不能替代业务 Key。</p></div></article><div className="quickWarning"><ShieldCheck size={18} /><span>不要把 API Key 放进浏览器前端、公开代码仓库或 URL。</span></div></div><section className="codeSample quickCode"><div className="codeHead"><span><i /> Python · OpenAI SDK</span><button aria-label="复制快速接入示例" onClick={() => void copy()}>{copied ? <Check size={17} /> : <Copy size={17} />}</button></div><pre><code>{sample}</code></pre></section></div><div className="quickEndpoint"><span><Code2 size={18} />兼容接口</span><code>{window.location.origin}/v1</code><button onClick={() => void copyEndpoint()}>{endpointCopied ? "已复制" : "复制"}</button></div>{copyError && <div className="inlineError pageAlert" role="alert">{copyError}</div>}</section>;
}

function SecurityPage({ account, onLogout }: { account: CustomerAccount; onLogout: () => void }) {
  return <section className="standardPage"><div className="pageTitleRow"><div><p className="eyebrow">ACCOUNT SECURITY</p><h1>账号安全</h1><p className="pageSubtitle">管理登录邮箱与当前工作台会话。</p></div></div><section className="panel securityCard"><div className="securityCardIcon"><ShieldCheck size={22} /></div><div className="securityIdentity"><small>已验证邮箱</small><h2>{account.email}</h2><p>邮箱用于账户登录与安全通知。</p></div><span className="verifiedBadge"><CheckCircle2 size={15} />已验证</span></section><section className="panel sessionCard"><div><h2>当前会话</h2><p>退出后，此浏览器中的工作台会话将立即失效。</p></div><button className="button secondary" onClick={onLogout}><LogOut size={16} />退出登录</button></section></section>;
}

function App() {
  const [initialRoute] = useState(() => ({
    path: window.location.pathname,
    token: new URLSearchParams(window.location.search).get("token") ?? "",
  }));
  const [authView, setAuthView] = useState<AuthView>(() => {
    const path = initialRoute.path;
    if (path.endsWith("/reset-password")) return "reset";
    if (path.endsWith("/verify-email")) return "login";
    return "checking";
  });
  const [resetToken, setResetToken] = useState(initialRoute.token);
  const [account, setAccount] = useState<CustomerAccount | null>(null);
  const [authNotice, setAuthNotice] = useState(() => initialRoute.path.endsWith("/verify-email") && !initialRoute.token
    ? "邮箱验证链接无效或已过期，请重新申请验证邮件。"
    : "");
  const [activeView, setActiveView] = useState<WorkspaceView>("marketplace");
  const [wallet, setWallet] = useState<WalletSnapshot | null>(null);
  const [balanceLoading, setBalanceLoading] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);

  useEffect(() => {
    let current = true;
    const path = initialRoute.path;
    const token = initialRoute.token;
    if (path.endsWith("/verify-email")) {
      window.history.replaceState(null, "", "/workspace/");
      if (!token) {
        return () => { current = false; };
      }
      void Promise.resolve().then(() => current
        ? customerApi<{ message: string }>("/api/customer/auth/verify-email", {
          method: "POST", body: JSON.stringify({ token }),
        })
        : undefined).then((data) => {
        if (!current || !data) return;
        setAuthNotice(data.message);
        setAuthView("login");
      }).catch((caught: unknown) => {
        if (!current) return;
        setAuthNotice(friendlyError(caught, "邮箱验证失败，请重新申请验证邮件。"));
        setAuthView("login");
      });
      return () => { current = false; };
    }
    if (path.endsWith("/reset-password")) {
      window.history.replaceState(null, "", "/workspace/reset-password");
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
      setAuthNotice("工作台会话已失效，请重新登录。");
      setAuthView("login");
    };
    window.addEventListener("customer-session-expired", expire);
    return () => window.removeEventListener("customer-session-expired", expire);
  }, []);

  useEffect(() => {
    if (authView !== "authenticated") return;
    let current = true;
    void Promise.resolve().then(() => customerApi<WalletResponse>("/api/customer/wallet"))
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
    setAuthNotice("你已退出工作台。");
  }

  if (authView === "checking") return <main className="authScreen checkingScreen"><Brand /><div className="checkingMessage"><LoaderCircle className="spin" size={22} />正在验证工作台会话…</div></main>;
  if (authView !== "authenticated" || !account) {
    const authPanelView = authView === "authenticated" ? "login" : authView;
    return <AuthPanel view={authPanelView} setView={(view) => setAuthView(view)} resetToken={resetToken} notice={authNotice} onNotice={setAuthNotice} onResetComplete={() => setResetToken("")} onLogin={login} />;
  }

  return (
    <div className="workspaceShell">
      <Sidebar active={activeView} onChange={(view) => { setActiveView(view); setMobileNav(false); }} account={account} />
      {mobileNav && <button className="mobileNavBackdrop" aria-label="关闭导航" onClick={() => setMobileNav(false)} />}
      <div className="workspaceMain">
        <AppHeader account={account} availableYuan={wallet?.availableYuan ?? null} loadingBalance={balanceLoading} onCreateKey={() => setActiveView("keys")} onShowWallet={() => setActiveView("usage")} />
        <button className="mobileMenuButton" aria-label="打开导航" onClick={() => setMobileNav(true)}><Menu size={19} /></button>
        <main className="workspaceContent">
          {activeView === "marketplace" && <Marketplace onDocs={() => setActiveView("quickstart")} />}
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
