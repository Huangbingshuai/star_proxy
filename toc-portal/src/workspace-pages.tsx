import { type FormEvent, useEffect, useState } from "react";
import { AlertCircle, ArrowDownUp, BadgeCheck, BarChart3, Check, CheckCircle2, CircleDollarSign, Code2, Copy, KeyRound, LoaderCircle, LogOut, ShieldCheck, Wallet, X } from "./icons";

import { customerApi, type CustomerAccount, type CustomerApiKey, type TocModel, type WalletSnapshot } from "./api";
import { modalityLabels } from "./model-catalog";
import { friendlyError, money, timeLabel } from "./portal-utils";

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

const entryLabels: Record<string, string> = {
  grant: "免费额度发放",
  adjustment: "额度更正",
  reserve: "调用预占",
  release: "预占释放",
  charge: "真实用量扣款",
};

export function KeysPage() {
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
      .catch((caught: unknown) => { if (current) setError(friendlyError(caught, "无法加载 Key，请稍后重试。")); })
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
    } catch (caught) { setError(friendlyError(caught, "无法创建 Key，请稍后重试。")); }
    finally { setBusy(false); }
  }

  async function disableKey(key: CustomerApiKey) {
    if (!window.confirm(`要停用「${key.name}」吗？停用后无法继续调用，历史记录仍会保留。`)) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await customerApi(`/api/customer/keys/${encodeURIComponent(key.id)}/disable`, { method: "PUT" });
      setKeys((current) => current.map((item) => item.id === key.id ? { ...item, status: "disabled" } : item));
      setMessage(`已停用「${key.name}」。`);
    } catch (caught) { setError(friendlyError(caught, "无法停用 Key，请稍后重试。")); }
    finally { setBusy(false); }
  }

  async function copySecret() {
    try { await navigator.clipboard.writeText(newSecret); setCopied(true); }
    catch { setError("复制失败，请手动选择并复制密钥。"); }
  }

  return (
    <section className="standardPage keysPage">
      <div className="pageTitleRow"><div><h1>API Keys</h1><p className="pageSubtitle">按应用创建或停用 Key。账户模型权限与额度由所有 Key 共享。</p></div><span className="keyCount">{loading ? "读取中" : `${keys.length} 个`}</span></div>
      {error && <div className="inlineError pageAlert" role="alert"><AlertCircle size={16} />{error}</div>}
      {message && <div className="inlineNotice pageAlert" role="status"><CheckCircle2 size={16} />{message}</div>}
      <div className="keyWorkspaceGrid">
        <aside className="keyCreateDock">
          <span className="keyCreateMark"><KeyRound size={21} /></span>
          <h2>新建 API Key</h2>
          <p>给 Key 命名，方便区分用途。</p>
          <form onSubmit={(event) => void createKey(event)}>
            <label htmlFor="new-key-name">Key 名称</label>
            <input id="new-key-name" value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：线上服务" maxLength={100} required />
            <button className="button primary" disabled={busy || !name.trim()}>{busy ? <LoaderCircle size={16} className="spin" /> : <KeyRound size={16} />}新建 API Key</button>
          </form>
          <div className="keyCreateHint"><ShieldCheck size={17} /><span>完整 Key 只显示一次。创建后请立即复制，并保存在服务端。</span></div>
        </aside>
        <section className="keyCollection" aria-label="账户 API Key">
          <div className="keyCollectionHead"><div><h2>你的 API Keys</h2><p>停用后无法继续调用，历史记录仍会保留。</p></div></div>
          {loading ? <div className="listLoading"><LoaderCircle className="spin" />正在加载 Key…</div> : keys.length === 0 ? <div className="emptyPanel compactEmpty"><KeyRound size={22} /><b>还没有 API Key</b><p>创建 Key 后，即可从服务端调用模型。</p></div> : (
            <div className="keyCardList">
              {keys.map((key) => <article className="keyRow" key={key.id}>
                <div className="keyCardHeading"><div className="keyName"><span className="keyRowIcon"><KeyRound size={16} /></span><b>{key.name}</b></div><span className={`statusBadge ${key.status}`}>{key.status === "active" ? "可用" : key.status === "disabled" ? "已停用" : "已删除"}</span>{key.status === "active" && <button className="quietDanger" disabled={busy} onClick={() => void disableKey(key)}>停用</button>}</div>
                <code className="keyPrefix">{key.keyPrefix}</code>
                <div className="keyMeta"><span>创建于 {timeLabel(key.createdAt)}</span><span>最近使用 {timeLabel(key.lastUsedAt)}</span></div>
              </article>)}
            </div>
          )}
        </section>
      </div>
      <div className="keySafetyNote"><ShieldCheck size={17} /><span>Key 不会写入浏览器本地存储。请勿把它放进网页代码、公开仓库或 URL。</span></div>
      {newSecret && <div className="modalBackdrop" role="presentation"><section className="secretDialog" role="dialog" aria-modal="true" aria-labelledby="secret-title"><button className="modalClose" aria-label="关闭密钥提示" onClick={() => { setNewSecret(""); setNewKeyName(""); setCopied(false); }}><X size={17} /></button><div className="secretIcon"><BadgeCheck size={24} /></div><h2 id="secret-title">保存 API Key</h2><p>「{newKeyName}」的完整 Key 只显示这一次。关闭后无法再查看。</p><div className="secretValue"><code>{newSecret}</code><button onClick={() => void copySecret()} aria-label="复制完整 API Key">{copied ? <Check size={17} /> : <Copy size={17} />}</button></div><div className="inlineNotice"><AlertCircle size={16} />请现在复制并安全保存。</div><button className="button primary secretDone" onClick={() => { setNewSecret(""); setNewKeyName(""); setCopied(false); }}>已安全保存</button></section></div>}
    </section>
  );
}

