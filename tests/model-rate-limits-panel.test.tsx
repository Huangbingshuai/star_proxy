import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { AdminApi } from "../app/admin-api";
import ModelRateLimitsPanel from "../app/model-rate-limits-panel";

const projects = [{ name: "customer_a", displayName: "客户 A" }];
const apiKeys = [{ id: "key-a", name: "生产 Key", keyPrefix: "vap_live_a…", projectName: "customer_a", status: "active" as const }];
const settings = {
  enabled: true,
  overrides: [],
  models: [{ model: "glm-5.2", displayName: "GLM 5.2", modality: "text", limits: {
    inference: { defaultQps: 5, maxQps: 50 }, query: { defaultQps: 5, maxQps: 20 }, cancel: { defaultQps: 2, maxQps: 20 },
  } }],
};

function createAdminApi(overrides: { monitor?: Record<string, unknown>; monitorError?: string } = {}) {
  return vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/internal/model-rate/settings" && !init?.method) return settings;
    if (path.startsWith("/api/internal/model-rate/monitor")) {
      if (overrides.monitorError) throw new Error(overrides.monitorError);
      return overrides.monitor ?? { points: [], complete: true, lastFlush: "2026-12-03T10:00:00Z" };
    }
    if (path === "/api/internal/model-rate/settings" && init?.method === "PUT") return { enabled: JSON.parse(String(init.body)).enabled };
    if (path === "/api/internal/model-rate/override") return { keyId: "key-a", model: "glm-5.2", operation: "inference", qps: 8 };
    return {};
  }) as unknown as AdminApi;
}

describe("ModelRateLimitsPanel", () => {
  it("shows model defaults, allows a bounded per-Key override, and toggles the global switch", async () => {
    const adminApi = createAdminApi();
    render(<ModelRateLimitsPanel projects={projects} apiKeys={apiKeys} adminApi={adminApi} />);

    expect(await screen.findByText("最近 24 小时暂无模型请求数据。")).toBeInTheDocument();
    expect(screen.getByText("当前生效 5 QPS · 默认 5 · 硬上限 50")).toBeInTheDocument();

    const qps = screen.getByRole("spinbutton", { name: "允许请求数（QPS）" });
    fireEvent.change(qps, { target: { value: "51" } });
    expect(screen.getByRole("button", { name: "保存限流值" })).toBeDisabled();
    fireEvent.change(qps, { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "保存限流值" }));
    await waitFor(() => expect(adminApi).toHaveBeenCalledWith("/api/internal/model-rate/override", expect.objectContaining({
      method: "PUT",
      body: JSON.stringify({ keyId: "key-a", model: "glm-5.2", operation: "inference", qps: 8 }),
    })));

    fireEvent.click(screen.getByRole("button", { name: "已开启" }));
    await waitFor(() => expect(adminApi).toHaveBeenCalledWith("/api/internal/model-rate/settings", expect.objectContaining({
      method: "PUT", body: JSON.stringify({ enabled: false }),
    })));
  });

  it("shows a monitoring gap and handles an empty Key list", async () => {
    const adminApi = createAdminApi({ monitor: { points: [], complete: false, lastFlush: null } });
    render(<ModelRateLimitsPanel projects={projects} apiKeys={[]} adminApi={adminApi} />);

    expect(await screen.findByText("监控存在采集缺口；限流仍正常执行，缺失期间的统计无法恢复。")).toBeInTheDocument();
    expect(screen.getByText("暂无 API Key，创建项目 Key 后可配置限流。")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "保存限流值" })).toBeDisabled();
  });

  it("reports monitoring errors without hiding the limit controls", async () => {
    const adminApi = createAdminApi({ monitorError: "监控服务暂不可用" });
    render(<ModelRateLimitsPanel projects={projects} apiKeys={apiKeys} adminApi={adminApi} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("监控服务暂不可用");
    expect(screen.getByRole("button", { name: "已开启" })).toBeInTheDocument();
  });

  it("renders monitor timestamps with UTC offsets", async () => {
    const adminApi = createAdminApi({ monitor: { complete: true, lastFlush: "2026-12-03T10:01:00+00:00", points: [{ minute: "2026-12-03T10:00:00+00:00", projectName: "customer_a", keyId: "key-a", model: "glm-5.2", operation: "inference", allowed: 5, localRejected: 1, upstreamRejected: 0 }] } });
    render(<ModelRateLimitsPanel projects={projects} apiKeys={apiKeys} adminApi={adminApi} />);
    expect(await screen.findByTitle("0 小时前：放行 5，本地拒绝 1，上游429 0")).toBeInTheDocument();
  });
});
