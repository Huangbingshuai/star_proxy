// Public, request-relevant channel differences only. Contract tests compare
// these capabilities with the backend's effective per-channel catalogue.
export const supplierLabels = {
  vega: 'Vega（腾讯云点播）',
  volcengine_ark: '火山引擎', deepseek: 'DeepSeek 官方', byteplus_modelark: 'BytePlus', maxmodel: 'MaxModel', modeltop: 'ModelTop',
  volcengine_speech: '豆包语音', aliyun_bailian: '阿里百炼', minimax: 'MiniMax',
};
export const supplierGroups = [
  { id: 'bytedance', label: '字节跳动' },
  { id: 'deepseek', label: 'DeepSeek' },
  { id: 'zhipu', label: '智谱' },
  { id: 'openai', label: 'OpenAI' },
  { id: 'tencent', label: '腾讯' },
  { id: 'alibaba', label: '阿里巴巴' },
  { id: 'minimax', label: 'MiniMax' },
];
export function modelManufacturer(id) {
  if (id.startsWith('deepseek-')) return 'deepseek';
  if (id.startsWith('glm-')) return 'zhipu';
  if (/^(doubao-|dreamina-|dola-)/.test(id)) return 'bytedance';
  if (id.startsWith('gpt-')) return 'openai';
  if (/^(vega-|wand-vega-)/.test(id)) return 'tencent';
  if (/^(wan|qwen)/.test(id)) return 'alibaba';
  if (id.startsWith('minimax-')) return 'minimax';
  throw new Error('Unknown model manufacturer: ' + id);
}
export const supplierPageId = model => 'model-' + model.id + (model.primary ? '' : '-' + model.provider);
export function primarySupplier(model) {
  if (model.id.startsWith('vega-') || model.id.startsWith('wand-vega-vl-')) return 'vega';
  if (model.id.startsWith('gpt-image-2.5') || model.id.endsWith('-filter-off')) return 'modeltop';
  if (model.id === 'gpt-image-2') return 'maxmodel';
  if (model.id.startsWith('dreamina-') || model.id.startsWith('dola-')) return 'byteplus_modelark';
  if (model.id.startsWith('wan')) return 'aliyun_bailian';
  if (model.id.startsWith('minimax')) return 'minimax';
  if (model.modality === 'audio') return 'volcengine_speech';
  return 'volcengine_ark';
}
export function supplierModels(model) {
  let variants;
  const withGroup = variants => {
    const text = ['deepseek-v4.1-flash', 'deepseek-v4-pro', 'glm-5.2'];
    const image = ['doubao-seedream-5.0-pro', 'dola-seedream-5.0-pro', 'dola-seedream-5.0-flash'];
    if (text.includes(model.id)) variants.push({ ...model, primary: false, provider: 'vega', supplierLabel: '腾讯云 TokenHub', capabilities: { chat: true, responses: true, stream: true } });
    if (image.includes(model.id)) variants.push({ ...model, primary: false, provider: 'vega', supplierLabel: '腾讯云 TokenHub', capabilities: { generations: true, imageInput: true, maxInputImages: 10, maxInputImageBytes: 30 * 1024 * 1024, maxN: 1, outputFormat: true } });
    return variants.map(variant => ({ ...variant, manufacturer: modelManufacturer(variant.id) }));
  };
  if (model.id === 'deepseek-v4.1-flash') return withGroup([
    { ...model, primary: true, provider: 'volcengine_ark', supplierLabel: '火山引擎' },
    { ...model, primary: false, provider: 'deepseek', supplierLabel: 'DeepSeek 官方', capabilities: { chat: true, responses: true, stream: true, imageInput: true } },
  ]);
  if (model.id === 'deepseek-v4-pro') return withGroup([
    { ...model, primary: true, provider: 'volcengine_ark', supplierLabel: '火山引擎' },
    { ...model, primary: false, provider: 'deepseek', supplierLabel: 'DeepSeek 官方', capabilities: { chat: true, responses: true, stream: true, imageInput: false } },
  ]);
  if (model.id === 'gpt-image-2') return withGroup([
    { ...model, summary: '同步文生图；单次 1 张结果', primary: true, provider: 'maxmodel', supplierLabel: 'MaxModel' },
    { ...model, summary: '同步文生图；最多 10 张，原生返回 Base64', primary: false, provider: 'modeltop', supplierLabel: 'ModelTop', capabilities: {
      generations: true, maxN: 10, billingMetric: 'image_tokens', billingUnit: 1000000,
      imageTokenBilling: true, qualityLevels: ['auto', 'low', 'medium', 'high'],
      customSizes: false, outputFormat: false,
    } },
  ]);
  if (/^dreamina-seedance-2\.(5|0)(-fast|-mini)?$/.test(model.id)) variants = [
    { ...model, primary: true, provider: 'byteplus_modelark', supplierLabel: 'BytePlus' },
    { ...model, primary: false, provider: 'modeltop', supplierLabel: 'ModelTop', capabilities: {
      ...model.capabilities, seed: true, returnLastFrame: true, cancelSupported: false,
      resolutions: model.id === 'dreamina-seedance-2.0' ? [...model.capabilities.resolutions, '4k'] : model.capabilities.resolutions,
      // This adapter doesn't accept output_format, including on 2.5.
      outputFormats: undefined,
    } },
  ];
  if (variants) return withGroup(variants);
  const provider = primarySupplier(model);
  return withGroup([{ ...model, primary: true, provider, supplierLabel: supplierLabels[provider] }]);
}
