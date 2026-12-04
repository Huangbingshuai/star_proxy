from __future__ import annotations

import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app.errors import ApiError
from app.provider_capacity import ChannelCapacityCoordinator


def channel(channel_id: str, *, qps: int | None = None, concurrency: int | None = None, model: str = "m"):
    return SimpleNamespace(
        channel_id=channel_id,
        max_qps=qps,
        max_concurrency=concurrency,
        model_alias=model,
        capacity_lease=None,
    )


def capacity_error(coordinator: ChannelCapacityCoordinator, route) -> ApiError:
    with pytest.raises(ApiError) as captured:
        coordinator.reserve_weighted([(1.0, route)], lambda: 0.0)
    return captured.value


def test_capacity_is_shared_by_channel_across_models_and_keys_under_thread_race() -> None:
    coordinator = ChannelCapacityCoordinator()
    start = threading.Barrier(3)
    release_winner = threading.Event()
    outcomes: queue.Queue[tuple[str, object]] = queue.Queue()

    def request(model: str, key_id: str) -> None:
        start.wait(timeout=2)
        route = channel("shared-channel", concurrency=1, model=model)
        route.key_id = key_id
        try:
            lease = coordinator.reserve_weighted([(1.0, route)], lambda: 0.0)
        except ApiError as error:
            outcomes.put(("rejected", error))
        else:
            outcomes.put(("reserved", lease.capacity_lease))
            release_winner.wait(timeout=2)
            lease.capacity_lease.release()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(request, "model-a", "key-a"), executor.submit(request, "model-b", "key-b")]
        start.wait(timeout=2)
        results = [outcomes.get(timeout=2), outcomes.get(timeout=2)]
        reserved = [value for kind, value in results if kind == "reserved"]
        rejected = [value for kind, value in results if kind == "rejected"]
        assert len(reserved) == 1
        assert len(rejected) == 1
        assert isinstance(rejected[0], ApiError)
        assert rejected[0].code == "provider_channel_capacity_limited"
        assert rejected[0].headers["Retry-After"] == "1"
        release_winner.set()
        for future in futures:
            future.result(timeout=2)


def test_weighted_selection_uses_only_available_channels_and_releases_others() -> None:
    coordinator = ChannelCapacityCoordinator()
    occupied = channel("busy", concurrency=1)
    held = coordinator.reserve_weighted([(1.0, occupied)], lambda: 0.0)

    selected = coordinator.reserve_weighted(
        [(100.0, channel("busy", concurrency=1)), (1.0, channel("free", concurrency=1))],
        lambda: 0.0,
    )
    assert selected.channel_id == "free"

    # A non-selected temporary reservation must not consume the free channel's slot.
    with pytest.raises(ApiError):
        coordinator.reserve_weighted([(1.0, channel("free", concurrency=1))], lambda: 0.0)
    selected.capacity_lease.release()
    retry = coordinator.reserve_weighted([(1.0, channel("free", concurrency=1))], lambda: 0.0)
    retry.capacity_lease.release()
    held.capacity_lease.release()


def test_weighted_selection_preserves_weights_among_available_candidates() -> None:
    coordinator = ChannelCapacityCoordinator()
    selected = coordinator.reserve_weighted(
        [(9.0, channel("a", concurrency=1)), (1.0, channel("b", concurrency=1))],
        lambda: 0.95,
    )
    assert selected.channel_id == "b"
    available_after_rollback = coordinator.reserve_weighted(
        [(1.0, channel("a", concurrency=1))], lambda: 0.0
    )
    available_after_rollback.capacity_lease.release()
    selected.capacity_lease.release()


def test_qps_reservation_rolls_back_before_dispatch_and_stays_after_started_failure() -> None:
    now = [10.0]
    coordinator = ChannelCapacityCoordinator(clock=lambda: now[0])
    unstarted = coordinator.reserve_weighted([(1.0, channel("qps", qps=1))], lambda: 0.0)
    unstarted.capacity_lease.release()

    started = coordinator.reserve_weighted([(1.0, channel("qps", qps=1))], lambda: 0.0)
    started.capacity_lease.mark_started()
    started.capacity_lease.release()  # An upstream connection failure still consumes this QPS slot.
    rejected = capacity_error(coordinator, channel("qps", qps=1))
    assert rejected.headers["Retry-After"] == "1"

    now[0] += 1.0
    resumed = coordinator.reserve_weighted([(1.0, channel("qps", qps=1))], lambda: 0.0)
    resumed.capacity_lease.release()


