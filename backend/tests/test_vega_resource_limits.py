"""Retired VOD resource endpoints preserve history and never call a supplier."""
import hashlib
import json

import httpx
from fastapi.testclient import TestClient

from app.security import ApiPrincipal
from app.vega_resources import VegaResources
from conftest import create_key, create_project
from test_provider_relay import relay_client


def setup(client):
    create_project(client, "vega_project")
    key_id, key = create_key(client, "vega_project", "vega-key")
    relay = client.app.state.provider_relay
    channel = relay.create_channel(project_name="vega_project", name="TokenHub", provider="vega",
        config={}, secret=json.dumps({"apiKey": "tokenhub-example-key-123456"}), actor_id="super")
    relay.set_model_channel_group("vega_project", "vega-1.0-lite", [{"channelId": channel["id"], "weight": 1}], True, 0, "admin")
    return key_id, key, channel


def test_vod_resource_routes_return_410_without_deleting_history_or_calling_provider(tmp_path):
    with relay_client(tmp_path) as client:
        key_id, key, channel = setup(client)
        relay = client.app.state.provider_relay
        calls = []
        relay.transport = httpx.MockTransport(lambda request: calls.append(request) or httpx.Response(200, json={}))
        resource_hash = hashlib.sha256(b"historical-asset").hexdigest()
        with relay.database.connect() as connection:
            connection.execute("INSERT INTO vega_resources(api_key_id,project_name,channel_id,kind,resource_hash) VALUES (?,?,?,?,?)",
                (key_id, "vega_project", channel["id"], "AssetId", resource_hash))
        for action in ("CreateAigcMaterial", "DescribeTaskDetail", "ModifyAigcMaterialGroup", "CreateAigcLivenessValidate"):
            result = client.post("/v1/vega/" + action, json={"model": "vega-1.0-lite"},
                                 headers={"Authorization": "Bearer " + key})
            assert result.status_code == 410, result.text
            assert result.json()["error"]["code"] == "legacy_vod_retired"
        assert calls == []
        with relay.database.connect() as connection:
            assert connection.execute("SELECT resource_hash FROM vega_resources").fetchone()[0] == resource_hash


def test_interrupted_legacy_resource_tasks_are_not_replayed_and_rows_remain(tmp_path):
    with relay_client(tmp_path) as client:
        key_id, _, channel = setup(client)
        relay = client.app.state.provider_relay
        principal = ApiPrincipal(key_id, "vega_project")
        route = relay.resolve(principal, "vega-1.0-lite")
        task_ids = {}
        for name in ("interrupted", "accepted", "complete"):
            task, _ = relay._create_task(principal, route, "vega_CreateAigcMaterial", {"name": name}, name)
            task_ids[name] = task["id"]
        with relay.database.connect() as connection:
            connection.execute("UPDATE inference_tasks SET upstream_task_id='accepted-upstream' WHERE id=?", (task_ids["accepted"],))
            connection.execute("UPDATE inference_tasks SET status='succeeded' WHERE id=?", (task_ids["complete"],))
            connection.execute("INSERT INTO vega_resources(api_key_id,project_name,channel_id,kind,resource_hash,source_task_id) VALUES (?,?,?,?,?,?)",
                (key_id, "vega_project", channel["id"], "AssetId", hashlib.sha256(b"old").hexdigest(), task_ids["complete"]))
        recovery = VegaResources(relay)
        recovery.recover_interrupted_creates()
        recovery.recover_interrupted_creates()
        with relay.database.connect() as connection:
            rows = {row["id"]: row for row in connection.execute("SELECT * FROM inference_tasks")}
            assert rows[task_ids["interrupted"]]["status"] == "failed"
            assert rows[task_ids["interrupted"]]["error_code"] == "provider_outcome_unknown"
            assert rows[task_ids["accepted"]]["status"] == "queued"
            assert rows[task_ids["complete"]]["status"] == "succeeded"
            assert connection.execute("SELECT COUNT(*) FROM vega_resources").fetchone()[0] == 1
