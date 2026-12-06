import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';

import ModelCatalogFilters from '../app/model-catalog-filters';
import { manufacturerLabels } from '../app/model-manufacturer';

const groups = [
  ['anthropic', 'Anthropic', 'anthropic'],
  ['deepseek', 'DeepSeek', 'deepseek'],
  ['google', 'Google', 'gemini'],
  ['openai', 'OpenAI', 'openai'],
  ['xai', 'xAI', 'xai'],
  ['bytedance', '字节跳动', 'doubao'],
  ['zhipu', '智谱', 'zhipu'],
  ['baidu', '百度', 'baidu'],
  ['alibaba', '阿里巴巴', 'alibaba-cloud'],
] as const;

it('模型厂商筛选显示 MaxModel 当前九个厂商组及对应图标', async () => {
  const user = userEvent.setup();
  const onProviderChange = vi.fn();
  render(
    <ModelCatalogFilters
      items={groups.map(([provider]) => ({ model: `${provider}-model`, displayName: provider, provider, modality: 'text' }))}
      provider=""
      modality=""
      search=""
      onProviderChange={onProviderChange}
      onModalityChange={vi.fn()}
      onSearchChange={vi.fn()}
      providerLabels={manufacturerLabels}
      modalityLabels={{ text: '文本' }}
      resultCount={groups.length}
      searchLabel="搜索模型"
    />,
  );

  expect(screen.getByRole('group', { name: '按厂商筛选' })).toBeInTheDocument();
  expect(screen.getByRole('group', { name: '按类型筛选' })).toBeInTheDocument();

  for (const [provider, label, icon] of groups) {
    const button = await screen.findByRole('button', { name: label });
    expect(button.querySelector('img')).toHaveAttribute('src', `/model-icons/${icon}.svg`);
    await user.click(button);
    expect(onProviderChange).toHaveBeenLastCalledWith(provider);
  }
});
