"""Startup recovery for historical Tencent VOD resource tasks.

The VOD provider adapter is retired. This module only records interrupted
creates as outcome-unknown; it never sends requests or deletes old records.
"""
from __future__ import annotations

import json


class VegaResources:
    def __init__(self, relay):
        self.database = relay.database

    def recover_interrupted_creates(self) -> None:
        # An interrupted VOD submission may have reached the supplier. Preserve
        # the task and mark its outcome unknown; never replay a paid operation.
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE inference_tasks SET status='failed',error_code='provider_outcome_unknown',"
                "error_message='服务重启前的素材或活体创建结果未确认；腾讯云点播接口已退役',"
                "metadata_json=?,completed_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP "
                "WHERE operation IN ('vega_CreateAigcMaterial','vega_CreateAigcLivenessValidate') "
                "AND status IN ('queued','running') AND upstream_task_id IS NULL",
                (json.dumps({"outcomeUnknown": True}),),
            )
