import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import ModelRelayPanel from '../app/model-relay-panel';

it('管理员按厂商筛选并编辑项目模型渠道组', async () => {
  const model = {model:'glm-5.2', displayName:'GLM 5.2', provider:'volcengine_ark', manufacturer:'zhipu', providers:['volcengine_ark'], modality:'text', enabled:true, channelId:'one', version:1, channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:1,primary:true}]};
  const api = vi.fn(async (path: string, init?: RequestInit) => {
    if (path.endsWith('/channels') && init?.method === 'PUT') return {model: {...model, channels: JSON.parse(String(init.body)).channels, version:2}};
    if (path.includes('/provider/channels')) return {channels:[{id:'one',projectName:'p',name:'方舟一',provider:'volcengine_ark',status:'active'}, {id:'two',projectName:'p',name:'方舟二',provider:'volcengine_ark',status:'active'}]};
    if (path.includes('/model/catalog')) return {models:[model]};
    if (path.includes('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  const user = userEvent.setup();
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api} />);
  expect(await screen.findByRole('button',{name:'智谱'})).toBeInTheDocument();
  const icon = screen.getByRole('button',{name:'智谱'}).querySelector('img');
  expect(icon?.getAttribute('src')).toContain('zhipu.svg');
  await user.click(screen.getByRole('button',{name:'配置GLM 5.2渠道'}));
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).getByText(/权重.*暂不/)).toBeInTheDocument();
  await user.click(within(dialog).getByLabelText('添加方舟二'));
  await user.clear(within(dialog).getByLabelText('方舟二权重'));
  await user.type(within(dialog).getByLabelText('方舟二权重'),'30');
  await user.click(within(dialog).getByLabelText('方舟二设为主渠道'));
  await user.click(within(dialog).getByRole('button',{name:'保存配置'}));
  await waitFor(() => expect(api).toHaveBeenCalledWith('/api/internal/project/p/models/glm-5.2/channels', expect.objectContaining({method:'PUT'})));
  const call = api.mock.calls.find(([path,init]) => path.endsWith('/channels') && init?.method === 'PUT');
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({version:1,enabled:true,channels:[{channelId:'one',weight:1,primary:false},{channelId:'two',weight:30,primary:true}]});
});

it('渠道组保存冲突时保留编辑并提示刷新', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',manufacturer:'zhipu',providers:['volcengine_ark'],modality:'text',enabled:true,channelId:'one',version:1,channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:1,primary:true}]};
  const api = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === 'PUT') throw new Error('配置已更新，请刷新后重试');
    if (path.includes('/provider/channels')) return {channels:[{id:'one',projectName:'p',name:'方舟一',provider:'volcengine_ark',status:'active'}]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  const user=userEvent.setup();
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  await user.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  await user.click(within(screen.getByRole('dialog')).getByRole('button',{name:'保存配置'}));
  expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('配置已更新，请刷新后重试');
});

it('没有兼容渠道时说明由超级管理员创建', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',manufacturer:'zhipu',providers:['volcengine_ark'],modality:'text',enabled:false,version:0,channels:[]};
  const api = vi.fn(async (path: string) => {
    if (path.includes('/provider/channels')) return {channels:[]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  const user = userEvent.setup();
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  await user.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  expect(within(screen.getByRole('dialog')).getByText(/暂无支持此模型的项目渠道/)).toBeInTheDocument();
});
