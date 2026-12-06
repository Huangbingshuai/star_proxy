from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import threading
from unittest.mock import patch

import pytest

from app.dynamic_weights import DynamicWeights
from app.security import ApiPrincipal
from test_provider_relay import provision, relay_client


def test_profiles_use_separate_samples_and_smooth_from_baseline(tmp_path: Path) -> None:
    with relay_client(tmp_path) as client:
        key, _, first = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        second = relay.create_channel(project_name="relay_project", name="second", provider="volcengine_ark",
                                      config={}, secret="test-secret-abcdefgh", actor_id="owner")
        ids = [first["id"], second["id"]]
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": cid, "weight": 1} for cid in ids], True, 1, "admin", "automatic")
        engine = DynamicWeights(relay.database)
        monotonic, wall = [100.0], [datetime.now(timezone.utc).timestamp()]
        engine.clock, engine.wall_clock = lambda: monotonic[0], lambda: wall[0]
        created = datetime.fromtimestamp(wall[0] - 10, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        with relay.database.connect() as connection:
            for index, cid in enumerate(ids):
                for n in range(20):
                    connection.execute(
                        "INSERT INTO provider_request_metrics "
                        "(id,api_key_id,project_name,model_alias,channel_id,channel_name,provider,operation,status,duration_ms,response_mode,score_duration_ms,created_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (f"{index}-{n}", key, "relay_project", "glm-5.2", cid, cid, "volcengine_ark", "chat",
                         "succeeded", 100 if index == 0 else 1000, "sync", 100 if index == 0 else 1000, created),
                    )
            connection.execute(
                "INSERT INTO provider_request_metrics "
                "(id,api_key_id,project_name,model_alias,channel_id,channel_name,provider,operation,status,duration_ms,response_mode,score_duration_ms,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("unknown", key, "relay_project", "glm-5.2", ids[0], ids[0], "volcengine_ark", "chat", "unknown", 1, "sync", 1, created),
            )
            connection.execute(
                "INSERT INTO provider_request_metrics "
                "(id,api_key_id,project_name,model_alias,channel_id,channel_name,provider,operation,status,duration_ms,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("legacy", key, "relay_project", "glm-5.2", ids[0], ids[0], "volcengine_ark", "chat", "succeeded", 1, created),
            )
        first_snapshot = engine.snapshot("relay_project", "glm-5.2", "chat", "sync")
        assert first_snapshot["channels"][ids[0]]["factor"] == 1
        assert first_snapshot["channels"][ids[0]]["sampleCount"] == 20
        stream = engine.snapshot("relay_project", "glm-5.2", "chat", "stream")
        assert stream["channels"][ids[0]]["sampleCount"] == 0
        monotonic[0] += 60
        wall[0] += 60
        refreshed = engine.snapshot("relay_project", "glm-5.2", "chat", "sync")
        assert refreshed["channels"][ids[0]]["factor"] == pytest.approx(1.2)
        assert refreshed["channels"][ids[1]]["factor"] == pytest.approx(0.8)
        assert engine.snapshot("relay_project", "glm-5.2", "chat", "sync") == refreshed
        monotonic[0] += 600
        wall[0] += 600
        later = engine.snapshot("relay_project", "glm-5.2", "chat", "sync")
        assert later["channels"][ids[0]]["factor"] == pytest.approx(1.44)
        assert later["channels"][ids[1]]["factor"] == pytest.approx(0.64)
        principal = ApiPrincipal(key, "relay_project")
        relay.dynamic_weights = engine
        relay.routing_random = lambda: 0.55
        assert relay.resolve(principal, "glm-5.2", operation="chat").channel_id == ids[0]
        assert relay.resolve(principal, "glm-5.2", operation="chat", compatible=lambda route: route.channel_id == ids[1]).channel_id == ids[1]
        with patch.object(engine, "snapshot", side_effect=AssertionError("unknown profile must not be scored")):
            relay.resolve(principal, "glm-5.2", operation="chat", response_mode="unknown")
        monotonic[0] += 60
        wall[0] += 60
        with patch.object(engine.database, "connect", side_effect=RuntimeError("temporary failure")):
            assert engine.snapshot("relay_project", "glm-5.2", "chat", "sync")["error"] is True
        recovered = engine.snapshot("relay_project", "glm-5.2", "chat", "sync")
        assert all(item["factor"] == 1 for item in recovered["channels"].values())
        monotonic[0] += 60
        wall[0] += 60
        assert engine.snapshot("relay_project", "glm-5.2", "chat", "sync")["channels"][ids[0]]["factor"] == pytest.approx(1.2)
        for _ in range(10):
            monotonic[0] += 60
            wall[0] += 60
            bounded = engine.snapshot("relay_project", "glm-5.2", "chat", "sync")["channels"]
            assert all(0.5 <= item["factor"] <= 2.0 for item in bounded.values())
        assert bounded[ids[0]]["factor"] == pytest.approx(bounded[ids[0]]["targetFactor"])
        assert bounded[ids[1]]["factor"] == 0.5
        assert engine.snapshot("relay_project", "glm-5.2", "chat", "stream")["channels"][ids[0]]["factor"] == 1
        third = relay.create_channel(project_name="relay_project", name="third", provider="volcengine_ark",
                                     config={}, secret="third-secret-abcdefgh", actor_id="owner")
        with relay.database.connect() as connection:
            for n in range(20):
                connection.execute(
                    "INSERT INTO provider_request_metrics "
                    "(id,api_key_id,project_name,model_alias,channel_id,channel_name,provider,operation,status,duration_ms,response_mode,score_duration_ms,created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f"third-{n}", key, "relay_project", "glm-5.2", third["id"], "third", "volcengine_ark", "chat", "succeeded", 1000, "sync", 1000, created),
                )
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": cid, "weight": 1} for cid in [*ids, third["id"]]], True, 2, "admin", "automatic")
        assert engine.snapshot("relay_project", "glm-5.2", "chat", "sync")["channels"][ids[0]]["factor"] == 1
        for _ in range(8):
            monotonic[0] += 60
            wall[0] += 60
            upper = engine.snapshot("relay_project", "glm-5.2", "chat", "sync")["channels"][ids[0]]["factor"]
        assert upper == 2
        members = [{"channelId": cid, "weight": 3 if cid == ids[0] else 1} for cid in [*ids, third["id"]]]
        relay.set_model_channel_group("relay_project", "glm-5.2", members, True, 3, "admin", "automatic")
        assert engine.snapshot("relay_project", "glm-5.2", "chat", "sync")["channels"][ids[0]]["factor"] == 2
        relay.set_model_channel_group("relay_project", "glm-5.2", members, True, 4, "admin", "manual")
        relay.set_model_channel_group("relay_project", "glm-5.2", members, True, 5, "admin", "automatic")
        assert engine.snapshot("relay_project", "glm-5.2", "chat", "sync")["channels"][ids[0]]["factor"] == 1
        restarted = DynamicWeights(relay.database)
        restarted.clock, restarted.wall_clock = lambda: monotonic[0], lambda: wall[0]
        assert restarted.snapshot("relay_project", "glm-5.2", "chat", "sync")["channels"][ids[0]]["factor"] == 1
        with relay.database.connect() as connection:
            assert connection.execute("SELECT weight FROM project_model_channels WHERE project_name=? AND model_alias=? AND channel_id=?", ("relay_project", "glm-5.2", ids[0])).fetchone()[0] == 3
        monotonic[0] += 3000
        wall[0] += 3000
        expired = engine.snapshot("relay_project", "glm-5.2", "chat", "sync")
        assert all(item["factor"] == 1 for item in expired["channels"].values())


