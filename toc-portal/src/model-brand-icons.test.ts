import { describe, expect, it } from "vitest";

import { modelBranding } from "./model-brand-icons";

describe("model supplier icons", () => {
  it("matches current directory manufacturer values to bundled provider assets", () => {
    expect(modelBranding({ id: "deepseek-v4-flash", manufacturer: "deepseek" })?.label).toBe("DeepSeek");
    expect(modelBranding({ id: "gpt-4.1-mini", manufacturer: "openai" })?.label).toBe("OpenAI");
    expect(modelBranding({ id: "wan-video", manufacturer: "alibaba" })?.label).toBe("阿里巴巴");
    expect(modelBranding({ id: "glm-5.2", manufacturer: "智谱" })?.label).toBe("智谱");
  });

  it("recognizes a named model family when manufacturer metadata is absent", () => {
    expect(modelBranding({ id: "claude-sonnet-4", manufacturer: null })?.label).toBe("Anthropic");
  });

  it("returns no brand asset for an unknown supplier so the page can show its modality icon", () => {
    expect(modelBranding({ id: "example-model", manufacturer: "未收录的供应商" })).toBeUndefined();
  });
});
