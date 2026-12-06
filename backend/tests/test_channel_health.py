from concurrent.futures import ThreadPoolExecutor

from app.channel_health import ChannelHealth
from conftest import ADMIN_HEADERS
from test_provider_relay import provision, relay_client


def test_cooldown_probe_and_late_results_are_isolated(tmp_path):
    now = [100.0]
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        health = ChannelHealth(client.app.state.database, threshold=3, cooldown_seconds=60, clock=lambda: now[0])
        key = ("relay_project", "glm-5.2", channel["id"])
        for _ in range(3):
            ticket = health.acquire(*key)
            assert ticket is not None
            health.failure(ticket, "connect")
        assert health.acquire(*key) is None
        now[0] = 160.0
        with ThreadPoolExecutor(max_workers=8) as executor:
            tickets = list(executor.map(lambda _: health.acquire(*key), range(8)))
        probes = [ticket for ticket in tickets if ticket is not None]
        assert len(probes) == 1
        old_probe = probes[0]
        now[0] += 4000
        replacement = health.acquire(*key)
        assert replacement is not None
        health.success(old_probe)
        assert health.acquire(*key) is None
        health.success(replacement)
        assert health.acquire(*key) is not None


def test_success_cannot_reenable_manually_disabled_channel(tmp_path):
    now = [100.0]
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=1, clock=lambda: now[0])
        key = ("relay_project", "glm-5.2", channel["id"])
        health.failure(health.acquire(*key), "connect")
        now[0] += 1
        probe = health.acquire(*key)
        relay.set_channel_status(channel["id"], False)
        health.success(probe)
        assert health.acquire(*key) is None
        relay.set_channel_status(channel["id"], True)
        assert health.acquire(*key).probe_token is not None


def test_concurrent_failure_after_success_starts_new_failure_sequence(tmp_path):
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        health = ChannelHealth(client.app.state.database, threshold=1, cooldown_seconds=60)
        key = ("relay_project", "glm-5.2", channel["id"])
        success = health.acquire(*key)
        failure = health.acquire(*key)
        health.success(success)
        health.failure(failure, "connect")
        assert health.acquire(*key) is None


def test_weight_edit_preserves_cooldown_across_service_restart(tmp_path):
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        key = ("relay_project", "glm-5.2", channel["id"])
        health.failure(health.acquire(*key), "connect")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": channel["id"], "weight": 3}], True, group["version"], "admin")
        restarted = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        assert restarted.acquire(*key) is None


def test_old_inflight_result_does_not_affect_removed_and_readded_channel(tmp_path):
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        key = ("relay_project", "glm-5.2", channel["id"])
        stale = health.acquire(*key)
        with relay.database.connect() as connection:
            connection.execute("DELETE FROM project_model_channels WHERE project_name=? AND model_alias=? AND channel_id=?", key)
            connection.execute("INSERT INTO project_model_channels(project_name,model_alias,channel_id,weight) VALUES (?,?,?,1)", key)
        current = health.acquire(*key)
        health.failure(stale, "connect")
        assert health.acquire(*key) is not None
        health.failure(current, "connect")
        assert health.acquire(*key) is None


def test_old_inflight_result_does_not_affect_disabled_and_reenabled_model(tmp_path):
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        key = ("relay_project", "glm-5.2", channel["id"])
        stale = health.acquire(*key)
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": channel["id"], "weight": 1}], False, group["version"], "admin")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": channel["id"], "weight": 1}], True, group["version"], "admin")
        health.failure(stale, "connect")
        assert health.acquire(*key) is not None


def test_late_probe_success_cannot_restore_disabled_and_reenabled_model(tmp_path):
    now = [100.0]
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=10, clock=lambda: now[0])
        key = ("relay_project", "glm-5.2", channel["id"])
        health.failure(health.acquire(*key), "connect")
        now[0] += 10
        stale_probe = health.acquire(*key)
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": channel["id"], "weight": 1}], False, group["version"], "admin")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": channel["id"], "weight": 1}], True, group["version"], "admin")
        health.success(stale_probe)
        with relay.database.connect() as connection:
            row = connection.execute("SELECT state,failure_count FROM channel_health WHERE project_name=? AND model_alias=? AND channel_id=?", key).fetchone()
            assert tuple(row) == ("open", 1)


