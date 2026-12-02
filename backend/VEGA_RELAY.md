# 腾讯云 TokenHub Vega 接入

当前 Vega 渠道用于腾讯云 TokenHub；新的凭证仅接受 JSON 中的 `apiKey`，由现有供应商凭证库加密保存。控制台不得继续要求 VOD SecretId、SecretKey、SubAppId、站点配置或 Vega-VL API Token。

## 当前支持目录

| 本站别名 | 固定 TokenHub 模型 | 任务接口 |
|---|---|---|
| `vega-1.0-lite` | `wand-vega-video-1.0-lite` | `/v1/wand/vega-videos/tasks` |
| `vega-image-1.0-lite` | `wand-vega-image-lite` | `/v1/wand/vega-images/generations` |
| `vega-image-1.0-flash` | `wand-vega-image-flash` | `/v1/wand/vega-images/generations` |
| `vega-image-1.0-pro` | `wand-vega-image-pro` | `/v1/wand/vega-images/generations` |
| `deepseek-v4-pro`、`deepseek-v4.1-flash`、`glm-5.2` | 与本站别名相同 | `/v1/chat/completions`、`/v1/responses` |
| `doubao-seedream-5.0-pro`、`dola-seedream-5.0-pro` | `seedream-image-v5.0-pro` | `/v1/wand/si-image/generation` |
| `dola-seedream-5.0-flash` | `seedream-image-v5.0-flash` | `/v1/wand/si-image/generation` |

TokenHub 固定官方主机为 `https://tokenhub.tencentmaas.com`，使用 Bearer API Key。客户不能指定上游主机或模型 ID。图片和视频各使用官方任务查询接口；结果 URL 有效期12小时，不自动转存TOS。

新建的兼容渠道会出现在模型渠道配置中，初始未勾选，不参与流量分配。Seedream 只支持官方接口允许的参数和尺寸；官方已将 Seedream 5.0 Lite 下线，故不将其映射至腾讯渠道。Seedream 结果由腾讯同步返回，本站使用幂等键缓存并保护重复提交；其 `tokenhub_usage.total_tokens` 仅保存为总 Token，不推算输入和输出 Token。模型是否能调用取决于腾讯账号是否开通该模型及后付费。

## 退役与历史记录

四款其他 Vega 视频模型和三款 Vega-VL 模型保留目录历史行但禁用新调用。云点播 TC3 适配和素材/活体请求代码已移除。切换前已完成任务可读取本地缓存；未完成旧视频/图片任务的查询与幂等重放返回 HTTP 410 `legacy_vod_retired`，不会联系旧供应商或改投 TokenHub。任务、资源、用量、账单及旧凭证版本记录保留。

TokenHub不提供本项目原有的VOD素材登记、素材组或真人活体接口；`/v1/vega/{action}` 已退役并返回 HTTP 410 `legacy_vod_retired`。历史资源记录不迁移、不删除。

## 计费

已有客户销售价保留。TokenHub文档未确认可计费视频秒数，本站不以请求时长估算视频用量；未知用量进入待核算。旧VOD价格不能代表TokenHub供应商成本，因此TokenHub供应商成本不从旧VOD价目推断。图片只按真实返回张数计量；输入图计量只有上游明确返回时才记录。

真实供应商调用会产生费用。本文档和自动化流程不执行真实调用，渠道连通检查保持手动说明；自动化测试应使用MockTransport。
