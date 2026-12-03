"use client";

import { AlertTriangle, Check, LoaderCircle, RefreshCw, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import type { AdminApi } from "./admin-api";

type Project = { name: string; displayName: string };
type ApiKey = { id: string; name: string; keyPrefix: string; projectName: string; status: "active" | "disabled" };
type Operation = "inference" | "query" | "cancel";
type Model = {
  model: string;
  displayName: string;
  modality: string;
  limits: Record<Operation, { defaultQps: number; maxQps: number }>;
};
type Override = { keyId: string; projectName: string; model: string; operation: Operation; qps: number };
type RateSettings = { enabled: boolean; overrides: Override[]; models: Model[] };
type MetricPoint = {
  minute: string;
  projectName: string;
  keyId: string;
  model: string;
  operation: Operation;
  allowed: number;
  localRejected: number;
  upstreamRejected: number;
};
type Monitor = { points: MetricPoint[]; complete: boolean; lastFlush?: string | null; error?: string };

const operationLabels: Record<Operation, string> = { inference: "推理", query: "异步查询", cancel: "取消任务" };
const modalityLabels: Record<string, string> = { text: "文本", image: "图片", video: "视频", embedding: "向量", audio: "音频" };

function parseTimestamp(value: string) {
  return new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`);
}

function formatMinute(value: string) {
  const date = parseTimestamp(value);
  return new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(date);
}

function queryString(filters: { project: string; key: string; model: string }) {
  const params = new URLSearchParams();
  if (filters.project) params.set("project", filters.project);
  if (filters.key) params.set("key", filters.key);
  if (filters.model) params.set("model", filters.model);
  const query = params.toString();
  return query ? `?${query}` : "";
}

export default function ModelRateLimitsPanel({
  projects,
  apiKeys,
  adminApi,
}: {
  projects: Project[];
  apiKeys: ApiKey[];
  adminApi: AdminApi;
}) {
  const [settings, setSettings] = useState<RateSettings | null>(null);
  const [monitor, setMonitor] = useState<Monitor | null>(null);
  const [settingsLoading, setSettingsLoading] = useState(true);
  const [monitorLoading, setMonitorLoading] = useState(true);
  const [settingsError, setSettingsError] = useState("");
  const [monitorError, setMonitorError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const [filter, setFilter] = useState({ project: "", key: "", model: "" });
  const [config, setConfig] = useState({ keyId: "", model: "", operation: "inference" as Operation });
  const [qpsDraft, setQpsDraft] = useState<{ selection: string; value: string } | null>(null);

  const loadSettings = useCallback(async () => {
    setSettingsLoading(true);
    setSettingsError("");
    try {
      const data = await adminApi("/api/internal/model-rate/settings");
      const next = data as unknown as RateSettings;
      setSettings(next);
      setConfig((current) => ({
        ...current,
        keyId: current.keyId || apiKeys.find((key) => key.status === "active")?.id || apiKeys[0]?.id || "",
        model: current.model || next.models[0]?.model || "",
      }));
    } catch (caught) {
      setSettingsError(caught instanceof Error ? caught.message : "限流配置加载失败");
    } finally {
      setSettingsLoading(false);
    }
  }, [adminApi, apiKeys]);

  const loadMonitor = useCallback(async () => {
    setMonitorLoading(true);
    setMonitorError("");
    try {
      const data = await adminApi(`/api/internal/model-rate/monitor${queryString(filter)}`);
      setMonitor(data as unknown as Monitor);
    } catch (caught) {
      setMonitor(null);
      setMonitorError(caught instanceof Error ? caught.message : "限流监控加载失败");
    } finally {
      setMonitorLoading(false);
    }
  }, [adminApi, filter]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadSettings(), 0);
    return () => window.clearTimeout(timer);
  }, [loadSettings]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadMonitor(), 0);
    return () => window.clearTimeout(timer);
  }, [loadMonitor]);

  const selectedModel = settings?.models.find((model) => model.model === config.model);
  const limit = selectedModel?.limits[config.operation];
  const activeOverride = settings?.overrides.find((item) => item.keyId === config.keyId && item.model === config.model && item.operation === config.operation);
  const configSelection = `${config.keyId}\u0000${config.model}\u0000${config.operation}`;
  const qpsValue = qpsDraft?.selection === configSelection
    ? qpsDraft.value
    : String(activeOverride?.qps ?? limit?.defaultQps ?? "");

  const filteredKeys = useMemo(() => apiKeys.filter((key) => !filter.project || key.projectName === filter.project), [apiKeys, filter.project]);
  const chart = useMemo(() => {
    const buckets = Array.from({ length: 24 }, (_, index) => ({ hour: index, allowed: 0, localRejected: 0, upstreamRejected: 0 }));
    const end = monitor?.lastFlush ? parseTimestamp(monitor.lastFlush).getTime() : null;
    for (const point of monitor?.points ?? []) {
      const timestamp = parseTimestamp(point.minute).getTime();
      const age = end === null ? 0 : Math.floor((end - timestamp) / 3_600_000);
      if (!Number.isFinite(age) || age < 0 || age >= 24) continue;
      const bucket = buckets[23 - age];
      bucket.allowed += point.allowed;
      bucket.localRejected += point.localRejected;
      bucket.upstreamRejected += point.upstreamRejected;
    }
    const maximum = Math.max(1, ...buckets.map((bucket) => bucket.allowed + bucket.localRejected + bucket.upstreamRejected));
    return { buckets, maximum };
  }, [monitor]);
  const totals = useMemo(() => (monitor?.points ?? []).reduce((result, point) => ({
    allowed: result.allowed + point.allowed,
    localRejected: result.localRejected + point.localRejected,
    upstreamRejected: result.upstreamRejected + point.upstreamRejected,
  }), { allowed: 0, localRejected: 0, upstreamRejected: 0 }), [monitor]);

  async function toggleEnabled() {
    if (!settings) return;
    setSaving(true);
    setSaveError("");
    try {
      const data = await adminApi("/api/internal/model-rate/settings", { method: "PUT", body: JSON.stringify({ enabled: !settings.enabled }) });
      setSettings({ ...settings, enabled: data.enabled === true });
    } catch (caught) {
      setSaveError(caught instanceof Error ? caught.message : "限流开关保存失败");
    } finally {
      setSaving(false);
    }
  }

  async function saveOverride(qps: number | null) {
    if (!selectedModel || !config.keyId) return;
    setSaving(true);
    setSaveError("");
    try {
      await adminApi("/api/internal/model-rate/override", {
        method: "PUT",
        body: JSON.stringify({ keyId: config.keyId, model: config.model, operation: config.operation, qps }),
      });
      await loadSettings();
      setQpsDraft(null);
    } catch (caught) {
      setSaveError(caught instanceof Error ? caught.message : "模型限流值保存失败");
    } finally {
      setSaving(false);
    }
  }

  const recentPoints = [...(monitor?.points ?? [])].sort((left, right) => right.minute.localeCompare(left.minute)).slice(0, 12);
  const keyLabel = (keyId: string) => {
    const key = apiKeys.find((item) => item.id === keyId);
    return key ? `${key.name} · ${key.keyPrefix}` : keyId;
  };

  return <main className="content modelRateConsole">
    <section className="pageIntro">
      <div><h2>模型请求保护</h2><p>按项目 API Key 和模型单独计数；当前限流进程内生效，监控保留 30 天。</p></div>
      <button type="button" className="secondary" onClick={() => { void loadSettings(); void loadMonitor(); }} disabled={settingsLoading || monitorLoading} aria-label="刷新模型限流数据"><RefreshCw size={15} />刷新</button>
    </section>

    {settingsError && <div className="rateError" role="alert"><AlertTriangle size={16} />{settingsError}<button type="button" className="secondary" onClick={() => void loadSettings()}>重试</button></div>}
    {settingsLoading && <div className="emptyRow" role="status"><LoaderCircle size={16} className="spin" />正在加载限流配置…</div>}
    {!settingsLoading && settings && <>
      <section className="panel ratePolicyCard" aria-labelledby="model-rate-policy-title">
        <div className="panelHead"><div><p className="eyebrow">全局策略</p><h2 id="model-rate-policy-title">模型限流总开关</h2><p>关闭后模型请求不受本地 QPS 限制；认证、项目模型权限和既有额度规则仍按原流程执行。</p></div>
          <button type="button" className={`rateToggle ${settings.enabled ? "enabled" : ""}`} aria-pressed={settings.enabled} disabled={saving} onClick={() => void toggleEnabled()}>
            <span className="rateToggleDot" />{saving ? "保存中…" : settings.enabled ? "已开启" : "已关闭"}
          </button>
        </div>
        {saveError && <div className="rateInlineError" role="alert">{saveError}</div>}
      </section>

      <section className="panel rateEditCard" aria-labelledby="model-rate-edit-title">
        <div className="panelHead"><div><p className="eyebrow">Key 级配置</p><h2 id="model-rate-edit-title">设置单个 Key 的模型速率</h2><p>留空默认值由系统按模型类型设置。管理员可在硬上限内调整，更新后立即生效。</p></div></div>
        <div className="rateEditGrid">
          <label>API Key
            <select className="inlineSelect" value={config.keyId} onChange={(event) => setConfig((current) => ({ ...current, keyId: event.target.value }))}>
              {apiKeys.map((key) => <option key={key.id} value={key.id}>{key.projectName} · {key.name} · {key.keyPrefix}{key.status === "disabled" ? "（已停用）" : ""}</option>)}
            </select>
          </label>
          <label>模型
            <select className="inlineSelect" value={config.model} onChange={(event) => setConfig((current) => ({ ...current, model: event.target.value }))}>
              {settings.models.map((model) => <option key={model.model} value={model.model}>{model.displayName} · {modalityLabels[model.modality] || model.modality}</option>)}
            </select>
          </label>
          <label>操作
            <select className="inlineSelect" value={config.operation} onChange={(event) => setConfig((current) => ({ ...current, operation: event.target.value as Operation }))}>
              {Object.entries(operationLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label>允许请求数（QPS）
            <input aria-label="允许请求数（QPS）" type="number" min={1} max={limit?.maxQps ?? 1} step={1} value={qpsValue} disabled={!limit || saving} onChange={(event) => setQpsDraft({ selection: configSelection, value: event.target.value })} />
            {limit && <small>当前生效 {activeOverride?.qps ?? limit.defaultQps} QPS · 默认 {limit.defaultQps} · 硬上限 {limit.maxQps}</small>}
          </label>
        </div>
        {!apiKeys.length && <div className="emptyRow">暂无 API Key，创建项目 Key 后可配置限流。</div>}
        {!settings.models.length && <div className="emptyRow">当前没有已启用的模型可配置。</div>}
        {saveError && <div className="rateInlineError" role="alert">{saveError}</div>}
        <div className="rateEditActions">
          {activeOverride && <button type="button" className="secondary" disabled={saving} onClick={() => void saveOverride(null)}>恢复模型默认值</button>}
          <button type="button" className="primary" disabled={saving || !config.keyId || !limit || !/^\d+$/.test(qpsValue) || Number(qpsValue) < 1 || Number(qpsValue) > limit.maxQps} onClick={() => void saveOverride(Number(qpsValue))}>{saving ? <><LoaderCircle size={15} className="spin" />保存中</> : <><Check size={15} />保存限流值</>}</button>
        </div>
      </section>

      <section className="panel rateMonitorCard" aria-labelledby="model-rate-monitor-title">
        <div className="panelHead"><div><p className="eyebrow">最近 24 小时</p><h2 id="model-rate-monitor-title">请求与拒绝趋势</h2><p>{monitor?.lastFlush ? `最后刷新 ${formatMinute(monitor.lastFlush)}` : "监控按分钟聚合并异步写入"}</p></div></div>
        <div className="rateFilters">
          <label>项目<select className="inlineSelect" value={filter.project} onChange={(event) => setFilter((current) => ({ ...current, project: event.target.value, key: "" }))}><option value="">全部项目</option>{projects.map((project) => <option key={project.name} value={project.name}>{project.displayName} · {project.name}</option>)}</select></label>
          <label>API Key<select className="inlineSelect" value={filter.key} onChange={(event) => setFilter((current) => ({ ...current, key: event.target.value }))}><option value="">全部 Key</option>{filteredKeys.map((key) => <option key={key.id} value={key.id}>{key.name} · {key.keyPrefix}</option>)}</select></label>
          <label>模型<select className="inlineSelect" value={filter.model} onChange={(event) => setFilter((current) => ({ ...current, model: event.target.value }))}><option value="">全部模型</option>{settings.models.map((model) => <option key={model.model} value={model.model}>{model.displayName}</option>)}</select></label>
        </div>
        {monitorError && <div className="rateError" role="alert"><AlertTriangle size={16} />{monitorError}<button type="button" className="secondary" onClick={() => void loadMonitor()}>重试</button></div>}
        {monitor?.error === "monitor_unavailable" && <div className="rateError" role="alert"><AlertTriangle size={16} />监控暂时不可用，模型请求仍可正常处理。</div>}
        {monitor?.complete === false && <div className="rateWarning" role="status"><AlertTriangle size={15} />监控存在采集缺口；限流仍正常执行，缺失期间的统计无法恢复。</div>}
        {monitorLoading ? <div className="emptyRow" role="status"><LoaderCircle size={16} className="spin" />正在加载监控数据…</div> : monitor && !monitor.error && <>
          <div className="rateTotals">
            <div><span>已放行</span><b>{totals.allowed.toLocaleString("zh-CN")}</b></div>
            <div><span>本地限流拒绝</span><b>{totals.localRejected.toLocaleString("zh-CN")}</b></div>
            <div><span>上游 429</span><b>{totals.upstreamRejected.toLocaleString("zh-CN")}</b></div>
          </div>
          <div className="rateChart" role="img" aria-label="最近24小时模型请求趋势，每柱一小时">
            {chart.buckets.map((bucket, index) => {
              const total = bucket.allowed + bucket.localRejected + bucket.upstreamRejected;
              const scale = total / chart.maximum;
              const allowedPercent = total ? bucket.allowed / total * 100 : 0;
              const localPercent = total ? bucket.localRejected / total * 100 : 0;
              const upstreamPercent = total ? bucket.upstreamRejected / total * 100 : 0;
              return <div className="rateChartColumn" key={index} title={`${23 - index} 小时前：放行 ${bucket.allowed}，本地拒绝 ${bucket.localRejected}，上游429 ${bucket.upstreamRejected}`}>
                <div className="rateChartTrack"><i style={{ height: `${Math.max(total ? 4 : 0, scale * 100)}%` }}><b style={{ height: `${allowedPercent}%` }} /><em style={{ height: `${localPercent}%` }} /><small style={{ height: `${upstreamPercent}%` }} /></i></div>
                <small>{index % 4 === 0 ? `${23 - index}h` : ""}</small>
              </div>;
            })}
          </div>
          <div className="rateLegend"><span><i className="allowed" />已放行</span><span><i className="rejected" />本地限流</span><span><i className="upstream" />上游 429</span></div>
          {!recentPoints.length && <div className="emptyRow">最近 24 小时暂无模型请求数据。</div>}
          {!!recentPoints.length && <div className="dataTable rateDetailTable">
            <div className="tableRow tableHead"><span>分钟</span><span>项目 / Key</span><span>模型与操作</span><span>放行</span><span>本地拒绝</span><span>上游 429</span></div>
            {recentPoints.map((point, index) => <div className="tableRow" key={`${point.minute}:${point.keyId}:${point.model}:${point.operation}:${index}`}>
              <span>{formatMinute(point.minute)}</span><span><b>{point.projectName}</b><small>{keyLabel(point.keyId)}</small></span><span><b>{point.model}</b><small>{operationLabels[point.operation]}</small></span><span>{point.allowed}</span><span>{point.localRejected}</span><span>{point.upstreamRejected}</span>
            </div>)}
          </div>}
        </>}
      </section>
      <p className="rateScopeNote"><ShieldCheck size={14} />速率以单进程内存计数，重启后从满桶开始；该功能不等同于供应商账号级配额。</p>
    </>}
  </main>;
}
