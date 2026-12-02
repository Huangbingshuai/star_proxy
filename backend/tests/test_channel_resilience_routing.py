from app.channel_health import ChannelHealth
from app.security import ApiPrincipal
import httpx
from test_provider_relay import provision, relay_client


def test_resilient_selection_skips_open_and_previously_attempted_channels(tmp_path):
    with relay_client(tmp_path) as client:
        key_id, _, first = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        second = relay.create_channel(project_name="relay_project", name="second", provider="volcengine_ark", config={}, secret="placeholder-secret", actor_id="admin")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": first["id"], "weight": 99}, {"channelId": second["id"], "weight": 1}], True, group["version"], "admin")
        relay.routing_random = lambda: 0
        principal = ApiPrincipal(key_id, "relay_project")
        expected = relay.resolve(principal, "glm-5.2", operation="chat")
        other = second["id"] if expected.channel_id == first["id"] else first["id"]
        alternative = relay.resolve(principal, "glm-5.2", operation="chat", resilient=True, excluded_channels={expected.channel_id})
        assert alternative.channel_id == other
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        health.failure(health.acquire("relay_project", "glm-5.2", expected.channel_id), "connect")
        assert relay.resolve(principal, "glm-5.2", operation="chat", resilient=True).channel_id == other


def test_text_connect_failure_switches_once_but_read_timeout_never_replays(tmp_path):
    for error_type, expected_status, expected_calls in ((httpx.ConnectError, 200, 2), (httpx.ReadTimeout, 504, 1)):
        with relay_client(tmp_path / error_type.__name__) as client:
            key_id, key, first = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
            relay = client.app.state.provider_relay
            second = relay.create_channel(project_name="relay_project", name="second", provider="volcengine_ark", config={}, secret="second-secret", actor_id="admin")
            group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
            relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": first["id"], "weight": 1}, {"channelId": second["id"], "weight": 1}], True, group["version"], "admin")
            relay.routing_random = lambda: 0
            attempted = []
            def handle(request):
                attempted.append(request.headers["authorization"])
                if len(attempted) == 1:
                    raise error_type("simulated failure", request=request)
                return httpx.Response(200, json={"id": "ok", "model": "upstream", "choices": [], "usage": {"total_tokens": 1}})
            relay.transport = httpx.MockTransport(handle)
            response = client.post("/v1/chat/completions", headers={"Authorization": "Bearer " + key}, json={"model": "glm-5.2", "messages": []})
            assert response.status_code == expected_status
            assert len(attempted) == expected_calls
            if expected_calls == 2:
                assert attempted[0] != attempted[1]


def test_stream_connect_failure_switches_before_any_output(tmp_path):
    with relay_client(tmp_path) as client:
        _, key, first = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        second = relay.create_channel(project_name="relay_project", name="second", provider="volcengine_ark", config={}, secret="second-secret", actor_id="admin")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": first["id"], "weight": 1}, {"channelId": second["id"], "weight": 1}], True, group["version"], "admin")
        relay.routing_random = lambda: 0
        calls = []
        def handle(request):
            calls.append(request.headers["authorization"])
            if len(calls) == 1:
                raise httpx.ConnectError("simulated", request=request)
            return httpx.Response(200, text='data: {"id":"ok","model":"upstream","choices":[]}\n\ndata: [DONE]\n\n')
        relay.transport = httpx.MockTransport(handle)
        response = client.post("/v1/chat/completions", headers={"Authorization": "Bearer " + key}, json={"model": "glm-5.2", "messages": [], "stream": True})
        assert response.status_code == 200
        assert '"id":"ok"' in response.text
        assert len(calls) == 2 and calls[0] != calls[1]


def test_stream_interruption_after_output_never_replays(tmp_path):
    class BrokenStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"id":"partial","choices":[]}\n\n'
            raise httpx.ReadError("interrupted")

    with relay_client(tmp_path) as client:
        _, key, first = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        second = relay.create_channel(project_name="relay_project", name="second", provider="volcengine_ark", config={}, secret="second-secret", actor_id="admin")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": first["id"], "weight": 1}, {"channelId": second["id"], "weight": 1}], True, group["version"], "admin")
        calls = []
        def handle(request):
            calls.append(1)
            return httpx.Response(200, stream=BrokenStream())
        relay.transport = httpx.MockTransport(handle)
        response = client.post("/v1/chat/completions", headers={"Authorization": "Bearer " + key}, json={"model": "glm-5.2", "messages": [], "stream": True})
        assert '"id":"partial"' in response.text
        assert "provider_unreachable" in response.text
        assert len(calls) == 1


def test_image_connection_failure_retries_one_logical_task(tmp_path):
    with relay_client(tmp_path) as client:
        _, key, first = provision(client, provider="modeltop", alias="gpt-image-2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        second = relay.create_channel(project_name="relay_project", name="second", provider="modeltop", config={}, secret="second-secret", actor_id="admin")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "gpt-image-2")
        relay.set_model_channel_group("relay_project", "gpt-image-2", [{"channelId": first["id"], "weight": 1}, {"channelId": second["id"], "weight": 1}], True, group["version"], "admin")
        relay.routing_random = lambda: 0
        calls = []
        def handle(request):
            calls.append(request.headers["authorization"])
            if len(calls) == 1:
                raise httpx.ConnectError("simulated", request=request)
            return httpx.Response(200, json={"data": [{"b64_json": "aGVsbG8="}]})
        relay.transport = httpx.MockTransport(handle)
        headers = {"Authorization": "Bearer " + key, "Idempotency-Key": "safe-image"}
        payload = {"model": "gpt-image-2", "prompt": "cup"}
        response = client.post("/v1/images/generations", headers=headers, json=payload)
        assert response.status_code == 200, response.text
        assert len(calls) == 2 and calls[0] != calls[1]
        assert client.post("/v1/images/generations", headers=headers, json=payload).status_code == 200
        with relay.database.connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM inference_tasks WHERE idempotency_key='safe-image'").fetchone()[0] == 1
