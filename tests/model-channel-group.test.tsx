import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import ModelRelayPanel from '../app/model-relay-panel';

it('渠道组显示冷却和故障计数', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',manufacturer:'zhipu',providers:['volcengine_ark'],modality:'text',enabled:true,version:1,channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:1,health:{state:'open',failureCount:3,lastErrorClass:'authentication',lastFailureAt:1700000000,cooldownUntil:1700000060}}]};
  const api = vi.fn(async (path:string) => {
    if (path.includes('/provider/channels')) return {channels:[{id:'one',projectName:'p',name:'方舟一',provider:'volcengine_ark',status:'active',credentialId:'cred'}]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  await userEvent.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  expect(within(screen.getByRole('dialog')).getByText(/冷却中.*连续故障 3 次/)).toBeInTheDocument();
  expect(within(screen.getByRole('dialog')).getByText(/供应商鉴权失败/)).toBeInTheDocument();
});

it('渠道组区分单请求试探和管理员手动停用', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',manufacturer:'zhipu',providers:['volcengine_ark'],modality:'text',enabled:true,version:1,channels:[
    {channelId:'one',name:'方舟试探中',provider:'volcengine_ark',status:'active',weight:1,health:{state:'half_open',failureCount:3,probeExpiresAt:1700003660}},
    {channelId:'two',name:'方舟手动停用',provider:'volcengine_ark',status:'disabled',weight:1,health:{state:'open',failureCount:4,cooldownUntil:1700000060}},
  ]};
  const api = vi.fn(async (path: string) => {
    if (path.includes('/provider/channels')) return {channels:[
      {id:'one',projectName:'p',name:'方舟试探中',provider:'volcengine_ark',status:'active',credentialId:'cred-one'},
      {id:'two',projectName:'p',name:'方舟手动停用',provider:'volcengine_ark',status:'disabled',credentialId:'cred-two'},
    ]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  await userEvent.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).getByText(/试探中.*连续故障 3 次/)).toBeInTheDocument();
  expect(within(dialog).getByText('管理员已停用')).toBeInTheDocument();
});

it('管理员按厂商筛选并编辑项目模型渠道组', async () => {
  const model = {model:'glm-5.2', displayName:'GLM 5.2', provider:'volcengine_ark', manufacturer:'zhipu', providers:['volcengine_ark'], modality:'text', enabled:true, channelId:'one', version:1, channelMetering:{volcengine_ark:{status:'unknown',message:'缺失计量将待核算',missingMetrics:['cached_input_tokens']}}, channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:1,primary:true}]};
  const api = vi.fn(async (path: string, init?: RequestInit) => {
    if (path.endsWith('/channels') && init?.method === 'PUT') return {model: {...model, channels: JSON.parse(String(init.body)).channels, version:2}};
    if (path.includes('/provider/channels')) return {channels:[{id:'one',projectName:'p',name:'方舟一',provider:'volcengine_ark',status:'active',credentialId:'cred-one'}, {id:'two',projectName:'p',name:'方舟二',provider:'volcengine_ark',status:'active',credentialId:'cred-two'}, {id:'three',projectName:'p',name:'方舟三',provider:'volcengine_ark',status:'active',credentialId:'cred-three'}, {id:'four',projectName:'p',name:'方舟四',provider:'volcengine_ark',status:'active',credentialId:'cred-four'}]};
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
  expect(within(dialog).getByText(/比例按当前勾选的全部渠道计算/)).toBeInTheDocument();
  expect(within(dialog).getAllByText(/缺失计量将待核算.*cached_input_tokens/)).toHaveLength(4);
  await user.click(within(dialog).getByLabelText('添加方舟二'));
  await user.click(within(dialog).getByLabelText('添加方舟三'));
  await user.click(within(dialog).getByLabelText('添加方舟四'));
  await user.click(within(dialog).getByRole('button',{name:'方舟一固定当前比例'}));
  await user.click(within(dialog).getByRole('button',{name:'方舟二固定当前比例'}));
  fireEvent.change(within(dialog).getByLabelText('方舟三流量占比'), { target: { value: '40' } });
  expect(within(dialog).getByRole('button',{name:'方舟一取消固定比例'})).toHaveAttribute('aria-pressed','true');
  expect(within(dialog).getByRole('button',{name:'方舟二取消固定比例'})).toHaveAttribute('aria-pressed','true');
  await user.click(within(dialog).getByRole('button',{name:'保存配置'}));
  await waitFor(() => expect(api).toHaveBeenCalledWith('/api/internal/project/p/models/glm-5.2/channels', expect.objectContaining({method:'PUT'})));
  const call = api.mock.calls.find(([path,init]) => path.endsWith('/channels') && init?.method === 'PUT');
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({version:1,enabled:true,routingMode:'manual',channels:[{channelId:'one',weight:2500},{channelId:'two',weight:2500},{channelId:'three',weight:4000},{channelId:'four',weight:1000}]});
});

