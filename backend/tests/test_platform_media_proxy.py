from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest

from app.errors import ApiError
from app.platform_media_proxy import _upstream_expiry, allowed_output_hosts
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


def test_media_proxy_expiry_parser_supports_provider_signatures_and_ignores_invalid_values():
    issued_at = int(datetime(2026, 12, 4, tzinfo=timezone.utc).timestamp())
    assert _upstream_expiry("https://cdn.test/a?Expires=200&expires=300") == 200
    assert _upstream_expiry("https://cdn.test/a?q-sign-time=100%3B500") == 500
    assert _upstream_expiry("https://cdn.test/a?X-Tos-Date=20261204T000000Z&X-Tos-Expires=60") == issued_at + 60
    assert _upstream_expiry("https://cdn.test/a?X-Amz-Date=20261204T000000Z&X-Amz-Expires=90") == issued_at + 90
    assert _upstream_expiry("https://cdn.test/a?X-Tos-Date=bad&X-Tos-Expires=60") is None
    assert _upstream_expiry("https://cdn.test/a?Expires=bad&q_sign_time=invalid") is None
    assert allowed_output_hosts("unknown", "video") == frozenset()
    assert allowed_output_hosts("vega", "unknown") == frozenset()


def test_media_resource_rejects_invalid_kind_source_and_expired_vendor_url(tmp_path):
    with relay_client(tmp_path) as client:
        resources = client.app.state.provider_relay.media_resources
        common = dict(owner_id="owner", position=0, api_key_id="key", project_name="project",
                      model_alias="image-model", provider="vega", source_url="https://aigc-image.cos.myqcloud.com/image.png")
        with pytest.raises(ApiError, match="媒体资源无效"):
            resources.issue(**{**common, "media_kind": "unknown"})
        with pytest.raises(ApiError, match="媒体资源无效"):
            resources.issue(**{**common, "media_kind": "image", "position": -1})
        with pytest.raises(ApiError, match="生成媒体暂时不可用"):
            resources.issue(**{**common, "media_kind": "image", "source_url": "http://private.test/image"})
        with pytest.raises(ApiError, match="生成媒体暂时不可用"):
            resources.issue(**{**common, "media_kind": "image", "source_url": "https://aigc-image.cos.myqcloud.com/image.png?Expires=1"})
        with client.app.state.database.connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM platform_media_resources").fetchone()[0] == 0


def test_rotating_media_source_invalidates_old_token_and_resolve_fails_closed(tmp_path, monkeypatch):
    with relay_client(tmp_path) as client:
        relay = client.app.state.provider_relay
        resources = relay.media_resources
        first = _issue(relay)
        second = _issue(relay, source_url="https://aigc-image.cos.myqcloud.com/new.png?sign=second")
        old_token = first.rsplit("/", 1)[1]
        new_token = second.rsplit("/", 1)[1]
        assert first != second
        with pytest.raises(ApiError) as expired:
            resources.resolve(old_token)
        assert expired.value.status_code == 410
        assert resources.resolve(new_token)["url"].endswith("sign=second")

        with client.app.state.database.connect() as connection:
            connection.execute("UPDATE platform_media_resources SET provider='unknown' WHERE owner_id='img_media_test'")
        with pytest.raises(ApiError) as unsupported:
            resources.resolve(new_token)
        assert unsupported.value.status_code == 502


def test_media_resource_resolve_rejects_bad_tokens_and_decryption_errors(tmp_path, monkeypatch):
    with relay_client(tmp_path) as client:
        relay = client.app.state.provider_relay
        resources = relay.media_resources
        url = _issue(relay)
        token = url.rsplit("/", 1)[1]
        for invalid in (None, "bad", "x" * 42, "!" * 43):
            with pytest.raises(ApiError) as error:
                resources.resolve(invalid)
            assert error.value.status_code == 410
        original = resources.vault.decrypt_media_value

        def broken(ciphertext):
            raise ApiError("bad ciphertext", 500, "internal")

        monkeypatch.setattr(resources.vault, "decrypt_media_value", broken)
        with pytest.raises(ApiError) as error:
            resources.resolve(token)
        assert error.value.status_code == 502
        monkeypatch.setattr(resources.vault, "decrypt_media_value", original)
