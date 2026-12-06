import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import ProviderChannelsPanel from '../app/provider-channels-panel';

it('超级管理员查看项目渠道可支持的不同厂商模型', async () => {
 const api=vi.fn(async (path:string) => {
   if(path.endsWith('/provider/projects')) return {projects:[{name:'p',displayName:'客户 P'}]};
   if(path.endsWith('/provider/channels')) return {channels:[{id:'one',projectName:'p',name:'方舟',provider:'volcengine_ark',config:{},status:'active',secretHint:'***'}]};
   if(path.endsWith('/model/catalog')) return {models:[{id:'glm-5.2',displayName:'GLM 5.2',manufacturer:'zhipu',providers:['volcengine_ark']},{id:'deepseek-v4.1-flash',displayName:'DeepSeek',manufacturer:'deepseek',providers:['volcengine_ark']},{id:'gpt-image-2',displayName:'GPT Image 2',manufacturer:'openai',providers:['maxmodel']}]};
   return {};
 });
 const user=userEvent.setup(); render(<ProviderChannelsPanel adminApi={api}/>);
 await user.click(await screen.findByRole('button',{name:/客户 P/}));
 await user.click(await screen.findByRole('button',{name:'查看方舟支持的模型'}));
 const dialog=screen.getByRole('dialog');
 expect(within(dialog).getByText('glm-5.2')).toBeInTheDocument();
 expect(within(dialog).getByText('deepseek-v4.1-flash')).toBeInTheDocument();
 expect(within(dialog).queryByText('gpt-image-2')).not.toBeInTheDocument();
 expect(within(dialog).getByText(/智谱/)).toBeInTheDocument();
});

it('创建渠道提供 MaxModel 选项', async () => {
 const api=vi.fn(async (path:string) => {
   if(path.endsWith('/provider/projects')) return {projects:[{name:'p',displayName:'客户 P'}]};
   if(path.endsWith('/provider/channels')) return {channels:[]};
   if(path.endsWith('/model/catalog')) return {models:[]};
   return {};
 });
 const user=userEvent.setup(); render(<ProviderChannelsPanel adminApi={api}/>);
 await user.click(await screen.findByRole('button',{name:/客户 P/}));
 await user.click(await screen.findByRole('button',{name:'创建渠道'}));
 const dialog=screen.getByRole('dialog');
 expect(within(dialog).getByRole('option',{name:'MaxModel'})).toBeInTheDocument();
 expect(within(dialog).getByRole('option',{name:'ModelTop'})).toBeInTheDocument();
});

it('历史 MaxModel 渠道显示仅历史并禁用测试、轮换和状态操作', async () => {
 const api=vi.fn(async (path:string) => {
   if(path.endsWith('/provider/projects')) return {projects:[{name:'p',displayName:'客户 P'}]};
   if(path.endsWith('/provider/channels')) return {channels:[{id:'legacy',projectName:'p',name:'旧 MaxModel',provider:'maxmodel',config:{},status:'disabled',legacyRetired:true,secretHint:'***'}]};
   if(path.endsWith('/model/catalog')) return {models:[]};
   return {};
 });
 const user=userEvent.setup(); render(<ProviderChannelsPanel adminApi={api}/>);
 await user.click(await screen.findByRole('button',{name:/客户 P/}));
 expect(screen.getByText('仅历史')).toBeInTheDocument();
 const card=screen.getByText('旧 MaxModel').closest('article')!;
 expect(within(card).getByRole('button',{name:/测试/})).toBeDisabled();
 expect(within(card).getByRole('button',{name:/轮换/})).toBeDisabled();
 expect(within(card).getByRole('button',{name:'启用'})).toBeDisabled();
});

it('渠道支持模型使用新增厂商的稳定标签和图标', async () => {
 const groups=[
   ['anthropic','Anthropic'],['deepseek','DeepSeek'],['google','Google'],['openai','OpenAI'],['xai','xAI'],
   ['bytedance','字节跳动'],['zhipu','智谱'],['baidu','百度'],['alibaba','阿里巴巴'],
 ] as const;
 const api=vi.fn(async (path:string) => {
   if(path.endsWith('/provider/projects')) return {projects:[{name:'p',displayName:'客户 P'}]};
   if(path.endsWith('/provider/channels')) return {channels:[{id:'one',projectName:'p',name:'MaxModel',provider:'maxmodel',config:{},status:'active',secretHint:'***'}]};
   if(path.endsWith('/model/catalog')) return {models:groups.map(([manufacturer])=>({id:`${manufacturer}-example`,displayName:manufacturer,manufacturer,providers:['maxmodel']}))};
   return {};
 });
 const user=userEvent.setup(); render(<ProviderChannelsPanel adminApi={api}/>);
 await user.click(await screen.findByRole('button',{name:/客户 P/}));
 await user.click(await screen.findByRole('button',{name:'查看MaxModel支持的模型'}));
 const dialog=screen.getByRole('dialog');
 for(const [manufacturer,label] of groups){
   const row=within(dialog).getByText(`${manufacturer}-example`).closest<HTMLElement>('.channelSupportedRow')!;
   expect(within(row).getByText(label)).toBeInTheDocument();
   const icon=manufacturer==='google'?'gemini':manufacturer==='bytedance'?'doubao':manufacturer==='alibaba'?'alibaba-cloud':manufacturer;
   expect(row.querySelector('img')).toHaveAttribute('src',`/model-icons/${icon}.svg`);
 }
});
