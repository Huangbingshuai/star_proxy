import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import GlobalModelRatesPanel from "../app/global-model-rates-panel";
import type { AdminApi } from "../app/admin-api";

it("显示参考价与冲突候选，填写密码后保存销售价", async () => {
  const rule = { metric: "input_tokens", dimension: "", unitSize: 1000000, unitPriceYuan: "1.5", sourceMonth: "2026-01" };
  const api = vi.fn<AdminApi>(async (path, init) => {
    if (init?.method === "PUT") return {};
    if (path.includes("model/catalog")) return { models: [{ id: "deepseek-v4-pro", manufacturer: "deepseek" }] };
    return { rates: [{ model: "deepseek-v4-pro", displayName: "DeepSeek Pro", provider: "volcengine_ark", modality: "text", configured: false, rules: [], editableRules: [{ ...rule, unitPriceYuan: null }], referenceRates: [{ ...rule, source: "system:volcengine" }], migrationConflict: { status: "pending", candidates: [{ source: "modeltop", rules: [rule] }] } }] };
  });
  const user = userEvent.setup();
  render(<GlobalModelRatesPanel adminApi={api} />);
  const article = (await screen.findByText("deepseek-v4-pro")).closest("article")!;
  expect(within(article).getByText(/旧渠道价格存在冲突/)).toBeInTheDocument();
  await user.click(within(article).getByText("查看官方参考价"));
  expect(within(article).getByText(/system:volcengine/)).toBeInTheDocument();
  await user.click(within(article).getByRole("button", { name: "选择ModelTop候选价" }));
  expect(within(article).getByRole("spinbutton")).toHaveValue(1.5);
  await user.type(screen.getByLabelText("超级管理员密码"), "test-password");
  await user.click(within(article).getByRole("button", { name: "保存" }));
  await waitFor(() => expect(api.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true));
  const call = api.mock.calls.find(([, init]) => init?.method === "PUT")!;
  expect(JSON.parse(String(call[1]?.body)).prices.rules[0].unitPriceYuan).toBe("1.5");
});

it("保存失败时展示错误并保留待核算状态", async () => {
  const api = vi.fn<AdminApi>(async (path, init) => {
    if (init?.method === "PUT") throw new Error("权限不足或密码错误");
    if (path.includes("model/catalog")) return { models: [{ id: "deepseek-v4-pro", manufacturer: "deepseek" }] };
    return { rates: [{ model: "deepseek-v4-pro", displayName: "DeepSeek Pro", provider: "volcengine_ark", modality: "text", configured: false, rules: [], editableRules: [{ metric: "input_tokens", dimension: "", unitSize: 1000000, unitPriceYuan: "1" }], migrationConflict: { status: "pending", candidates: [] } }] };
  });
  const user = userEvent.setup();
  render(<GlobalModelRatesPanel adminApi={api} />);
  const article = (await screen.findByText("deepseek-v4-pro")).closest("article")!;
  await user.type(screen.getByLabelText("超级管理员密码"), "test-password");
  await user.click(within(article).getByRole("button", { name: "保存" }));
  expect(await screen.findByText("权限不足或密码错误")).toBeInTheDocument();
  expect(within(article).getByText(/确认前用量待核算/)).toBeInTheDocument();
  expect(screen.queryByText("test-password")).not.toBeInTheDocument();
});
