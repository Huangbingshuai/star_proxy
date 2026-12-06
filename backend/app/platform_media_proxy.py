"""Short-lived platform links for successful model media results."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .errors import ApiError
from .platform_media_fetch import MediaFetchError, _host_allowed, _target


# Only result domains verified from provider documentation are eligible for
# outbound reads. Other providers fail closed before a public URL is issued.
OUTPUT_HOSTS: dict[str, dict[str, frozenset[str]]] = {
    "vega": {
        "image": frozenset({"aigc-image.cos.myqcloud.com", "*.cos.ap-guangzhou.myqcloud.com"}),
        "video": frozenset({"*.cos.ap-guangzhou.myqcloud.com"}),
        "audio": frozenset({"*.cos.ap-guangzhou.myqcloud.com"}),
    },
    "volcengine_ark": {
        "image": frozenset({"*.volces.com"}),
        "video": frozenset({"*.volces.com"}),
        "audio": frozenset({"*.volces.com"}),
    },
    "byteplus_modelark": {
        "image": frozenset({"*.volces.com"}),
        "video": frozenset({"*.volces.com"}),
        "audio": frozenset({"*.volces.com"}),
    },
    "aliyun_bailian": {
        "image": frozenset({"*.aliyuncs.com"}),
        "video": frozenset({"*.aliyuncs.com"}),
        "audio": frozenset({"*.aliyuncs.com"}),
    },
}

_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
_DEFAULT_TTL_SECONDS = 600


def allowed_output_hosts(provider: str, media_kind: str) -> frozenset[str]:
    return OUTPUT_HOSTS.get(provider, {}).get(media_kind, frozenset())


def _upstream_expiry(url: str) -> int | None:
    query = parse_qs(urlsplit(url).query, keep_blank_values=False)
    for key in ("Expires", "expires", "e"):
        values = query.get(key)
        if values and values[0].isdecimal():
            return int(values[0])
    for key in ("q-sign-time", "q_sign_time", "X-Tos-Date", "X-Amz-Date"):
        values = query.get(key)
        if not values:
            continue
        value = values[0]
        if ";" in value and value.rsplit(";", 1)[1].isdecimal():
            return int(value.rsplit(";", 1)[1])
        duration_key = "X-Tos-Expires" if key == "X-Tos-Date" else "X-Amz-Expires"
        durations = query.get(duration_key)
        if durations and durations[0].isdecimal():
            try:
                issued_at = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                return int(issued_at.timestamp()) + int(durations[0])
            except ValueError:
                continue
    return None


class PlatformMediaResources:
    def __init__(self, database: Any, vault: Any) -> None:
        self.database = database
        self.vault = vault

    def issue(
        self,
        *,
        owner_id: str,
        media_kind: str,
        position: int,
        api_key_id: str,
        project_name: str,
        model_alias: str,
        provider: str,
        source_url: str,
    ) -> str:
        if media_kind not in {"image", "video", "audio"} or position < 0:
            raise ApiError("媒体资源无效", 502, "platform_media_invalid")
        try:
            host, _ = _target(source_url)
        except MediaFetchError as error:
            raise ApiError("生成媒体暂时不可用", 502, "platform_media_unavailable") from error
        allowed_hosts = allowed_output_hosts(provider, media_kind)
        if not allowed_hosts or not _host_allowed(host, allowed_hosts):
            raise ApiError("生成媒体暂时不可用", 502, "platform_media_unavailable")

        now = int(time.time())
        expires_at = now + _DEFAULT_TTL_SECONDS
        source_expiry = _upstream_expiry(source_url)
        if source_expiry is not None:
            expires_at = min(expires_at, source_expiry)
        if expires_at <= now:
            raise ApiError("生成媒体暂时不可用", 502, "platform_media_unavailable")
        source_hash = hashlib.sha256(source_url.encode("utf-8")).hexdigest()
        with self.database.connect() as connection:
            connection.execute("DELETE FROM platform_media_resources WHERE expires_at < ?", (now - 86400,))
            current = connection.execute(
                "SELECT source_hash,public_token_ciphertext,expires_at FROM platform_media_resources "
                "WHERE owner_id=? AND media_kind=? AND position=?",
                (owner_id, media_kind, position),
            ).fetchone()
            if current and current["source_hash"] == source_hash and current["expires_at"] > now + 5:
                token = self.vault.decrypt_media_value(current["public_token_ciphertext"])
                return f"/v1/media/{token}"

            token = secrets.token_urlsafe(32)
            connection.execute(
                "INSERT INTO platform_media_resources(owner_id,media_kind,position,api_key_id,project_name,"
                "model_alias,provider,source_hash,source_url_ciphertext,public_token_hash,public_token_ciphertext,expires_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(owner_id,media_kind,position) DO UPDATE SET "
                "api_key_id=excluded.api_key_id,project_name=excluded.project_name,model_alias=excluded.model_alias,"
                "provider=excluded.provider,source_hash=excluded.source_hash,source_url_ciphertext=excluded.source_url_ciphertext,"
                "public_token_hash=excluded.public_token_hash,public_token_ciphertext=excluded.public_token_ciphertext,"
                "expires_at=excluded.expires_at,created_at=CURRENT_TIMESTAMP",
                (
                    owner_id, media_kind, position, api_key_id, project_name, model_alias, provider, source_hash,
                    self.vault.encrypt_media_value(source_url), hashlib.sha256(token.encode("ascii")).hexdigest(),
                    self.vault.encrypt_media_value(token), expires_at,
                ),
            )
        return f"/v1/media/{token}"

    def resolve(self, token: str) -> dict[str, Any]:
        if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token):
            raise ApiError("媒体链接无效或已过期", 410, "platform_media_expired")
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT provider,media_kind,source_url_ciphertext,expires_at FROM platform_media_resources "
                "WHERE public_token_hash=? AND expires_at>?",
                (token_hash, int(time.time())),
            ).fetchone()
        if row is None:
            raise ApiError("媒体链接无效或已过期", 410, "platform_media_expired")
        allowed_hosts = allowed_output_hosts(row["provider"], row["media_kind"])
        if not allowed_hosts:
            raise ApiError("生成媒体暂时不可用", 502, "platform_media_unavailable")
        try:
            source_url = self.vault.decrypt_media_value(row["source_url_ciphertext"])
            host, _ = _target(source_url)
        except (ApiError, MediaFetchError) as error:
            raise ApiError("生成媒体暂时不可用", 502, "platform_media_unavailable") from error
        if not _host_allowed(host, allowed_hosts):
            raise ApiError("生成媒体暂时不可用", 502, "platform_media_unavailable")
        return {"url": source_url, "allowed_hosts": allowed_hosts, "expires_at": row["expires_at"]}
