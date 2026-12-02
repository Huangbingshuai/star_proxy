"use client";

import {
  Activity,
  AudioLines,
  Bot,
  Boxes,
  Check,
  CloudCog,
  Image as ImageIcon,
  KeyRound,
  MessageSquareText,
  Network,
  RefreshCw,
  Route,
  ServerCog,
  ShieldCheck,
  Video,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import type { AdminApi } from "./admin-api";
import ModelCatalogFilters from "./model-catalog-filters";
import { getModelIconPath } from "./model-icon-library";

type Project = { name: string; displayName: string };
type ApiKey = {
  id: string;
  name: string;
  projectName: string;
  keyPrefix: string;
  status: string;
};
type CatalogModel = {
  id: string;
  displayName: string;
  provider: string;
  manufacturer?: string | null;
  providers?: string[];
  modality: string;
  enabled: boolean;
};
type Channel = {
  id: string;
  projectName: string;
  name: string;
  provider: string;
  status: string;
};
type ProjectModel = {
  model: string;
  displayName: string;
  provider: string;
  manufacturer?: string | null;
  version?: number;
  channels?: GroupChannel[];
  providers?: string[];
  upstreamModels?: Record<string, string>;
  channelMetering?: Record<string, { status: "compatible" | "unknown" | "incompatible"; message: string; missingMetrics: string[] }>;
  modality: string;
  channelId?: string | null;
  channelName?: string | null;
  upstreamModel?: string | null;
  enabled: boolean;
};
type GroupChannel = { channelId: string; name: string; provider: string; status: string; weight: number; primary: boolean };
type Usage = {
  id: string;
  projectName: string;
  apiKeyId: string;
  model: string;
  provider: string;
  status: string;
  inputTokens?: number | null;
  outputTokens?: number | null;
  generatedImages?: number | null;
  videoSeconds?: number | null;
  inputCharacters?: number | null;
  audioSeconds?: number | null;
  createdAt: string;
};
type Task = {
  id: string;
  object: string;
  model: string;
  status: string;
  progress?: number;
  created_at: string | number;
};

const providerLabel: Record<string, string> = {
  openai: "OpenAI",
  deepseek: "DeepSeek 官方",
  maxmodel: "MaxModel",
  modeltop: "ModelTop",
  vega: "Vega（腾讯云点播）",
  volcengine_ark: "火山方舟",
  byteplus_modelark: "BytePlus ModelArk（海外）",
  volcengine_speech: "豆包语音",
  aliyun_bailian: "阿里百炼",
  minimax: "MiniMax",
};
const manufacturerLabel: Record<string, string> = { bytedance: "字节跳动", deepseek: "DeepSeek", zhipu: "智谱", openai: "OpenAI", tencent: "腾讯", alibaba: "阿里巴巴", minimax: "MiniMax" };
const modalityLabel: Record<string, string> = {
  text: "文本",
  image: "图片",
  video: "视频",
  embedding: "向量",
  audio: "音频",
};

function ModelGlyph({
  modality,
  size = 20,
}: {
  modality: string;
  size?: number;
}) {
  if (modality === "image") return <ImageIcon size={size} />;
  if (modality === "video") return <Video size={size} />;
  if (modality === "embedding") return <Network size={size} />;
  if (modality === "audio") return <AudioLines size={size} />;
  return <MessageSquareText size={size} />;
}

function ModelBrandIcon({
  model,
  name,
  size = 28,
}: {
  model: string;
  name: string;
  size?: number;
}) {
  const icon = getModelIconPath(model);
  if (!icon) return <Bot aria-hidden="true" size={size} />;
  return <img src={icon} width={size} height={size} alt={`${name} 图标`} />;
}

export default function ModelRelayPanel({
  projects,
  apiKeys,
  adminApi,
}: {
  projects: Project[];
  apiKeys: ApiKey[];
  adminApi: AdminApi;
}) {
  const [projectName, setProjectName] = useState(projects[0]?.name || "");
  const [catalog, setCatalog] = useState<CatalogModel[]>([]);
  const [channels, setChannels] = useState<Channel[]>([]);
  const [models, setModels] = useState<ProjectModel[]>([]);
  const [usage, setUsage] = useState<Usage[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [modelFilter, setModelFilter] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [catalogProvider, setCatalogProvider] = useState("");
  const [catalogModality, setCatalogModality] = useState("");
  const [catalogSearch, setCatalogSearch] = useState("");
  const [startTime, setStartTime] = useState("");
  const [endTime, setEndTime] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [editingModel, setEditingModel] = useState<ProjectModel | null>(null);
  const [draftChannels, setDraftChannels] = useState<GroupChannel[]>([]);
  const [dialogError, setDialogError] = useState("");

  const activeProjectName = projects.some((item) => item.name === projectName)
    ? projectName
    : projects[0]?.name || "";
  const projectKeys = useMemo(
    () => apiKeys.filter((item) => item.projectName === activeProjectName),
    [apiKeys, activeProjectName],
  );
  const enabledModelCount = models.filter((item) => item.enabled).length;
  const filteredModels = useMemo(() => {
    const needle = catalogSearch.trim().toLowerCase();
    return models.filter((model) => {
      if (catalogProvider && (model.manufacturer || model.provider) !== catalogProvider) return false;
      if (catalogModality && model.modality !== catalogModality) return false;
      return (
        !needle ||
        model.displayName.toLowerCase().includes(needle) ||
        model.model.toLowerCase().includes(needle)
      );
    });
  }, [catalogModality, catalogProvider, catalogSearch, models]);

  const loadProject = useCallback(async () => {
    if (!activeProjectName) {
      setLoading(true);
      setError("");
      try {
        const data = await adminApi("/api/internal/model/catalog");
        const items = (data.models ?? []) as CatalogModel[];
        setCatalog(items);
        setModels(items.map((item) => ({ model: item.id, displayName: item.displayName, provider: item.provider,
          manufacturer: item.manufacturer, providers: item.providers, modality: item.modality, enabled: false })));
        setChannels([]);
        setUsage([]);
        setTasks([]);
      } catch (caught) {
        setError(caught instanceof Error ? caught.message : "模型目录加载失败");
      } finally {
        setLoading(false);
      }
      return;
    }
    setLoading(true);
    setError("");
    try {
      const usageQuery = new URLSearchParams({
        projectName: activeProjectName,
        limit: "200",
      });
      if (modelFilter) usageQuery.set("model", modelFilter);
      if (providerFilter) usageQuery.set("provider", providerFilter);
      if (startTime) usageQuery.set("start", startTime);
      if (endTime) usageQuery.set("end", endTime);
      const [catalogData, channelData, modelData, usageData, taskData] =
        await Promise.all([
          adminApi("/api/internal/model/catalog"),
          adminApi(
            `/api/internal/provider/channels?projectName=${encodeURIComponent(activeProjectName)}`,
          ),
          adminApi(
            `/api/internal/project/${encodeURIComponent(activeProjectName)}/models`,
          ),
          adminApi(`/api/internal/inference/usage?${usageQuery.toString()}`),
          adminApi(
            `/api/internal/inference/tasks?projectName=${encodeURIComponent(activeProjectName)}&limit=100`,
          ),
        ]);
      setCatalog((catalogData.models ?? []) as CatalogModel[]);
      setChannels((channelData.channels ?? []) as Channel[]);
      setModels((modelData.models ?? []) as ProjectModel[]);
      setUsage((usageData.usage ?? []) as Usage[]);
      setTasks((taskData.tasks ?? []) as Task[]);
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "项目模型配置加载失败",
      );
    } finally {
      setLoading(false);
    }
  }, [
    activeProjectName,
    adminApi,
    endTime,
    modelFilter,
    providerFilter,
    startTime,
  ]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadProject(), 0);
    return () => window.clearTimeout(timer);
  }, [loadProject]);

  function openChannelEditor(model: ProjectModel) {
    setDialogError("");
    setDraftChannels((model.channels ?? []).map((item) => ({ ...item })));
    setEditingModel(model);
  }

  async function saveGroup(model: ProjectModel, group: GroupChannel[], enabled: boolean) {
    setBusy(`project-model:${model.model}`);
    setError("");
    setDialogError("");
    try {
      const data = await adminApi(`/api/internal/project/${encodeURIComponent(activeProjectName)}/models/${encodeURIComponent(model.model)}/channels`, {
        method: "PUT",
        body: JSON.stringify({ version: model.version ?? 0, enabled, channels: group.map(({channelId, weight, primary}) => ({channelId, weight, primary})) }),
      });
      const updated = data.model as ProjectModel;
      setModels((current) => current.map((item) => item.model === model.model ? updated : item));
      setEditingModel(null);
      setMessage(`${model.model} 配置已保存`);
    } catch (caught) {
      const detail = caught instanceof Error ? caught.message : "渠道配置保存失败";
      if (editingModel) setDialogError(detail); else setError(detail);
    } finally {
      setBusy("");
    }
  }

  function changeModelEnabled(model: ProjectModel, enabled: boolean) {
    const members = model.channels ?? [];
    if (!members.length) { openChannelEditor(model); return; }
    void saveGroup(model, members, enabled);
  }

  return (
    <div className="content modelRelayPanel">
      <section className="panel relayIntro">
        <div className="relayIntroCopy">
          <span>
            <CloudCog size={22} />
          </span>
          <div>
            <small>MODEL ROUTER</small>
            <h3>多供应商模型中转</h3>
            <p>
              为项目统一启用模型能力，项目下所有有效业务 Key 自动共享相同权限。
            </p>
          </div>
        </div>
        <label>
          <span>当前客户项目</span>
          <select
            value={activeProjectName}
            onChange={(event) => setProjectName(event.target.value)}
          >
            {!projects.length && <option value="">暂无客户项目</option>}
            {projects.map((project) => (
              <option key={project.name} value={project.name}>
                {project.displayName} · {project.name}
              </option>
            ))}
          </select>
        </label>
      </section>
      {!activeProjectName && <div className="note" role="status">尚无客户项目。下方展示只读模型目录，请先在“项目”中创建项目后配置渠道。</div>}
      {editingModel && <div className="modalBackdrop"><section className="modal channelGroupModal" role="dialog" aria-modal="true" aria-labelledby="channel-group-title">
        <header><h2 id="channel-group-title">配置模型渠道 · {editingModel.displayName}</h2><button type="button" aria-label="关闭" onClick={() => setEditingModel(null)}>×</button></header>
        <div className="channelGroupBody">
          <p className="channelGroupNotice">当前仅主渠道处理新请求；权重暂不参与分配，主渠道不可用时不会自动切换。</p>
          {dialogError && <div className="formError" role="alert">{dialogError}</div>}
          {channels.filter((channel) => (editingModel.providers ?? [editingModel.provider]).includes(channel.provider)).map((channel) => {
            const member = draftChannels.find((item) => item.channelId === channel.id);
            return <div className="channelGroupRow" key={channel.id}>
              <label><input type="checkbox" aria-label={`添加${channel.name}`} checked={!!member} disabled={channel.status !== "active" && !member} onChange={(event) => setDraftChannels((current) => event.target.checked ? [...current, {channelId:channel.id,name:channel.name,provider:channel.provider,status:channel.status,weight:1,primary:current.length === 0}] : current.filter((item) => item.channelId !== channel.id))} /> <b>{channel.name}</b><small>{providerLabel[channel.provider] || channel.provider} · {channel.status === "active" ? "可用" : "不可用"}</small><small>{editingModel.channelMetering?.[channel.provider]?.message || "计量兼容性未知，缺失时待核算"}{editingModel.channelMetering?.[channel.provider]?.missingMetrics.length ? `（${editingModel.channelMetering[channel.provider].missingMetrics.join("、")}）` : ""}</small></label>
              {member && <><label>权重<input aria-label={`${channel.name}权重`} type="number" min="1" max="10000" value={member.weight || ""} onChange={(event) => setDraftChannels((current) => current.map((item) => item.channelId === channel.id ? {...item, weight:Number(event.target.value)} : item))} /></label>
              <label><input type="radio" aria-label={`${channel.name}设为主渠道`} name="primary-channel" checked={member.primary} onChange={() => setDraftChannels((current) => current.map((item) => ({...item, primary:item.channelId === channel.id})))} /> 主渠道</label></>}
            </div>;
          })}
          {!channels.some((channel) => (editingModel.providers ?? [editingModel.provider]).includes(channel.provider)) && <p className="emptyRow">暂无支持此模型的项目渠道，请联系超级管理员创建。</p>}
        </div>
        <footer className="channelGroupFooter"><button type="button" className="secondary" onClick={() => setEditingModel(null)}>取消</button><button type="button" className="primary" disabled={busy === `project-model:${editingModel.model}`} onClick={() => { if (!draftChannels.length || draftChannels.filter((item) => item.primary).length !== 1 || draftChannels.some((item) => !Number.isInteger(item.weight) || item.weight < 1 || item.weight > 10000)) { setDialogError("请选择渠道、指定一个主渠道，并填写 1–10000 的整数权重。"); return; } void saveGroup(editingModel,draftChannels,editingModel.enabled); }}>保存配置</button></footer>
      </section></div>}
      {error && <div className="errorBanner">{error}</div>}
      {message && (
        <div className="successBanner">
          <Check size={16} />
          {message}
        </div>
      )}

      <section className="relaySummary" aria-label="模型中转概览">
        <article>
          <span className="coral">
            <Route size={19} />
          </span>
          <div>
            <small>已绑定模型</small>
            <b>
              {enabledModelCount}
              <em> / {models.length}</em>
            </b>
          </div>
        </article>
        <article>
          <span className="cyan">
            <ServerCog size={19} />
          </span>
          <div>
            <small>可用渠道</small>
            <b>
              {channels.filter((item) => item.status === "active").length}
              <em> 个</em>
            </b>
          </div>
        </article>
        <article>
          <span className="amber">
            <KeyRound size={19} />
          </span>
          <div>
            <small>项目业务 Key</small>
            <b>
              {projectKeys.length}
              <em> 枚</em>
            </b>
          </div>
        </article>
        <article>
          <span className="purple">
            <ShieldCheck size={19} />
          </span>
          <div>
            <small>权限范围</small>
            <b>
              项目级<em> 全部 Key</em>
            </b>
          </div>
        </article>
      </section>

      <section className="panel relayCatalogPanel">
        <div className="panelHead">
          <div>
            <div className="relaySectionLabel">
              <Boxes size={14} />
              模型目录
            </div>
            <h3>项目模型绑定</h3>
            <p>
              按项目为模型配置渠道组并指定主渠道；权重暂不参与请求分配。
            </p>
          </div>
        </div>
        <ModelCatalogFilters
          items={models.map((model) => ({ ...model, provider: model.manufacturer || model.provider }))}
          provider={catalogProvider}
          modality={catalogModality}
          search={catalogSearch}
          onProviderChange={setCatalogProvider}
          onModalityChange={setCatalogModality}
          onSearchChange={setCatalogSearch}
          providerLabels={{ ...providerLabel, ...manufacturerLabel }}
          modalityLabels={modalityLabel}
          resultCount={filteredModels.length}
          searchLabel="搜索项目模型"
        />
        <div className="relayModelTable">
          <div className="relayModelTableHead">
            <span>模型</span>
            <span>类型</span>
            <span>渠道组</span>
            <span>当前主渠道</span>
            <span>状态</span>
          </div>
          {filteredModels.map((model) => {
            const candidates = channels.filter(
              (channel) =>
                (model.providers ?? [model.provider]).includes(channel.provider) &&
                channel.status === "active",
            );
            return (
              <article
                key={model.model}
                className={`relayModelTableRow ${model.enabled ? "enabled" : "disabled"}`}
              >
                <div className="relayModelCell">
                  <span
                    className={`relayModelIcon brand ${model.modality}`}
                    data-model={model.model}
                  >
                    <ModelBrandIcon
                      model={model.model}
                      name={model.displayName}
                      size={30}
                    />
                  </span>
                  <div className="relayModelIdentity">
                    <b>{model.model}</b>
                    <small>
                      {manufacturerLabel[model.manufacturer || ""] || providerLabel[model.provider] || model.provider}
                    </small>
                  </div>
                </div>
                <span className={`relayTypePill ${model.modality}`}>
                  <ModelGlyph modality={model.modality} size={13} />
                  {modalityLabel[model.modality] || model.modality}
                </span>
                <div className="relayInlineControl">
                  <button type="button" className="secondary" aria-label={`配置${model.displayName}渠道`} onClick={() => openChannelEditor(model)} disabled={!activeProjectName || busy === `project-model:${model.model}`}>
                    {(model.channels?.length ?? 0) ? `${model.channels?.length} 个渠道 · 配置` : "配置渠道"}
                  </button>
                  {!candidates.length && <small>暂无可用渠道</small>}
                </div>
                <div className="relayFixedModel">
                  <b>{model.channelName || "未配置"}</b>
                  <small>{providerLabel[model.provider] || model.provider}</small>
                </div>
                <label className="relaySwitch">
                  <input
                    aria-label={`启用${model.displayName}`}
                    type="checkbox"
                    checked={model.enabled}
                    disabled={!activeProjectName || busy === `project-model:${model.model}`}
                    onChange={(event) =>
                      changeModelEnabled(model, event.target.checked)
                    }
                  />
                  <span aria-hidden="true">
                    <i />
                  </span>
                  <em>
                    {busy === `project-model:${model.model}`
                      ? "保存中"
                      : model.enabled
                        ? "已启用"
                        : "未启用"}
                  </em>
                </label>
              </article>
            );
          })}
          {!loading && catalog.length > 0 && models.length === 0 && (
            <div className="emptyRow">
              目录已加载，但项目模型状态为空，请刷新重试。
            </div>
          )}
          {!loading && models.length > 0 && filteredModels.length === 0 && (
            <div className="emptyRow">没有符合当前筛选条件的模型。</div>
          )}
        </div>
      </section>

      <section className="panel relayUsagePanel">
        <div className="panelHead">
          <div>
            <div className="relaySectionLabel">
              <Activity size={14} />
              可观测性
            </div>
            <h3>中转用量与任务</h3>
            <p>
              只记录供应商真实返回的 Token、图片数和视频时长；未知值保持为空。
            </p>
          </div>
          <button
            className="iconButton"
            onClick={() => void loadProject()}
            disabled={loading}
            aria-label="刷新中转用量"
          >
            <RefreshCw size={16} className={loading ? "spin" : ""} />
          </button>
        </div>
        <div className="relayFilters">
          <select
            aria-label="按模型筛选"
            value={modelFilter}
            onChange={(event) => setModelFilter(event.target.value)}
          >
            <option value="">全部模型</option>
            {catalog.map((model) => (
              <option key={model.id} value={model.id}>
                {model.displayName}
              </option>
            ))}
          </select>
          <select
            aria-label="按供应商筛选"
            value={providerFilter}
            onChange={(event) => setProviderFilter(event.target.value)}
          >
            <option value="">全部供应商</option>
            {Object.entries(providerLabel).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <input
            aria-label="用量开始时间"
            type="datetime-local"
            value={startTime}
            onChange={(event) => setStartTime(event.target.value)}
          />
          <input
            aria-label="用量结束时间"
            type="datetime-local"
            value={endTime}
            onChange={(event) => setEndTime(event.target.value)}
          />
        </div>
        <div className="dataTable relayUsageTable">
          <div className="tableRow tableHead">
            <span>时间</span>
            <span>模型 / 供应商</span>
            <span>业务 Key</span>
            <span>真实用量</span>
            <span>状态</span>
          </div>
          {usage.map((item) => (
            <div className="tableRow" key={item.id}>
              <span>{item.createdAt}</span>
              <div>
                <b>{item.model}</b>
                <small>{providerLabel[item.provider] || item.provider}</small>
              </div>
              <code>
                {apiKeys.find((key) => key.id === item.apiKeyId)?.name ||
                  item.apiKeyId.slice(0, 8)}
              </code>
              <span>
                {item.inputTokens != null || item.outputTokens != null
                  ? `${item.inputTokens ?? "—"} / ${item.outputTokens ?? "—"} tokens`
                  : item.generatedImages != null
                    ? `${item.generatedImages} 张图片`
                    : item.videoSeconds != null
                      ? `${item.videoSeconds} 秒视频`
                      : item.inputCharacters != null
                        ? `${item.inputCharacters} 字符`
                        : item.audioSeconds != null
                          ? `${item.audioSeconds} 秒音频`
                          : "未返回"}
              </span>
              <i className={item.status}>{item.status}</i>
            </div>
          ))}
          {!loading && !usage.length && (
            <div className="emptyRow">当前筛选条件下暂无中转用量。</div>
          )}
        </div>
        <div className="relayTaskStrip">
          <Activity size={15} />
          <span>最近任务</span>
          {tasks.slice(0, 8).map((task) => (
            <code key={task.id}>
              {task.model} · {task.status}
              {task.progress != null ? ` ${task.progress}%` : ""}
            </code>
          ))}
          {!tasks.length && <small>暂无异步任务</small>}
        </div>
      </section>
    </div>
  );
}