def test_concurrency_limit_changes_apply_immediately_without_revoking_leases() -> None:
    coordinator = ChannelCapacityCoordinator()
    first = coordinator.reserve_weighted([(1.0, channel("adjustable", concurrency=2))], lambda: 0.0)
    second = coordinator.reserve_weighted([(1.0, channel("adjustable", concurrency=2))], lambda: 0.0)
    first.capacity_lease.mark_started()
    second.capacity_lease.mark_started()

    rejected = capacity_error(coordinator, channel("adjustable", concurrency=1))
    assert rejected.headers["Retry-After"] == "1"
    first.capacity_lease.release()
    rejected = capacity_error(coordinator, channel("adjustable", concurrency=1))
    assert rejected.code == "provider_channel_capacity_limited"
    second.capacity_lease.release()

    allowed = coordinator.reserve_weighted([(1.0, channel("adjustable", concurrency=1))], lambda: 0.0)
    allowed.capacity_lease.release()


def test_increasing_or_clearing_limits_applies_to_the_next_reservation() -> None:
    now = [20.0]
    coordinator = ChannelCapacityCoordinator(clock=lambda: now[0])
    first = coordinator.reserve_weighted(
        [(1.0, channel("live-update", qps=1, concurrency=3))], lambda: 0.0
    )
    first.capacity_lease.mark_started()
    assert capacity_error(coordinator, channel("live-update", qps=1, concurrency=3)).code == "provider_channel_capacity_limited"

    increased = coordinator.reserve_weighted(
        [(1.0, channel("live-update", qps=2, concurrency=3))], lambda: 0.0
    )
    increased.capacity_lease.mark_started()
    assert capacity_error(coordinator, channel("live-update", qps=2, concurrency=3)).code == "provider_channel_capacity_limited"

    cleared = coordinator.reserve_weighted(
        [(1.0, channel("live-update", qps=None, concurrency=None))], lambda: 0.0
    )
    cleared.capacity_lease.release()
    first.capacity_lease.release()
    increased.capacity_lease.release()


def test_capacity_states_are_isolated_by_channel_id_and_releases_are_idempotent() -> None:
    coordinator = ChannelCapacityCoordinator()
    first = coordinator.reserve_weighted([(1.0, channel("one", concurrency=1))], lambda: 0.0)
    second = coordinator.reserve_weighted([(1.0, channel("two", concurrency=1))], lambda: 0.0)
    first.capacity_lease.release()
    first.capacity_lease.release()
    second.capacity_lease.release()

    for channel_id in ("one", "two"):
        route = coordinator.reserve_weighted([(1.0, channel(channel_id, concurrency=1))], lambda: 0.0)
        route.capacity_lease.release()


def test_expired_provisional_reservation_is_reclaimed_without_charging_qps() -> None:
    now = [100.0]
    coordinator = ChannelCapacityCoordinator(clock=lambda: now[0])
    first = coordinator.reserve_weighted([(1.0, channel("expiring", qps=1, concurrency=1))], lambda: 0.0)
    first_lease = first.capacity_lease
    now[0] += 31.0

    replacement = coordinator.reserve_weighted(
        [(1.0, channel("expiring", qps=1, concurrency=1))], lambda: 0.0
    )
    assert first_lease.released
    assert replacement.capacity_lease is not first_lease
    replacement.capacity_lease.mark_started()
    replacement.capacity_lease.release()
    assert capacity_error(coordinator, channel("expiring", qps=1, concurrency=1)).headers["Retry-After"] == "1"


def test_invalid_random_source_rolls_back_all_provisional_capacity() -> None:
    coordinator = ChannelCapacityCoordinator()
    with pytest.raises(ApiError) as captured:
        coordinator.reserve_weighted(
            [(1.0, channel("a", concurrency=1)), (1.0, channel("b", concurrency=1))],
            lambda: float("nan"),
        )
    assert captured.value.code == "routing_random_invalid"
    for channel_id in ("a", "b"):
        route = coordinator.reserve_weighted([(1.0, channel(channel_id, concurrency=1))], lambda: 0.0)
        route.capacity_lease.release()
