"use client";

import { FormEvent, useEffect, useState } from "react";
import type { AdminApi } from "./admin-api";

type Model = { model: string; displayName: string; modality?: string };
type Rule = { metric: string; dimension: string; unitSize: number; unitPriceYuan: string | null };
type Draft = { model: string; month: string; rules: Rule[]; complete: boolean };
type MeterOperation = { model: string; operation: string; ready: boolean };
type Readiness = { month: string; ready: boolean; operations: MeterOperation[]; cutoverMonth?: string | null };

const names: Record<string, string> = {
  input_tokens: "输入 Token", output_tokens: "输出 Token", image: "图片",
  video_second: "视频秒数", audio_second: "音频秒数", characters: "输入字符",
};

function DraftEditor({ api, model, month, onSaved }: { api: AdminApi; model: string; month: string; onSaved: () => void }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api(`/api/internal/billing/platform-rates/${encodeURIComponent(model)}?month=${encodeURIComponent(month)}`)
      .then((data) => { if (active) setDraft(data.draft as Draft); })
      .catch((caught: unknown) => { if (active) setError(caught instanceof Error ? caught.message : "价目加载失败"); });
    return () => { active = false; };
  }, [api, model, month]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || !password || busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const data = await api(`/api/internal/billing/platform-rates/${encodeURIComponent(model)}`, {
        method: "PUT",
        body: JSON.stringify({ effectiveMonth: month, prices: { rules: draft.rules }, currentPassword: password }),
      });
      setDraft(data.draft as Draft);
      setPassword("");
      setMessage("草稿已保存，尚未影响现有计费。");
      onSaved();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "价目保存失败");
    } finally {
      setBusy(false);
    }
  }

  if (!draft) return error ? <p role="alert">{error}</p> : <p>正在加载价目草稿…</p>;
  return (
    <form onSubmit={save}>
      <p>{draft.complete ? "已填写本草稿所列价格" : "尚有价格未填写"}。留空表示未设置，填写 0 表示免费。</p>
      <fieldset disabled={busy}>
        {draft.rules.map((rule, index) => {
          const label = `${names[rule.metric] || rule.metric}${rule.dimension ? `（${rule.dimension === "input" ? "输入" : rule.dimension === "output" ? "输出" : rule.dimension}）` : ""}`;
          return <label key={`${rule.metric}:${rule.dimension}`}>
            {label}（元 / {rule.unitSize.toLocaleString("zh-CN")}）
            <input aria-label={label} type="number" min="0" step="0.000001" placeholder="未设置" value={rule.unitPriceYuan ?? ""}
              onChange={(event) => {
                const value = event.target.value;
                setDraft((current) => current && ({ ...current, complete: false, rules: current.rules.map((item, i) => i === index ? { ...item, unitPriceYuan: value === "" ? null : value } : item) }));
              }} />
          </label>;
        })}
        {!draft.rules.length && <p>该模型暂无可配置的平台计量单位。</p>}
        <label>当前管理员密码（价目草稿）
          <input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
        <button className="primary" type="submit" disabled={!password || !draft.rules.length}>保存平台价目草稿</button>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </form>
  );
}

function CutoverControl({ api, month, refreshKey }: { api: AdminApi; month: string; refreshKey: number }) {
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api(`/api/internal/billing/platform-rates/cutover?month=${encodeURIComponent(month)}`)
      .then((data) => { if (active) setReadiness(data.readiness as Readiness); })
      .catch((caught: unknown) => { if (active) setError(caught instanceof Error ? caught.message : "切换状态加载失败"); });
    return () => { active = false; };
  }, [api, month, refreshKey]);

  async function schedule(event: FormEvent) {
    event.preventDefault();
    if (!readiness?.ready || !password || busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const data = await api("/api/internal/billing/platform-rates/cutover", {
        method: "POST",
        body: JSON.stringify({ effectiveMonth: month, currentPassword: password }),
      });
      const cutover = data.cutover as { effectiveMonth: string };
      setPassword("");
      setMessage(`已安排从 ${cutover.effectiveMonth} 账期启用平台计量。`);
      setReadiness((current) => current && ({ ...current, cutoverMonth: cutover.effectiveMonth }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "安排切换失败");
    } finally {
      setBusy(false);
    }
  }

  const missing = readiness?.operations.filter((item) => !item.ready) ?? [];
  return <section className="platformMeterCutover" aria-label="平台计量切换">
    <h4>切换平台计量</h4>
    <p>切换后，客户账单和响应 usage 使用同一套平台计量。切换时间不可修改；异常时可单独暂停受影响的模型操作。</p>
    {!readiness ? <p>{error || "正在检查模型规则与价目…"}</p> : <>
      <p role={readiness.ready ? "status" : "alert"}>
        {readiness.cutoverMonth
          ? `已安排从 ${readiness.cutoverMonth} 账期生效。`
          : readiness.ready
            ? `${readiness.operations.length} 个模型操作均已就绪，可安排从 ${month} 账期生效。`
            : `${missing.length} / ${readiness.operations.length} 个模型操作还未就绪。`}
      </p>
      {missing.length > 0 && <ul className="platformMeterMissing">
        {missing.slice(0, 12).map((item) => <li key={`${item.model}:${item.operation}`}>{item.model}  /  {item.operation}</li>)}
        {missing.length > 12 && <li>还有 {missing.length - 12} 项未显示</li>}
      </ul>}
      {!readiness.cutoverMonth && <form onSubmit={schedule}>
        <label>当前管理员密码（安排切换）
          <input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
        <button className="primary" type="submit" disabled={!readiness.ready || !password || busy}>
          {busy ? "正在安排…" : `安排 ${month} 生效`}
        </button>
      </form>}
    </>}
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
  </section>;
}

export default function PlatformRateDrafts({ api, models, initialMonth }: { api: AdminApi; models: Model[]; initialMonth: string }) {
  const [model, setModel] = useState("");
  const [month, setMonth] = useState(initialMonth);
  const [refreshKey, setRefreshKey] = useState(0);
  const selected = models.some((item) => item.model === model) ? model : models[0]?.model || "";
  return <section className="panel platformRateDrafts">
    <h3>平台计量价目草稿</h3>
    <p>为平台计量准备销售价格。草稿保存后不会改变当前计费，正式切换前仍需完成全部计量能力和价目检查。</p>
    <label>模型
      <select value={selected} onChange={(event) => setModel(event.target.value)} disabled={!models.length}>
        {!models.length && <option value="">暂无模型</option>}
        {models.map((item) => <option value={item.model} key={item.model}>{item.displayName}  /  {item.model}</option>)}
      </select>
    </label>
    <label>计划生效账期<input type="month" value={month} onChange={(event) => setMonth(event.target.value)} /></label>
    {selected && month && <DraftEditor key={`${selected}:${month}`} api={api} model={selected} month={month} onSaved={() => setRefreshKey((value) => value + 1)} />}
    {month && <CutoverControl key={`${month}:${refreshKey}`} api={api} month={month} refreshKey={refreshKey} />}
  </section>;
}
