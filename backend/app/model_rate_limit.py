"""Policies for per-key model request rate limits."""

import re
import threading
from collections import OrderedDict

from .database import BUILTIN_MODEL_ALIAS_MIGRATIONS
from .errors import ApiError

_ALIASES = dict(BUILTIN_MODEL_ALIAS_MIGRATIONS)
_FAST_VARIANT = re.compile(r"(?:^|[-_.])(lite|mini|flash|fast)(?:$|[-_.0-9])", re.IGNORECASE)


def canonical_model(alias: str) -> str:
    """Return the current public identity of a model alias."""
    current = alias.strip()
    seen = set()
    while current in _ALIASES and current not in seen:
        seen.add(current)
        current = _ALIASES[current]
    return current


def rate_policy(alias: str, modality: str, operation: str) -> tuple[int, int]:
    """Return the default and maximum QPS for a public model operation."""
    if operation == "query":
        return 5, 20
    if operation == "cancel":
        return 2, 20
    if operation != "inference":
        raise ValueError("unknown model operation")
    if modality in {"text", "embedding"}:
        return (10 if _FAST_VARIANT.search(canonical_model(alias)) else 5), 50
    if modality == "video":
        return 1, 10
    return 2, 20


def effective_rate(alias: str, modality: str, operation: str, override: int | None) -> int:
    default, maximum = rate_policy(alias, modality, operation)
    if override is None:
        return default
    if type(override) is not int or not 1 <= override <= maximum:
        raise ValueError("rate outside permitted range")
    return override


class RateSettings:
    """Persist administrative settings and audit changes atomically."""

    def __init__(self, database):
        self.database = database

    def enabled(self) -> bool:
        with self.database.connect() as connection:
            return bool(connection.execute('SELECT enabled FROM model_rate_settings WHERE id=1').fetchone()[0])

    def override(self, key_id: str, alias: str, operation: str) -> int | None:
        with self.database.connect() as connection:
            row = connection.execute(
                'SELECT qps FROM model_rate_overrides WHERE api_key_id=? AND model_alias=? AND operation=?',
                (key_id, canonical_model(alias), operation),
            ).fetchone()
            return row['qps'] if row else None

    def _audit(self, connection, actor, action, target, before, after):
        self.database.write_admin_audit(
            actor=actor, actor_id=None, source_ip=None, user_agent=None,
            action=action, target_type='model_rate', target_id=target,
            before=before, after=after, connection=connection,
        )

    def set_enabled(self, enabled: bool, *, actor: str) -> None:
        if type(enabled) is not bool:
            raise ValueError('enabled must be boolean')
        with self.database.connect() as connection:
            before = bool(connection.execute('SELECT enabled FROM model_rate_settings WHERE id=1').fetchone()[0])
            connection.execute('UPDATE model_rate_settings SET enabled=? WHERE id=1', (enabled,))
            self._audit(connection, actor, 'model_rate.enabled', 'global', {'enabled': before}, {'enabled': enabled})

    def set_override(self, key_id: str, alias: str, modality: str, operation: str,
                     qps: int | None, *, actor: str) -> None:
        alias = canonical_model(alias)
        with self.database.connect() as connection:
            model = connection.execute('SELECT modality FROM model_catalog WHERE alias=?', (alias,)).fetchone()
            if model is None or model['modality'] != modality:
                raise ValueError('unknown model or mismatched modality')
            if qps is not None:
                effective_rate(alias, model['modality'], operation, qps)
            else:
                rate_policy(alias, model['modality'], operation)
            old = connection.execute(
                'SELECT qps FROM model_rate_overrides WHERE api_key_id=? AND model_alias=? AND operation=?',
                (key_id, alias, operation),
            ).fetchone()
            if qps is None:
                connection.execute('DELETE FROM model_rate_overrides WHERE api_key_id=? AND model_alias=? AND operation=?',
                                   (key_id, alias, operation))
            else:
                connection.execute(
                    'INSERT INTO model_rate_overrides(api_key_id,model_alias,operation,qps) VALUES (?,?,?,?) '
                    'ON CONFLICT(api_key_id,model_alias,operation) DO UPDATE SET qps=excluded.qps',
                    (key_id, alias, operation, qps),
                )
            self._audit(connection, actor, 'model_rate.override', key_id,
                        {'model': alias, 'operation': operation, 'qps': old['qps'] if old else None},
                        {'model': alias, 'operation': operation, 'qps': qps})


