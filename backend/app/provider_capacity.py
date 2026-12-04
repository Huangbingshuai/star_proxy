from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from .errors import ApiError


# JSON numbers are exact up to this value; keeping the admin range inside it
# also keeps values representable in SQLite's signed INTEGER column.
MAX_CHANNEL_CAPACITY = (1 << 53) - 1
CHANNEL_QPS_WINDOW_SECONDS = 1.0
CHANNEL_RESERVATION_TTL_SECONDS = 30.0


def validate_capacity_limit(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 1 <= value <= MAX_CHANNEL_CAPACITY:
        raise ApiError(
            f"{field_name} 必须是 1 到 {MAX_CHANNEL_CAPACITY} 之间的整数",
            422,
            "provider_channel_capacity_invalid",
        )
    return value


@dataclass
class _ChannelState:
    starts: deque[float] = field(default_factory=deque)
    pending_leases: set[ChannelCapacityLease] = field(default_factory=set)
    pending: int = 0
    inflight: int = 0


class ChannelCapacityLease:
    """One reserved provider request slot, committed at transport dispatch."""

    def __init__(
        self,
        owner: ChannelCapacityCoordinator,
        channel_id: str,
        state: _ChannelState,
        created_at: float,
    ) -> None:
        self._owner = owner
        self.channel_id = channel_id
        self._state = state
        self.created_at = created_at
        self._started = False
        self._released = False

    @property
    def started(self) -> bool:
        return self._started

    @property
    def released(self) -> bool:
        return self._released

    @property
    def expired(self) -> bool:
        return not self._started and not self._released and (
            self._owner._clock() - self.created_at >= CHANNEL_RESERVATION_TTL_SECONDS
        )

    def mark_started(self) -> None:
        """Commit the provisional QPS slot immediately before upstream I/O."""
        with self._owner._lock:
            if self._released:
                raise RuntimeError("渠道容量租约已释放")
            if self._started:
                return
            now = self._owner._clock()
            if now - self.created_at >= CHANNEL_RESERVATION_TTL_SECONDS:
                self._owner._release_locked(self)
                raise RuntimeError("渠道容量租约已过期")
            self._state.pending -= 1
            self._state.pending_leases.discard(self)
            self._state.inflight += 1
            self._state.starts.append(now)
            self._started = True

    def release(self) -> None:
        """Release concurrency exactly once; unstarted QPS reservations roll back."""
        with self._owner._lock:
            self._owner._release_locked(self)


class ChannelCapacityCoordinator:
    """Single-process channel-wide rolling-QPS and concurrency coordinator.

    All state is guarded by a short threading lock because ProviderRelay's
    resolver is synchronous and is called from both sync and async entrypoints.
    The critical section performs in-memory checks and weighted selection only.
    """

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._channels: dict[str, _ChannelState] = {}

    def reserve_weighted(
        self,
        candidates: list[tuple[float, Any]],
        random_value: Callable[[], float],
    ) -> Any:
        """Atomically reserve capacity, then choose by weight among reservations."""
        if not candidates:
            raise ValueError("容量选路需要至少一个候选渠道")
        validated: list[tuple[float, Any, str, int | None, int | None]] = []
        for weight, candidate in candidates:
            normalized_weight = float(weight)
            if not math.isfinite(normalized_weight) or normalized_weight <= 0:
                raise ApiError("渠道权重无效", 500, "routing_weight_invalid")
            channel_id = str(candidate.channel_id)
            max_qps = validate_capacity_limit(getattr(candidate, "max_qps", None), "最大 QPS")
            max_concurrency = validate_capacity_limit(
                getattr(candidate, "max_concurrency", None), "最大并发数"
            )
            validated.append((normalized_weight, candidate, channel_id, max_qps, max_concurrency))
        with self._lock:
            now = self._clock()
            reserved: list[tuple[float, Any, ChannelCapacityLease]] = []
            retry_after_values: list[float] = []
            seen_channels: set[str] = set()

            for weight, candidate, channel_id, max_qps, max_concurrency in validated:
                if channel_id in seen_channels:
                    continue
                seen_channels.add(channel_id)
                state = self._channels.setdefault(channel_id, _ChannelState())
                self._prune_locked(state, now)
                qps_full = max_qps is not None and len(state.starts) + state.pending >= max_qps
                concurrency_full = (
                    max_concurrency is not None and state.inflight + state.pending >= max_concurrency
                )
                if qps_full or concurrency_full:
                    qps_wait = 0.0
                    if qps_full:
                        qps_wait = max(
                            0.0,
                            (state.starts[0] + CHANNEL_QPS_WINDOW_SECONDS - now)
                            if state.starts
                            else CHANNEL_QPS_WINDOW_SECONDS,
                        )
                    concurrency_wait = 1.0 if concurrency_full else 0.0
                    retry_after_values.append(max(qps_wait, concurrency_wait))
                    continue

                state.pending += 1
                lease = ChannelCapacityLease(self, channel_id, state, now)
                state.pending_leases.add(lease)
                reserved.append((weight, candidate, lease))

            if not reserved:
                wait = min(retry_after_values, default=CHANNEL_QPS_WINDOW_SECONDS)
                raise ApiError(
                    "所有兼容且健康的供应商渠道当前均达到容量上限，请稍后重试",
                    429,
                    "provider_channel_capacity_limited",
                    headers={"Retry-After": str(max(1, math.ceil(wait)))},
                )

            total_weight = sum(weight for weight, _, _ in reserved)
            try:
                target = random_value() * total_weight
            except BaseException:
                for _, _, lease in reserved:
                    self._release_locked(lease)
                raise
            if not math.isfinite(target) or not 0 <= target < total_weight:
                for _, _, lease in reserved:
                    self._release_locked(lease)
                raise ApiError("渠道选路随机源返回了无效值", 500, "routing_random_invalid")

            chosen_index = len(reserved) - 1
            for index, (weight, _, _) in enumerate(reserved):
                if target < weight:
                    chosen_index = index
                    break
                target -= weight

            chosen = reserved[chosen_index]
            for index, (_, _, lease) in enumerate(reserved):
                if index != chosen_index:
                    self._release_locked(lease)
            object.__setattr__(chosen[1], "capacity_lease", chosen[2])
            return chosen[1]

    def reserve_specific(self, channel_id: str, *, max_qps: int | None, max_concurrency: int | None) -> ChannelCapacityLease:
        """Reserve a pinned task's channel without rerouting its historical task."""
        candidate = type("PinnedChannel", (), {})()
        candidate.channel_id = channel_id
        candidate.max_qps = max_qps
        candidate.max_concurrency = max_concurrency
        candidate.capacity_lease = None
        self.reserve_weighted([(1.0, candidate)], lambda: 0.0)
        return candidate.capacity_lease

    def _prune_locked(self, state: _ChannelState, now: float) -> None:
        cutoff = now - CHANNEL_QPS_WINDOW_SECONDS
        while state.starts and state.starts[0] <= cutoff:
            state.starts.popleft()
        expired = [
            lease for lease in state.pending_leases
            if now - lease.created_at >= CHANNEL_RESERVATION_TTL_SECONDS
        ]
        for lease in expired:
            if not lease._released and not lease._started:
                state.pending -= 1
                lease._released = True
            state.pending_leases.discard(lease)

    def _release_locked(self, lease: ChannelCapacityLease) -> None:
        if lease._released:
            return
        now = self._clock()
        if lease._started:
            lease._state.inflight -= 1
        else:
            lease._state.pending -= 1
            lease._state.pending_leases.discard(lease)
        lease._released = True
        self._prune_locked(lease._state, now)
        if not lease._state.pending and not lease._state.inflight and not lease._state.starts:
            self._channels.pop(lease.channel_id, None)
