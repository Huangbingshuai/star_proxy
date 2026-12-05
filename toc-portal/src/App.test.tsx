import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { clearCustomerSessionState } from "./api";
import type { CustomerApiKey } from "./api";

const account = { id: "account-current", email: "customer@example.test" };
const csrfToken = "csrf-test-token";
const syntheticSecret = `vap_live_${"x".repeat(32)}`;

const sampleModels = [
  {
    id: "text-example",
    displayName: "示例文本模型",
    manufacturer: "示例供应商",
    modality: "text",
    capabilities: { chat: true, responses: false, stream: true },
    prices: [{ metric: "input_tokens", dimension: null, unitSize: 1000, unit: "Token", listPriceYuan: "0.3", effectivePriceYuan: "0.2" }],
  },
  {
    id: "image-example",
    displayName: "示例图像模型",
    manufacturer: "示例供应商",
    modality: "image",
    capabilities: { generations: true, imageInput: true, maxInputImages: 2, maxInputImageBytes: 2097152, maxN: 3 },
    prices: [{ metric: "image", dimension: null, unitSize: 1, unit: "张", listPriceYuan: "0.8", effectivePriceYuan: "0.6" }],
  },
];

type ApiOptions = {
  sessionStatus?: number;
  modelStatus?: number;
  keyStatus?: number;
  models?: typeof sampleModels;
  wallet?: unknown;
  usage?: unknown[];
  keys?: CustomerApiKey[];
};

let apiHandler: (url: string, init?: RequestInit) => Promise<Response>;
const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => apiHandler(String(input), init));
const clipboardWrite = vi.fn().mockResolvedValue(undefined);

