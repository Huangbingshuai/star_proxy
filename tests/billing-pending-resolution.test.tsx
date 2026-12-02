import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import BillingPanel from '../app/billing-panel';
import type { AdminApi } from '../app/admin-api';

it('管理员查看待核算来源并提交真实用量和依据', async () => {
  const summary = { id:'bill',number:'B-1',projectName:'p',month:'2026-12',status:'draft',subtotalYuan:'0',discountYuan:'0',adjustmentYuan:'0',totalYuan:'0',pendingCount:1,generatedAt:'2026-12-01',updatedAt:'2026-12-01' };
  const item = {id:'item',source_type:'relay',source_id:'use-1',model_alias:'glm-5.2',occurred_at:'2026-12-01',pending_reason:'usage_unknown',requiredRules:[{metric:'input_tokens',dimension:'',unitSize:1000000},{metric:'output_tokens',dimension:'',unitSize:1000000}]};
  const statement = {...summary,lines:[],adjustments:[],pending:[],pendingItems:[item]};
  const api = vi.fn<AdminApi>(async (path, init) => {
    if (init?.method === 'POST') return {statement:{...statement,pendingCount:0,pendingItems:[]}};
    if (path.includes('/rates?')) return {rates:[]};
    if (path.includes('/projects/')) return {billing:{enabled:true,discountBps:10000}};
    if (path.includes('/preview?')) return {statement:summary};
    if (path.includes('/statements?')) return {statements:[summary]};
    if (path.endsWith('/statements/bill')) return {statement};
    return {};
  });
  const user=userEvent.setup();
  render(<BillingPanel projects={[{name:'p',displayName:'项目'}]} adminApi={api}/>);
  await user.click(await screen.findByRole('button',{name:'月度账单'}));
  await user.click(await screen.findByRole('button',{name:'查看详情'}));
  expect(await screen.findByText(/relay \/ use-1/)).toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'补录用量'}));
  await user.type(screen.getByLabelText('item input_tokens'),'100');
  await user.type(screen.getByLabelText('item output_tokens'),'20');
  await user.type(screen.getByLabelText('核算依据'),'供应商用量记录');
  await user.type(screen.getByLabelText('当前管理员密码'),'password');
  await user.click(screen.getByRole('button',{name:'保存并核算'}));
  await waitFor(() => expect(api.mock.calls.some(([path, init]) => path.endsWith('/pending/item/resolve') && init?.method === 'POST')).toBe(true));
  expect(screen.queryByText(/relay \/ use-1/)).not.toBeInTheDocument();
});
