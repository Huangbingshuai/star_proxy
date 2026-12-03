import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import ModelRelayPanel from '../app/model-relay-panel';

it('区分渠道供应商用量和平台影子计量', async () => {
  const api = vi.fn(async (path: string) => {
    if (path.includes('/inference/usage')) return { usage: [{
      id: 'usage-1', projectName: 'p', apiKeyId: 'key-1', model: 'glm-5.2', provider: 'vega',
      channelName: '腾讯渠道 A', status: 'succeeded', inputTokens: 100, outputTokens: 20,
      createdAt: '2026-12-03', platformMeasurement: {
        status: 'complete', metrics: { input_tokens: 7, output_tokens: 3, total_tokens: 10 },
        meterVersion: 'text-v2', tokenizerVersion: 'tiktoken-0.14.0-o200k-base', method: 'shadow_tokenizer',
      },
    }] };
    if (path.includes('/inference/channel-stats')) return { stats: [] };
    if (path.includes('/provider/channels')) return { channels: [] };
    if (path.includes('/model/catalog') || path.includes('/models')) return { models: [] };
    return { tasks: [] };
  });
  render(<ModelRelayPanel projects={[{ name: 'p', displayName: '项目' }]} apiKeys={[]} adminApi={api} />);
  expect(await screen.findByText('腾讯渠道 A')).toBeInTheDocument();
  expect(screen.getByText('供应商用量（诊断）')).toBeInTheDocument();
  expect(screen.getByText(/平台计量（影子，未计费）/)).toHaveTextContent('输入 Token 7');
  expect(screen.getByText(/平台计量（影子，未计费）/)).toHaveTextContent('text-v2');
});