function jsonResponse(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function configureApi(options: ApiOptions = {}) {
  const models = options.models ?? sampleModels;
  apiHandler = async (url, init) => {
    const path = new URL(url, window.location.origin).pathname;
    if (path === "/api/customer/auth/session") {
      return jsonResponse(options.sessionStatus === 401
        ? { error: { code: "customer_session_required", message: "未登录" } }
        : { authenticated: true, account, csrfToken }, options.sessionStatus ?? 200);
    }
    if (path === "/api/customer/auth/login") {
      return jsonResponse({ authenticated: true, account, csrfToken });
    }
    if (path === "/api/customer/auth/register") return jsonResponse({ message: "如果该邮箱可以注册，验证邮件将发送至该邮箱" }, 202);
    if (path === "/api/customer/auth/resend-verification") return jsonResponse({ message: "如果该邮箱需要验证，验证邮件将发送至该邮箱" }, 202);
    if (path === "/api/customer/auth/verify-email") {
      return jsonResponse({ message: "邮箱验证成功，请登录工作台" });
    }
    if (path === "/api/customer/auth/password-reset/request") {
      return jsonResponse({ message: "如果该邮箱对应有效账户，密码重置邮件将发送至该邮箱" }, 202);
    }
    if (path === "/api/customer/auth/password-reset/complete") {
      return jsonResponse({ message: "密码已重置，请使用新密码登录" });
    }
    if (path === "/api/customer/auth/logout") return jsonResponse({ message: "已退出工作台" });
    if (path === "/api/customer/wallet") {
      return jsonResponse(options.wallet ?? {
        wallet: { availableMicros: "0", availableYuan: "0.00", reservedMicros: "0", reservedYuan: "0.00" },
        ledger: [],
        reservations: [],
      });
    }
    if (path === "/api/customer/models") {
      return jsonResponse(options.modelStatus && options.modelStatus !== 200
        ? { error: { code: "catalog_unavailable", message: "模型目录暂不可用" } }
        : { month: "2026-12", currency: "CNY", data: models }, options.modelStatus ?? 200);
    }
    if (path === "/api/customer/keys" && init?.method === "POST") {
      return jsonResponse({
        apiKey: { id: "key-new", name: "测试 Key", keyPrefix: "vap_live_example…", status: "active", createdAt: "2026-12-01T00:00:00Z", lastUsedAt: null },
        secret: syntheticSecret,
      }, 201);
    }
    if (path.startsWith("/api/customer/keys/") && init?.method === "PUT") {
      return jsonResponse({ disabled: true });
    }
    if (path === "/api/customer/keys") {
      return jsonResponse({ apiKeys: options.keys ?? [] }, options.keyStatus ?? 200);
    }
    if (path === "/api/customer/usage") return jsonResponse({ usage: options.usage ?? [], limit: 100 });
    return jsonResponse({ error: { code: "not_found", message: "未配置的测试接口" } }, 404);
  };
}

async function openWorkspace(options?: ApiOptions) {
  configureApi(options);
  render(<App />);
  await screen.findByRole("heading", { name: "模型广场" });
}

beforeEach(() => {
  clearCustomerSessionState();
  window.history.replaceState({}, "", "/workspace/");
  window.localStorage.clear();
  window.sessionStorage.clear();
  fetchMock.mockClear();
  clipboardWrite.mockClear();
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: clipboardWrite },
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ToC 工作台", () => {
  it("默认进入模型广场，按当前目录搜索和筛选并展示实时价目", async () => {
    const user = userEvent.setup();
    await openWorkspace();

    expect(await screen.findByText("全部 2")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "示例文本模型" }).length).toBeGreaterThan(0);
    expect(screen.getByText("¥0.2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "图像" }));
    expect(screen.getAllByText(/单次最多生成 3 张/).length).toBeGreaterThan(0);
    expect(screen.queryByRole("heading", { name: "示例文本模型" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "示例图像模型" }).length).toBeGreaterThan(0);
    await user.clear(screen.getByRole("textbox", { name: "搜索模型" }));
    await user.type(screen.getByRole("textbox", { name: "搜索模型" }), "不存在");
    expect(screen.getByText("没有符合条件的模型")).toBeInTheDocument();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("展示目录空状态和服务端错误状态", async () => {
    configureApi({ models: [] });
    const emptyWorkspace = render(<App />);
    await screen.findByRole("heading", { name: "模型广场" });
    expect(await screen.findByText("暂时没有开放模型")).toBeInTheDocument();
    emptyWorkspace.unmount();

    configureApi({ modelStatus: 503 });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("模型目录暂不可用");
  });

  it("注册后可重发验证邮件，且登录成功后仍以目录作为首页", async () => {
    const user = userEvent.setup();
    configureApi({ sessionStatus: 401 });
    render(<App />);
    await screen.findByRole("heading", { name: "登录工作台" });
    await user.click(screen.getByRole("button", { name: "立即注册" }));
    await user.type(screen.getByLabelText("邮箱地址"), account.email);
    await user.type(screen.getByLabelText("密码"), "a-secure-test-password");
    await user.click(screen.getByRole("button", { name: "创建账户" }));
    expect(await screen.findByText("如果该邮箱可以注册，验证邮件将发送至该邮箱")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "重发验证邮件" }));
    expect(await screen.findByText("如果该邮箱需要验证，验证邮件将发送至该邮箱")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes("/api/customer/auth/resend-verification"))).toBe(true);
    await user.type(screen.getByLabelText("密码"), "a-secure-test-password");
    await user.click(screen.getByRole("button", { name: "登录工作台" }));
    expect(await screen.findByRole("heading", { name: "模型广场" })).toBeInTheDocument();
    const loginRequest = fetchMock.mock.calls.find(([input, init]) => String(input).includes("/api/customer/auth/login") && init?.method === "POST");
    expect(new Headers(loginRequest?.[1]?.headers).get("x-csrf-token")).toBeNull();
  });

  it("验证邮件和重置密码后从 URL 移除单次令牌", async () => {
    configureApi();
    window.history.replaceState({}, "", "/workspace/verify-email?token=mail-one-time-token");
    const { unmount } = render(<App />);
    expect(await screen.findByText("邮箱验证成功，请登录工作台")).toBeInTheDocument();
    expect(window.location.search).toBe("");
    unmount();

    window.history.replaceState({}, "", "/workspace/reset-password?token=reset-one-time-token");
    const user = userEvent.setup();
    render(<App />);
    await user.type(screen.getByLabelText("新密码"), "a-new-secure-test-password");
    await user.click(screen.getByRole("button", { name: "保存新密码" }));
    expect(await screen.findByText("密码已重置，请使用新密码登录")).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });

  it("创建多个 Key 时只在弹窗中展示完整密钥，并在关闭后清除", async () => {
    const user = userEvent.setup();
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: clipboardWrite },
    });
    await openWorkspace();
    await user.click(screen.getByRole("button", { name: "API Keys" }));
    await screen.findByRole("heading", { name: "API Keys" });
    const keyName = screen.getByLabelText("Key 名称");
    await user.type(keyName, "测试 Key");
    const form = keyName.closest("form");
    expect(form).not.toBeNull();
    await user.click(within(form!).getByRole("button", { name: "新建 API Key" }));

    expect(await screen.findByRole("dialog", { name: "保存你的 API Key" })).toBeInTheDocument();
    expect(screen.getByText(syntheticSecret)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "复制完整 API Key" }));
    await waitFor(() => expect(clipboardWrite).toHaveBeenCalledWith(syntheticSecret));
    const createCall = fetchMock.mock.calls.find(([input, init]) => String(input).includes("/api/customer/keys") && init?.method === "POST");
    expect(new Headers(createCall?.[1]?.headers).get("x-csrf-token")).toBe(csrfToken);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);

    await user.click(screen.getByRole("button", { name: "关闭密钥提示" }));
    expect(screen.queryByText(syntheticSecret)).not.toBeInTheDocument();
  });

  it("显示账户余额、保留停用 Key 的未知用量，并按条件查询历史", async () => {
    const user = userEvent.setup();
    const key: CustomerApiKey = {
      id: "key-history-current",
      name: "旧环境",
      keyPrefix: "vap_live_old…",
      status: "disabled",
      createdAt: "2026-11-01T00:00:00Z",
      lastUsedAt: null,
    };
    const usage = {
      id: "usage-unknown",
      requestId: "request-unknown",
      taskId: null,
      apiKeyId: key.id,
      apiKeyName: key.name,
      model: "image-example",
      modality: "image",
      status: "succeeded",
      usageStatus: "unknown",
      usageUnit: "images",
      usage: { generatedImages: null },
      reservationStatus: "pending_review",
      reservedYuan: "0.60",
      billedYuan: null,
      createdAt: "2026-12-01T00:00:00Z",
    };
    const wallet = {
      wallet: { availableMicros: "1250000", availableYuan: "1.25", reservedMicros: "600000", reservedYuan: "0.60" },
      ledger: [{ id: "ledger-current", entryType: "grant", amountYuan: "2.00", availableDeltaYuan: "2.00", reservedDeltaYuan: "0.00", reason: "管理员发放", createdAt: "2026-12-01T00:00:00Z" }],
      reservations: [{ id: "reservation-current", apiKeyId: key.id, apiKeyName: key.name, model: "image-example", operation: "image", reservedYuan: "0.60", actualYuan: null, status: "pending_review", createdAt: "2026-12-01T00:00:00Z", updatedAt: "2026-12-01T00:00:00Z", settledAt: null }],
    };
    await openWorkspace({ keys: [key], wallet, usage: [usage] });
    await user.click(screen.getByRole("button", { name: "额度与用量" }));

    expect((await screen.findAllByText(/管理员发放/)).length).toBeGreaterThan(0);
    expect(screen.getAllByText("¥1.25").length).toBeGreaterThan(0);
    const usageRow = screen.getByText("旧环境").closest("tr");
    expect(usageRow).toHaveTextContent("已停用 Key");
    expect(usageRow).toHaveTextContent("真实用量未知");
    expect(usageRow).toHaveTextContent("待核对");

    await user.type(screen.getByLabelText("开始日期"), "2026-12-01");
    await user.selectOptions(screen.getByLabelText("API Key"), key.id);
    await user.selectOptions(screen.getByLabelText("模型"), "image-example");
    await waitFor(() => expect(fetchMock.mock.calls.some(([input]) => {
      const url = new URL(String(input), window.location.origin);
      return url.pathname === "/api/customer/usage"
        && url.searchParams.get("startDate") === "2026-12-01"
        && url.searchParams.get("keyId") === key.id
        && url.searchParams.get("model") === "image-example";
    })).toBe(true));
    expect(fetchMock.mock.calls.every(([input]) => String(input).startsWith("/api/customer/"))).toBe(true);
  });

  it("确认停用后立即更新当前账户 Key 状态", async () => {
    const user = userEvent.setup();
    const key: CustomerApiKey = {
      id: "key-to-disable",
      name: "测试环境",
      keyPrefix: "vap_live_test…",
      status: "active",
      createdAt: "2026-11-01T00:00:00Z",
      lastUsedAt: null,
    };
    await openWorkspace({ keys: [key] });
    await user.click(screen.getByRole("button", { name: "API Keys" }));
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    await user.click(await screen.findByRole("button", { name: "停用" }));
    expect(confirmSpy).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText("测试环境").closest(".keyRow")).toHaveTextContent("已停用"));
  });

  it("客户接口会话失效时回到登录页", async () => {
    const user = userEvent.setup();
    await openWorkspace({ keyStatus: 401 });
    await user.click(screen.getByRole("button", { name: "API Keys" }));
    expect(await screen.findByRole("heading", { name: "登录工作台" })).toBeInTheDocument();
    expect(screen.getByText("工作台会话已失效，请重新登录。")).toBeInTheDocument();
  });
});
