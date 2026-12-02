import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {expect,it,vi} from 'vitest';
import ModelPriceTable from '../app/model-price-table';
import GlobalModelRatesPanel from '../app/global-model-rates-panel';

const rates=[{model:'glm-5.2',displayName:'GLM 5.2',provider:'volcengine_ark',modality:'text',configured:true,sourceMonths:['2026-10'],rules:[{metric:'input_tokens',dimension:'',unitSize:1000000,unitPriceYuan:'8'}],editableRules:[]},{model:'deepseek-v4.1-flash',displayName:'DeepSeek',provider:'volcengine_ark',modality:'text',configured:true,sourceMonths:['2026-10'],rules:[{metric:'input_tokens',dimension:'',unitSize:1000000,unitPriceYuan:'2'}],editableRules:[]}];
const api=vi.fn(async (path:string) => path.includes('/model/catalog') ? {models:[{id:'glm-5.2',manufacturer:'zhipu'},{id:'deepseek-v4.1-flash',manufacturer:'deepseek'}]} : {rates});

it('模型价格按模型厂商筛选，不把渠道当作厂商',async()=>{
 const user=userEvent.setup(); render(<ModelPriceTable adminApi={api}/>);
 const filter=await screen.findByRole('button',{name:'智谱'});
 expect(filter.querySelector('img')?.getAttribute('src')).toContain('zhipu.svg');
 await user.click(filter);
 expect(screen.getByText('glm-5.2')).toBeInTheDocument();
 expect(screen.queryByText('deepseek-v4.1-flash')).not.toBeInTheDocument();
 expect(screen.getByText(/火山方舟/)).toBeInTheDocument();
});

it('超级管理员价目也按厂商筛选并保留渠道价格信息',async()=>{
 const user=userEvent.setup(); render(<GlobalModelRatesPanel adminApi={api}/>);
 await user.click(await screen.findByRole('button',{name:'DeepSeek'}));
 expect(screen.getByText('deepseek-v4.1-flash')).toBeInTheDocument();
 expect(screen.queryByText('glm-5.2')).not.toBeInTheDocument();
 expect(within(screen.getByText('deepseek-v4.1-flash').closest('article')!).getByText(/火山方舟/)).toBeInTheDocument();
});
