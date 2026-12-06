import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import BillingPanel from '../app/billing-panel';

it('普通管理员可保存平台价目草稿，明确区分零价格和未设置', async () => {
  const rules = [
    { metric: 'input_tokens', dimension: '', unitSize: 1000000, unitPriceYuan: null },
    { metric: 'output_tokens', dimension: '', unitSize: 1000000, unitPriceYuan: null },
  ];
  const api = vi.fn(async (path: string, init?: RequestInit) => {
    void init;
    if (path.includes('/platform-rates/cutover')) return { readiness: { month: '2027-01', ready: false, operations: [{ model: 'test-model', operation: 'chat', ready: false }] } };
    if (path.includes('/platform-rates/')) return { draft: { model: 'test-model', month: '2027-01', rules, complete: false } };
    if (path.includes('/billing/rates')) return { rates: [{ model: 'test-model', displayName: '测试模型', provider: 'test', modality: 'text', prices: {}, sourceMonths: [] }] };
    if (path.includes('/billing/projects/')) return { billing: { projectName: 'p', month: '2027-01', enabled: false, discountBps: 10000 } };
    if (path.includes('/billing/preview')) return { statement: null };
    return { statements: [] };
  });
  render(<BillingPanel projects={[{ name: 'p', displayName: '项目' }]} adminApi={api} />);
  expect(await screen.findByText('平台计量价目草稿')).toBeInTheDocument();
  expect(await screen.findByLabelText(/输入 Token/)).toHaveValue(null);
  fireEvent.change(screen.getByLabelText(/输入 Token/), { target: { value: '0' } });
  fireEvent.change(screen.getByLabelText('当前管理员密码（价目草稿）'), { target: { value: 'secret' } });
  fireEvent.click(screen.getByRole('button', { name: '保存平台价目草稿' }));
  await waitFor(() => expect(api.mock.calls.some(([path, init]) => path.includes('/platform-rates/') && init?.method === 'PUT')).toBe(true));
  const call = api.mock.calls.find(([path, init]) => path.includes('/platform-rates/') && init?.method === 'PUT');
  const body = JSON.parse(String(call?.[1]?.body));
  expect(body.prices.rules[0].unitPriceYuan).toBe('0');
  expect(body.prices.rules[1].unitPriceYuan).toBeNull();
  expect(await screen.findByText(/草稿已保存/)).toBeInTheDocument();
});