function usageValueLabel(item: UsageItem) {
  if (item.usageStatus === "unknown") return "真实用量未知";
  if (item.usageStatus === "partial") return "部分用量未知";
  if (item.usageUnit === "tokens") return `${item.usage.inputTokens ?? "—"} 输入 · ${item.usage.outputTokens ?? "—"} 输出 Token`;
  if (item.usageUnit === "images") return `${item.usage.generatedImages ?? "—"} 张图片`;
  if (item.usageUnit === "seconds") return `${item.usage.videoSeconds ?? item.usage.audioSeconds ?? "—"} 秒`;
  return "—";
}

function usageStatusLabel(status: string) {
  if (status === "succeeded") return "成功";
  if (status === "failed") return "失败";
  return status;
}

export function UsagePage() {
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
    <section className="standardPage usagePage">
      <div className="pageTitleRow"><div><h1>额度与用量</h1><p className="pageSubtitle">查看余额、处理中预占和请求用量。</p></div><span className="countBadge">{loading ? "读取中" : `${usage.length} 条记录`}</span></div>
      {error && <div className="inlineError pageAlert" role="alert"><AlertCircle size={16} />{error}<button className="textButton" onClick={() => window.location.reload()}>重新加载</button></div>}
      {wallet?.wallet.reviewRequired && <div className="inlineError pageAlert" role="alert"><AlertCircle size={16} />模型调用已暂停，平台正在核对异常用量{wallet.wallet.reviewReason ? `（${wallet.wallet.reviewReason}）` : ""}</div>}
      <section className="walletOverview" aria-label="账户额度">
        <div className="walletAvailable"><span><Wallet size={20} />可用额度</span><strong>{wallet ? money(wallet.wallet.availableYuan) : loading ? "读取中" : "—"}</strong><small>由平台发放，不支持在线充值</small></div>
        <div className="walletReserve"><span><ArrowDownUp size={18} />预占中</span><strong>{wallet ? money(wallet.wallet.reservedYuan) : loading ? "读取中" : "—"}</strong><small>请求处理中或等待用量核对</small></div>
        <div className="walletRule"><CircleDollarSign size={20} /><div><b>按真实用量结算</b><span>未知用量会保留为待核对，不按零计费。</span></div></div>
      </section>
      <div className="usageBoard">
        <div className="usageMainColumn">
          <section className="usageFilterPanel" aria-label="筛选用量">
            <label>开始日期<input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} /></label>
            <label>结束日期<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} /></label>
            <label>API Key<select value={keyId} onChange={(event) => setKeyId(event.target.value)}><option value="">全部 Key</option>{keys.map((item) => <option key={item.id} value={item.id}>{item.name}{item.status === "disabled" ? "（已停用）" : ""}</option>)}</select></label>
            <label>模型<select value={model} onChange={(event) => setModel(event.target.value)}><option value="">全部模型</option>{models.map((item) => <option key={item.id} value={item.id}>{item.displayName}</option>)}</select></label>
          </section>
          <section className="usageStream" aria-label="模型请求记录">
            <div className="usageStreamHead"><div><h2>请求记录</h2><p>停用的 Key 仍会保留历史记录。</p></div><span>{loading ? "读取中" : `${usage.length} 条`}</span></div>
            {loading ? <div className="listLoading"><LoaderCircle className="spin" />正在加载请求记录…</div> : usage.length === 0 ? <div className="emptyPanel compactEmpty"><BarChart3 size={23} /><b>没有符合条件的记录</b><p>试试其他筛选条件，或在模型调用后再查看。</p></div> : (
              <div className="usageEntries">
                {usage.map((item) => <article className="usageEntry" key={item.id}>
                  <div className="usageEntryTop"><time>{timeLabel(item.createdAt)}</time><span className={`usageStatus ${item.usageStatus}`}>{usageStatusLabel(item.status)}</span></div>
                  <div className="usageEntryTitle"><div><h3>{item.model}</h3><span>{modalityLabels[item.modality as keyof typeof modalityLabels] ?? item.modality}</span></div><b>{keys.find((key) => key.id === item.apiKeyId)?.status === "disabled" ? "已停用 Key" : item.apiKeyName}</b></div>
                  <div className="usageEntryFacts"><span><small>真实用量</small><b>{usageValueLabel(item)}</b></span><span><small>预占金额</small><b>{money(item.reservedYuan)}{item.reservationStatus === "pending_review" && <i>等待核对</i>}</b></span><span><small>实际扣款</small><b>{money(item.billedYuan)}</b></span></div>
                </article>)}
              </div>
            )}
          </section>
        </div>
        <aside className="usageAside">
          <section className="walletLedger"><div className="asideSectionHead"><h2>额度记录</h2></div>{wallet?.ledger.length ? <div className="historyList">{wallet.ledger.map((entry) => <article key={entry.id}><span className={`historyDot ${entry.availableDeltaYuan.startsWith("-") ? "debit" : "credit"}`}><CircleDollarSign size={15} /></span><div><b>{entryLabels[entry.entryType] ?? entry.entryType}</b><small>{entry.reason || "—"} · {timeLabel(entry.createdAt)}</small></div><strong className={entry.availableDeltaYuan.startsWith("-") ? "negative" : "positive"}>{entry.availableDeltaYuan.startsWith("-") ? "" : "+"}{money(entry.availableDeltaYuan)}</strong></article>)}</div> : <div className="emptyPanel miniEmpty"><p>{loading ? "正在读取额度记录…" : "暂无额度变动"}</p></div>}</section>
          <section className="walletPending"><div className="asideSectionHead"><h2>预占记录</h2><p>结果未确认时，预占会继续保留。</p></div>{wallet?.reservations.length ? <div className="historyList">{wallet.reservations.map((item) => <article key={item.id}><span className="historyDot pending"><ArrowDownUp size={15} /></span><div><b>{item.model} · {item.apiKeyName}</b><small>{item.status === "pending_review" ? `待核对${item.reviewReason ? ` · ${item.reviewReason}` : ""}` : "进行中"} · {timeLabel(item.createdAt)}</small></div><strong>{money(item.reservedYuan)}</strong></article>)}</div> : <div className="emptyPanel miniEmpty"><p>{loading ? "正在读取预占…" : "没有待处理预占"}</p></div>}</section>
        </aside>
      </div>
    </section>
  );
}

