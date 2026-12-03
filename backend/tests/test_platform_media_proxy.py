from __future__ import annotations

import time

import pytest

from app.errors import ApiError
from app.routers import openai_compat as openai_compat_module
from test_provider_relay import provision, relay_client


def _issue(relay, *, provider="vega", source_url="https://aigc-image.cos.myqcloud.com/result.png?sign=private"):
    return relay.media_resources.issue(
        owner_id="img_media_test",
        media_kind="image",
        position=0,
        api_key_id="media_key",
        project_name="media_project",
        model_alias="vega-image-1.0-lite",
        provider=provider,
        source_url=source_url,
    )


def test_media_capability_streams_allowlisted_content_and_is_not_call_logged(tmp_path, monkeypatch):
    with relay_client(tmp_path) as client:
        _, key, _ = provision(client, provider="vega", alias="vega-image-1.0-lite", upstream_model="ignored")
        relay = client.app.state.provider_relay
        url = _issue(relay)
        assert _issue(relay) == url
        token = url.rsplit("/", 1)[1]

        with relay.database.connect() as connection:
            before = connection.execute("SELECT COUNT(*) FROM request_logs").fetchone()[0]
            row = connection.execute(
                "SELECT source_url_ciphertext,public_token_ciphertext,expires_at FROM platform_media_resources "
                "WHERE owner_id='img_media_test'"
            ).fetchone()
        assert "sign=private" not in row["source_url_ciphertext"]
        assert token not in row["public_token_ciphertext"]
        assert row["expires_at"] > int(time.time())

        class Stream:
            content_type = "image/png"
            content_length = 4
            closed = False

            def iter_chunks(self):
                yield b"png!"

            def close(self):
                self.closed = True

        opened = []

        def open_stream(source_url, *, allowed_hosts, timeout_seconds):
            opened.append((source_url, allowed_hosts, timeout_seconds))
            return Stream()

        monkeypatch.setattr(openai_compat_module, "open_media_stream", open_stream)
        response = client.get(url, headers={"Authorization": "Bearer " + key})

        assert response.status_code == 200
        assert response.content == b"png!"
        assert response.headers["content-type"] == "image/png"
        assert response.headers["cache-control"] == "private, no-store"
        assert opened[0][0].endswith("?sign=private")
        assert opened[0][1] == frozenset({"aigc-image.cos.myqcloud.com", "*.cos.ap-guangzhou.myqcloud.com"})
        assert opened[0][2] == 180
        with client.app.state.database.connect() as connection:
            after = connection.execute("SELECT COUNT(*) FROM request_logs").fetchone()[0]
        assert after == before


def test_media_proxy_does_not_issue_link_for_unlisted_provider_host(tmp_path):
    with relay_client(tmp_path) as client:
        relay = client.app.state.provider_relay
        with pytest.raises(ApiError, match="生成媒体暂时不可用"):
            _issue(relay, provider="openai", source_url="https://unlisted.example/result.png")
        with relay.database.connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM platform_media_resources").fetchone()[0] == 0


def test_media_proxy_rejects_expired_capability_before_fetch(tmp_path, monkeypatch):
    with relay_client(tmp_path) as client:
        relay = client.app.state.provider_relay
        url = _issue(relay)
        with relay.database.connect() as connection:
            connection.execute(
                "UPDATE platform_media_resources SET expires_at=? WHERE owner_id='img_media_test'",
                (int(time.time()) - 1,),
            )
        monkeypatch.setattr(
            openai_compat_module, "open_media_stream",
            lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not connect")),
        )

        response = client.get(url)

        assert response.status_code == 410
        assert response.json()["error"]["code"] == "platform_media_expired"