def test_parallel_refresh_and_window_expiry_fail_safe(tmp_path: Path) -> None:
    with relay_client(tmp_path) as client:
        key, _, first = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        second = relay.create_channel(project_name="relay_project", name="second", provider="volcengine_ark",
                                      config={}, secret="test-secret-abcdefgh", actor_id="owner")
        ids = [first["id"], second["id"]]
        relay.set_model_channel_group("relay_project", "glm-5.2", [{"channelId": cid, "weight": 1} for cid in ids], True, 1, "admin", "automatic")
        engine = DynamicWeights(relay.database)
        clock, wall = [100.0], [datetime.now(timezone.utc).timestamp()]
        engine.clock, engine.wall_clock = lambda: clock[0], lambda: wall[0]
        created = datetime.fromtimestamp(wall[0] - 3500, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        with relay.database.connect() as connection:
            for index, cid in enumerate(ids):
                for n in range(20):
                    connection.execute(
                        "INSERT INTO provider_request_metrics "
                        "(id,api_key_id,project_name,model_alias,channel_id,channel_name,provider,operation,status,duration_ms,response_mode,score_duration_ms,created_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (f"expiry-{index}-{n}", key, "relay_project", "glm-5.2", cid, cid, "volcengine_ark", "chat", "succeeded", 1,
                         "stream", 100 if index == 0 else 1000, created),
                    )
        engine.snapshot("relay_project", "glm-5.2", "chat", "stream")
        clock[0] += 60
        wall[0] += 60
        with ThreadPoolExecutor(max_workers=8) as pool:
            snapshots = list(pool.map(lambda _: engine.snapshot("relay_project", "glm-5.2", "chat", "stream"), range(16)))
        assert all(item["channels"][ids[0]]["factor"] == pytest.approx(1.2) for item in snapshots)
        clock[0] += 41
        wall[0] += 41
        expired = engine.snapshot("relay_project", "glm-5.2", "chat", "stream")
        assert all(item["factor"] == 1 and item["status"] == "insufficient" for item in expired["channels"].values())


def test_slow_profile_query_does_not_lock_another_profile(tmp_path: Path) -> None:
    with relay_client(tmp_path) as client:
        _, _, first = provision(client, provider="volcengine_ark", alias="glm-5.2", upstream_model="ignored")
        relay = client.app.state.provider_relay
        engine = DynamicWeights(relay.database)
        entered, release = threading.Event(), threading.Event()
        connect = engine.database.connect

        @contextmanager
        def slow_connect():
            if threading.current_thread().name == "slow-weight-query":
                entered.set()
                assert release.wait(timeout=5)
            with connect() as connection:
                yield connection

        with patch.object(engine.database, "connect", slow_connect):
            worker = threading.Thread(name="slow-weight-query", target=lambda: engine.snapshot("relay_project", "glm-5.2", "chat", "sync"))
            worker.start()
            try:
                assert entered.wait(timeout=5)
                result = engine.snapshot("relay_project", "glm-5.2", "chat", "stream")
                assert result["channels"][first["id"]]["factor"] == 1
            finally:
                release.set()
                worker.join(timeout=5)
            assert not worker.is_alive()