class RateLimiter:
    """In-process, thread-safe token buckets using a monotonic clock."""

    def __init__(self, *, clock=None, idle_seconds=60, prune_batch_size=256):
        import time
        self._clock = clock or time.monotonic
        self._idle_seconds = idle_seconds
        self._lock = threading.Lock()
        if prune_batch_size < 1:
            raise ValueError('prune_batch_size must be positive')
        self._prune_batch_size = prune_batch_size
        self._buckets = OrderedDict()
        self._last_prune = self._clock()

    def _prune_at(self, now):
        for _ in range(min(self._prune_batch_size, len(self._buckets))):
            key, bucket = self._buckets.popitem(last=False)
            if (now - bucket[3] < self._idle_seconds
                    or bucket[0] + max(0.0, now - bucket[1]) * bucket[2] < bucket[2]):
                self._buckets[key] = bucket
        self._last_prune = now

    def consume(self, key: tuple[str, ...], rate: int) -> tuple[bool, int]:
        import math
        if type(rate) is not int or rate <= 0:
            raise ValueError('rate must be a positive integer')
        with self._lock:
            now = self._clock()
            if now - self._last_prune >= 60:
                self._prune_at(now)
            bucket = self._buckets.get(key)
            if bucket is None:
                tokens = float(rate)
            else:
                previous, updated, previous_rate, _ = bucket
                tokens = min(float(previous_rate), previous + max(0.0, now - updated) * previous_rate)
                tokens = min(float(rate), tokens)
            allowed = tokens >= 1.0
            if allowed:
                tokens -= 1.0
            self._buckets[key] = (tokens, now, rate, now)
            self._buckets.move_to_end(key)
            return allowed, 0 if allowed else max(1, math.ceil((1.0 - tokens) / rate))

    def prune(self) -> None:
        with self._lock:
            self._prune_at(self._clock())

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class ModelRateService:
    def __init__(self, database):
        self.database = database
        self.settings = RateSettings(database)
        self.limiter = RateLimiter()
        self._lock = threading.RLock()

    def set_enabled(self, enabled: bool, *, actor: str) -> None:
        with self._lock:
            was_enabled = self.settings.enabled()
            self.settings.set_enabled(enabled, actor=actor)
            if enabled and not was_enabled:
                self.limiter.reset()

    def set_override(self, key_id: str, alias: str, modality: str, operation: str,
                     qps: int | None, *, actor: str) -> None:
        with self._lock:
            self.settings.set_override(key_id, alias, modality, operation, qps, actor=actor)

    def check(self, principal, alias: str, operation: str, *, existing_task=False) -> str:
        with self._lock:
            return self._check_locked(principal, alias, operation, existing_task=existing_task)

    def _check_locked(self, principal, alias: str, operation: str, *, existing_task=False) -> str:
        alias = canonical_model(alias)
        with self.database.connect() as connection:
            if existing_task:
                model = connection.execute('SELECT modality FROM model_catalog WHERE alias=?', (alias,)).fetchone()
            else:
                model = connection.execute(
                    'SELECT m.modality FROM model_catalog m JOIN project_model_bindings b '
                    'ON b.model_alias=m.alias WHERE m.alias=? AND m.enabled=1 '
                    'AND b.project_name=? AND b.enabled=1', (alias, principal.project_name),
                ).fetchone()
            if model is None:
                raise ApiError('当前项目未启用该模型或没有可用渠道', 403, 'model_not_allowed')
            enabled = connection.execute('SELECT enabled FROM model_rate_settings WHERE id=1').fetchone()[0]
            override = connection.execute(
                'SELECT qps FROM model_rate_overrides WHERE api_key_id=? AND model_alias=? AND operation=?',
                (principal.id, alias, operation),
            ).fetchone()
        if enabled:
            rate = effective_rate(alias, model['modality'], operation, override['qps'] if override else None)
            allowed, retry = self.limiter.consume((principal.project_name, principal.id, alias, operation), rate)
            if not allowed:
                raise ApiError('模型请求过于频繁，请稍后重试', 429, 'model_rate_limited',
                               headers={'Retry-After': str(retry)})
        return alias