def test_expired_probe_cannot_restore_channel(tmp_path):
    now = [100.0]
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        health = ChannelHealth(client.app.state.database, threshold=1, cooldown_seconds=1, clock=lambda: now[0])
        key = ("relay_project", "glm-5.2", channel["id"])
        health.failure(health.acquire(*key), "connect")
        now[0] += 1
        probe = health.acquire(*key)
        now[0] += 3661
        health.success(probe)
        replacement = health.acquire(*key)
        assert replacement is not None and replacement.probe_token is not None


def test_old_credential_failure_does_not_poison_rotated_channel(tmp_path):
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        key = ("relay_project", "glm-5.2", channel["id"])
        old = health.acquire(*key)
        relay.rotate_channel_secret(channel["id"], "new-placeholder-key", "admin")
        health.failure(old, "connect")
        assert health.acquire(*key) is not None


def test_health_is_isolated_between_models_on_same_channel(tmp_path):
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        relay.set_model_channel_group("relay_project", "deepseek-v4.1-flash", [{"channelId": channel["id"], "weight": 1}], True, 0, "admin")
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        glm = ("relay_project", "glm-5.2", channel["id"])
        deepseek = ("relay_project", "deepseek-v4.1-flash", channel["id"])
        health.failure(health.acquire(*glm), "connect")
        assert health.acquire(*glm) is None
        assert health.acquire(*deepseek) is not None


def test_probe_can_renew_and_abandon_without_incrementing_failures(tmp_path):
    now = [100.0]
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        health = ChannelHealth(client.app.state.database, threshold=1, cooldown_seconds=10, clock=lambda: now[0])
        key = ("relay_project", "glm-5.2", channel["id"])
        health.failure(health.acquire(*key), "connect")
        now[0] += 10
        probe = health.acquire(*key)
        now[0] += 3600
        assert health.renew(probe)
        now[0] += 100
        assert health.acquire(*key) is None
        health.abandon(probe)
        with health.database.connect() as connection:
            row = connection.execute("SELECT failure_count,state FROM channel_health WHERE project_name=? AND model_alias=? AND channel_id=?", key).fetchone()
            assert tuple(row) == (1, "open")


def test_project_model_group_exposes_only_redacted_health_summary(tmp_path):
    from fastapi.testclient import TestClient
    from conftest import ADMIN_HEADERS
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        key = ("relay_project", "glm-5.2", channel["id"])
        health.failure(health.acquire(*key), "connect")
        group = next(item for item in relay.project_models("relay_project") if item["model"] == "glm-5.2")
        summary = group["channels"][0]["health"]
        assert summary["state"] == "open"
        assert summary["failureCount"] == 1
        assert summary["lastErrorClass"] == "connect"
        assert summary["cooldownUntil"] is not None
        assert "secret" not in str(summary).lower()
        response = client.get("/api/internal/project/relay_project/models", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        assert '"lastErrorClass":"connect"' in response.text
        assert "secret-modeltop" not in response.text
        with TestClient(client.app) as anonymous:
            assert anonymous.get("/api/internal/project/relay_project/models").status_code == 401


def test_health_summary_is_scoped_to_requested_project(tmp_path):
    with relay_client(tmp_path) as client:
        _, _, channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        _, _, other_channel = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored", project_name="other_project")
        relay = client.app.state.provider_relay
        health = ChannelHealth(relay.database, threshold=1, cooldown_seconds=60)
        health.failure(health.acquire("relay_project", "glm-5.2", channel["id"]), "connect")
        health.failure(health.acquire("other_project", "glm-5.2", other_channel["id"]), "server")
        own = client.get("/api/internal/project/relay_project/models", headers=ADMIN_HEADERS)
        other = client.get("/api/internal/project/other_project/models", headers=ADMIN_HEADERS)
        assert own.status_code == other.status_code == 200
        own_model = next(item for item in own.json()["models"] if item["model"] == "glm-5.2")
        other_model = next(item for item in other.json()["models"] if item["model"] == "glm-5.2")
        assert [item["channelId"] for item in own_model["channels"]] == [channel["id"]]
        assert own_model["channels"][0]["health"]["lastErrorClass"] == "connect"
        assert [item["channelId"] for item in other_model["channels"]] == [other_channel["id"]]
        assert other_model["channels"][0]["health"]["lastErrorClass"] == "server"
