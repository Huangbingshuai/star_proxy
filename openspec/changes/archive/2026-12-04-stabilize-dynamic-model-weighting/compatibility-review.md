# 实施前兼容边界

- 前置 `dynamic-model-channel-weighting` 的任务状态为 10/10；当前代码的 `_dynamic_weights` 仍使用按项目、模型和成员集合的 60 秒混合统计，分类优化以此为起点。
- 并行 `unified-model-response-contract` 当前仍在实施，已修改 `provider_relay.py`、`database.py`、客户路由和文档；文本流使用 `ChatStreamMeter` / `ResponsesStreamMeter`，并引入平台计量、媒体代理和账务相关逻辑。
- 新首字测时必须与现有流式计量并存，不改变平台计量、流事件、渠道归属和计费；旧 `provider_request_metrics.duration_ms` 和报表保持原口径。
- 数据库新增分类字段必须与并行的 `platform_usage_measurements` 等增量迁移兼容，重复初始化保留双方表、索引和历史数据。
- 全局开关移除只影响中转功能控制；`require_enabled()` 内的凭证密钥准备、项目模型许可、业务 Key 和渠道可用性校验仍需保留。
- 并行工作仍未完成，实施前及修改共享文件前应复核最新内容；不得重置、覆盖或清理并行改动。前置规格在本变更归档前按用户授权另行同步或归档。
