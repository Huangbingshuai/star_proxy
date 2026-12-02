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

it('创建渠道不再提供已退役的 MaxModel', async () => {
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
 expect(within(dialog).queryByRole('option',{name:'MaxModel'})).not.toBeInTheDocument();
 expect(within(dialog).getByRole('option',{name:'ModelTop'})).toBeInTheDocument();
});