it('自动模式展示样本回退并可切换保存手动模式', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',providers:['volcengine_ark'],modality:'text',enabled:true,version:1,routingMode:'automatic',weightUpdatedAt:'2026-12-03T00:00:00Z',channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:3,dynamicWeight:{factor:1,effectivePercent:100,sampleCount:5,successRate:0.8,averageResponseMs:120,status:'insufficient'}}]};
  const api = vi.fn(async (path:string, init?:RequestInit) => {
    if (init?.method === 'PUT') return {model:{...model,routingMode:JSON.parse(String(init.body)).routingMode}};
    if (path.includes('/provider/channels')) return {channels:[{id:'one',name:'方舟一',provider:'volcengine_ark',status:'active',credentialId:'cred'}]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  const user=userEvent.setup();
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  await user.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  const dialog=screen.getByRole('dialog');
  expect(within(dialog).getByText(/样本不足，暂用手动基准/)).toBeInTheDocument();
  expect(within(dialog).getByLabelText('自动权重')).toBeChecked();
  await user.click(within(dialog).getByLabelText('手动权重'));
  await user.click(within(dialog).getByRole('button',{name:'保存配置'}));
  await waitFor(() => expect(api).toHaveBeenCalledWith('/api/internal/project/p/models/glm-5.2/channels',expect.objectContaining({body:expect.stringContaining('"routingMode":"manual"')})));
  await user.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  const reopened=screen.getByRole('dialog');
  await user.click(within(reopened).getByLabelText('自动权重'));
  await user.click(within(reopened).getByRole('button',{name:'保存配置'}));
  await waitFor(() => expect(api).toHaveBeenCalledWith('/api/internal/project/p/models/glm-5.2/channels',expect.objectContaining({body:expect.stringContaining('"routingMode":"automatic"')})));
});

it('切换请求类型时显示对应样本和耗时口径', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',providers:['volcengine_ark'],modality:'text',enabled:true,version:1,routingMode:'automatic',defaultScoreProfile:'chat:sync',
    scoreProfiles:[
      {id:'chat:sync',operation:'chat',responseMode:'sync',latencyKind:'complete',updatedAt:null,error:false,channels:{one:{factor:1,effectivePercent:100,sampleCount:25,durationCount:25,averageResponseMs:100,status:'ready'}}},
      {id:'chat:stream',operation:'chat',responseMode:'stream',latencyKind:'first_text',updatedAt:null,error:false,channels:{one:{factor:1,effectivePercent:100,sampleCount:7,durationCount:3,averageResponseMs:40,status:'insufficient'}}},
    ],channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:1}]};
  const api = vi.fn(async (path:string) => {
    if (path.includes('/provider/channels')) return {channels:[{id:'one',name:'方舟一',provider:'volcengine_ark',status:'active',credentialId:'cred'}]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  const user = userEvent.setup();
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  await user.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).getByText(/完整响应耗时/)).toBeInTheDocument();
  expect(within(dialog).getByText(/有效耗时 25 次/)).toBeInTheDocument();
  await user.selectOptions(within(dialog).getByLabelText('请求类型'), 'chat:stream');
  expect(within(dialog).getByText(/首字耗时/)).toBeInTheDocument();
  expect(within(dialog).getByText(/已知 7 次 \/ 有效耗时 3 次/)).toBeInTheDocument();
  expect(within(dialog).getByText(/样本不足，暂用手动基准/)).toBeInTheDocument();
});

