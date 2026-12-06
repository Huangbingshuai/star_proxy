import { AudioLines, FileCode2, ImageIcon, Layers3, MessageSquareTextRegular, type MingCuteIcon } from "./icons";

import type { ModelPrice, TocModel } from "./api";

export const modalityLabels: Record<TocModel["modality"], string> = {
  text: "文本",
  image: "图像",
  video: "视频",
  audio: "音频",
  embedding: "向量",
};

export const modalityIcons: Record<TocModel["modality"], MingCuteIcon> = {
  text: MessageSquareTextRegular,
  image: ImageIcon,
  video: FileCode2,
  audio: AudioLines,
  embedding: Layers3,
};

export const metricLabels: Record<string, string> = {
  input_tokens: "输入 Token",
  cached_input_tokens: "缓存输入 Token",
  output_tokens: "输出 Token",
  image: "生成图片",
  video_second: "视频时长",
  characters: "输入字符",
  audio_second: "音频时长",
};

export function capabilityLabels(model: TocModel) {
  const caps = model.capabilities;
  if (model.modality === "text") {
    return [
      ...(caps.chat ? ["Chat"] : []),
      ...(caps.responses ? ["Responses"] : []),
      ...(caps.stream ? ["流式"] : []),
    ];
  }
  if (model.modality === "image") {
    return [
      ...(caps.generations || caps.imageGeneration ? ["图片生成"] : []),
      ...(caps.imageInput ? ["图片输入"] : []),
      ...(caps.maxInputImages ? [`最多 ${caps.maxInputImages} 张输入图`] : []),
      ...(typeof caps.maxInputImageBytes === "number" ? [`单张输入图最多 ${(caps.maxInputImageBytes / 1024 / 1024).toLocaleString("zh-CN")} MB`] : []),
      ...(caps.maxN ? [`单次最多生成 ${caps.maxN} 张`] : []),
    ];
  }
  if (model.modality === "video") {
    return [
      ...(caps.videoGeneration ? ["视频生成"] : []),
      ...(caps.asyncTasks ? ["异步任务"] : []),
      ...(caps.cancelSupported ? ["支持取消"] : []),
    ];
  }
  return [];
}

export function modelDescription(model: TocModel) {
  if (model.modality === "text") return "对话、推理和文本生成";
  if (model.modality === "image") return "图像生成能力与接入方式";
  if (model.modality === "video") return "视频生成能力与接入方式";
  return "查看模型能力与接入方式";
}

export function requestLimitLabel(model: TocModel) {
  const limits = model.requestLimits;
  if (!limits) return "以模型目录为准";
  if (model.modality === "text") {
    return `请求体 ≤${Math.round(limits.maxRequestBytes / 1024)} KiB · 最多 ${limits.maxMessages} 条消息 · 输出 ≤${limits.maxOutputTokens} Token · 单次预占 ≤¥${limits.maxReservationYuan}`;
  }
  if (model.modality === "image") {
    return `单次最多 ${limits.maxImagesPerRequest} 张（含参考图）· 输出尺寸 ≤2K · 单次预占 ≤¥${limits.maxReservationYuan}`;
  }
  if (model.modality === "video") {
    const resolutions = limits.supportedResolutions?.join("、") || `≤${limits.maxResolution}`;
    return `时长 ${limits.minDurationSeconds}–${limits.maxDurationSeconds} 秒 · 支持 ${resolutions} · 单次预占 ≤¥${limits.maxReservationYuan}`;
  }
  return "以模型目录为准";
}

export function modelSnippet(model: TocModel) {
  const prefix = `from openai import OpenAI\n\nclient = OpenAI(\n    base_url="${window.location.origin}/v1",\n    api_key="<YOUR_API_KEY>",\n)\n\n`;
  if (model.modality === "text" && model.capabilities.chat) {
    return `${prefix}response = client.chat.completions.create(\n    model="${model.id}",\n    messages=[{"role": "user", "content": "你好"}],\n)\nprint(response.choices[0].message.content)`;
  }
  if (model.modality === "text" && model.capabilities.responses) {
    return `${prefix}response = client.responses.create(\n    model="${model.id}",\n    input="你好",\n)\nprint(response.output_text)`;
  }
  if (model.modality === "image") {
    return `${prefix}result = client.images.generate(\n    model="${model.id}",\n    prompt="描述你想生成的图像",\n    n=1,\n    extra_headers={"Idempotency-Key": "<UNIQUE_REQUEST_ID>"},\n)\nprint(result.data[0].url)`;
  }
  if (model.modality === "video") {
    const duration = model.requestLimits?.maxDurationSeconds ?? 10;
    const resolutions = model.requestLimits?.supportedResolutions ?? ["720p"];
    const resolution = resolutions.includes("720p") ? "720p" : resolutions[0] ?? "720p";
    return `curl -X POST "${window.location.origin}/api/v3/contents/generations/tasks" \\\n  -H "Authorization: Bearer <YOUR_API_KEY>" \\\n  -H "Content-Type: application/json" \\\n  -H "Idempotency-Key: <UNIQUE_REQUEST_ID>" \\\n  -d '{"model":"${model.id}","duration":${duration},"resolution":"${resolution}","content":[{"type":"text","text":"描述你想生成的视频"}]}'`;
  }
  return `curl "${window.location.origin}/v1/models" \\\n  -H "Authorization: Bearer <YOUR_API_KEY>"`;
}

export function unitLabel(price: ModelPrice) {
  const count = price.unitSize.toLocaleString("zh-CN");
  const dimension = price.dimension ? ` · ${price.dimension}` : "";
  return `每 ${count} ${price.unit}${dimension}`;
}