export function QuickstartPage() {
  const [copied, setCopied] = useState(false);
  const [endpointCopied, setEndpointCopied] = useState(false);
  const [copyError, setCopyError] = useState("");
  const sample = `from openai import OpenAI\n\nclient = OpenAI(\n    base_url="${window.location.origin}/v1",\n    api_key="<YOUR_API_KEY>",\n)\n\nresponse = client.chat.completions.create(\n    model="模型广场中的模型 ID",\n    messages=[{"role": "user", "content": "你好"}],\n)\nprint(response.choices[0].message.content)`;
  async function copy() {
    try { await navigator.clipboard.writeText(sample); setCopied(true); setCopyError(""); window.setTimeout(() => setCopied(false), 1800); }
    catch { setCopied(false); setCopyError("复制失败，请手动选择示例并复制。"); }
  }
  async function copyEndpoint() {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/v1`);
      setEndpointCopied(true);
      setCopyError("");
      window.setTimeout(() => setEndpointCopied(false), 1800);
    } catch {
      setCopyError("复制失败，请手动复制 API 地址。");
    }
  }
  return (
    <section className="standardPage quickstartPage">
      <div className="pageTitleRow"><div><h1>快速接入</h1><p className="pageSubtitle">用 API Key 从服务端调用支持 Chat 的文本模型。</p></div></div>
      <div className="quickstartCanvas">
        <div className="quickstartMain">
          <section className="quickEndpointCard">
            <div><span className="endpointMark"><Code2 size={19} /></span><div><h2>API 地址</h2><p>用于服务端请求</p></div></div>
            <code>{window.location.origin}/v1</code>
            <button className="button secondary" onClick={() => void copyEndpoint()}>{endpointCopied ? "已复制" : "复制地址"}</button>
          </section>
          <section className="codeSample quickCode">
            <div className="codeHead"><span>Python 文本模型示例</span><button aria-label="复制快速接入示例" onClick={() => void copy()}>{copied ? <Check size={17} /> : <Copy size={17} />}</button></div>
            <p className="quickCodeNote">将占位 Key 和模型 ID 替换为你自己的值。</p>
            <pre><code>{sample}</code></pre>
          </section>
          {copyError && <div className="inlineError pageAlert" role="alert">{copyError}</div>}
        </div>
        <aside className="quickstartGuide">
          <h2>接入步骤</h2>
          <article><span>1</span><div><b>选择模型</b><p>确认支持的接口、能力和计价。</p></div></article>
          <article><span>2</span><div><b>创建 API Key</b><p>为不同应用创建单独的 Key。</p></div></article>
          <article><span>3</span><div><b>从服务端调用</b><p>使用业务 Key 鉴权，工作台登录态不能替代它。</p></div></article>
          <div className="quickWarning"><ShieldCheck size={18} /><span>把 Key 保存在服务端，不要写进网页代码、公开仓库或 URL。</span></div>
          <a className="quickDocsLink" href="/workspace/docs/">阅读 API 文档 <span aria-hidden="true">→</span></a>
        </aside>
      </div>
    </section>
  );
}

export function SecurityPage({ account, onLogout }: { account: CustomerAccount; onLogout: () => void }) {
  return (
    <section className="standardPage securityPage">
      <div className="pageTitleRow"><div><h1>账号安全</h1><p className="pageSubtitle">管理登录邮箱与当前会话。</p></div></div>
      <div className="securityLayout">
        <section className="securityIdentityCard">
          <span className="securityCardIcon"><ShieldCheck size={22} /></span>
          <div className="securityIdentity"><small>登录邮箱</small><h2>{account.email}</h2><p>用于登录和接收账户验证邮件。</p></div>
          <span className="verifiedBadge"><CheckCircle2 size={15} />已验证</span>
          <div className="securityBoundary"><div><b>工作台登录</b><span>管理 API Key、额度和调用记录。</span></div><div><b>模型调用 Key</b><span>从服务端发起模型请求，可单独停用。</span></div></div>
        </section>
        <aside className="sessionControl">
          <span className="sessionControlIcon"><LogOut size={19} /></span>
          <h2>退出工作台</h2>
          <p>这会结束当前浏览器中的登录会话。</p>
          <button className="button secondary" onClick={onLogout}><LogOut size={16} />退出登录</button>
        </aside>
      </div>
    </section>
  );
}