it('未启用模型仍可配置渠道并关闭弹窗', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',providers:['volcengine_ark'],modality:'text',enabled:false,version:1,routingMode:'manual',channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:1}]};
  const api = vi.fn(async (path:string) => {
    if (path.includes('/provider/channels')) return {channels:[{id:'one',name:'方舟一',provider:'volcengine_ark',status:'active',credentialId:'cred'}]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  const user = userEvent.setup();
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  expect(await screen.findByLabelText('启用GLM 5.2')).not.toBeChecked();
  await user.click(screen.getByRole('button',{name:'配置GLM 5.2渠道'}));
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).getByLabelText('手动权重')).toBeChecked();
  expect(within(dialog).queryByLabelText(/全局.*中转/)).not.toBeInTheDocument();
  await user.click(within(dialog).getByRole('button',{name:'关闭'}));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

it('兼容旧版动态权重字段并可关闭自动评分详情', async () => {
  const model = {model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',providers:['volcengine_ark'],modality:'text',enabled:true,version:1,routingMode:'automatic',weightUpdatedAt:'2026-12-03T00:00:00Z',channels:[{channelId:'one',name:'方舟一',provider:'volcengine_ark',status:'active',weight:1,dynamicWeight:{factor:1.2,effectivePercent:100,sampleCount:20,successRate:0.95,averageResponseMs:80,status:'ready'}}]};
  const api = vi.fn(async (path:string) => {
    if (path.includes('/provider/channels')) return {channels:[{id:'one',name:'方舟一',provider:'volcengine_ark',status:'active',credentialId:'cred'}]};
    if (path.includes('/model/catalog') || path.endsWith('/models')) return {models:[model]};
    return {usage:[],tasks:[]};
  });
  const user = userEvent.setup();
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api}/>);
  await user.click(await screen.findByRole('button',{name:'配置GLM 5.2渠道'}));
  const dialog = screen.getByRole('dialog');
  expect(within(dialog).getByText(/系数 1.20/)).toBeInTheDocument();
  expect(within(dialog).getByText(/旧版评分口径/)).toBeInTheDocument();
  expect(within(dialog).queryByLabelText('请求类型')).not.toBeInTheDocument();
  await user.click(within(dialog).getByRole('button',{name:'关闭'}));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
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

it('没有项目时仍显示只读模型目录并提示创建项目', async () => {
  const api = vi.fn(async (path:string) => path.includes('/model/catalog') ? {models:[{id:'glm-5.2',displayName:'GLM 5.2',manufacturer:'zhipu',provider:'volcengine_ark',modality:'text',enabled:true}]} : {});
  render(<ModelRelayPanel projects={[]} apiKeys={[]} adminApi={api}/>);
  expect(await screen.findByText('glm-5.2')).toBeInTheDocument();
  expect(screen.getByText(/尚无客户项目/)).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'配置GLM 5.2渠道'})).toBeDisabled();
});

it('无项目时目录请求失败会显示错误而不是静默空白', async () => {
  const api = vi.fn(async () => { throw new Error('目录加载失败'); });
  render(<ModelRelayPanel projects={[]} apiKeys={[]} adminApi={api}/>);
  expect(await screen.findByText('目录加载失败')).toBeInTheDocument();
});

it('中转用量显示实际渠道和仅返回的总 Token', async () => {
  const api = vi.fn(async (path: string) => {
    if (path.includes('/inference/usage')) return {usage:[{id:'usage-1', projectName:'p', apiKeyId:'key-1', model:'glm-5.2', provider:'vega', channelName:'腾讯渠道 A', status:'succeeded', totalTokens:60000, createdAt:'2026-12-03'}]};
    if (path.includes('/inference/channel-stats')) return {stats:[{channelId:'channel-a',channelName:'腾讯渠道 A',provider:'vega',requestCount:4,successCount:3,failureCount:0,unknownCount:1,successRate:100,averageResponseMs:284}]};
    if (path.includes('/provider/channels')) return {channels:[]};
    if (path.includes('/model/catalog') || path.includes('/models')) return {models:[]};
    return {tasks:[]};
  });
  render(<ModelRelayPanel projects={[{name:'p',displayName:'项目'}]} apiKeys={[]} adminApi={api} />);
  const stats = await screen.findByRole('region', { name: '渠道调用表现' });
  expect(await within(stats).findByText('284 ms')).toBeInTheDocument();
  expect(within(stats).getByText('腾讯渠道 A')).toBeInTheDocument();
  expect(screen.getByText('60000 tokens（总量）')).toBeInTheDocument();
  expect(within(stats).getByText('4')).toBeInTheDocument();
  expect(screen.getByText(/未知结果不计入成功率/)).toBeInTheDocument();
});
