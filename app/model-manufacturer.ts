export const manufacturerLabels: Record<string, string> = {
  anthropic: "Anthropic", baidu: "百度", bytedance: "字节跳动", deepseek: "DeepSeek",
  google: "Google", zhipu: "智谱", openai: "OpenAI", tencent: "腾讯",
  alibaba: "阿里巴巴", minimax: "MiniMax", xai: "xAI", unknown: "未分类",
};

export type CatalogManufacturer = { id: string; manufacturer?: string | null };

export function manufacturerIndex(items: CatalogManufacturer[]): Record<string, string> {
  return Object.fromEntries(items.map((item) => [item.id, item.manufacturer || "unknown"]));
}
