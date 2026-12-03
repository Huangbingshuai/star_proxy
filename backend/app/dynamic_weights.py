"""Per-request-profile dynamic weight snapshots for one server process."""
from __future__ import annotations

import logging
import statistics
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .database import Database

logger = logging.getLogger(__name__)


class DynamicWeights:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.clock = time.monotonic
        self.wall_clock = time.time
        self._registry_lock = threading.Lock()
        self._entries: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    @contextmanager
    def _entry(self, key: tuple[str, str, str, str]) -> Iterator[dict[str, Any]]:
        now = self.clock()
        with self._registry_lock:
            for old_key, old in list(self._entries.items()):
                if old["users"] == 0 and now - old["used"] > 3600:
                    del self._entries[old_key]
            entry = self._entries.setdefault(key, {"lock": threading.Lock(), "users": 0, "used": now, "state": None})
            entry["users"] += 1
        try:
            with entry["lock"]:
                yield entry
        finally:
            with self._registry_lock:
                entry["used"] = self.clock()
                entry["users"] -= 1

    def clear_group(self, project: str, alias: str) -> None:
        # Entries in use must retain their lock; clear under each per-profile lock.
        with self._registry_lock:
            keys = [key for key in self._entries if key[:2] == (project, alias)]
        for key in keys:
            with self._entry(key) as entry:
                entry["state"] = None

    def snapshot(self, project: str, alias: str, operation: str, mode: str) -> dict[str, Any]:
        key = (project, alias, operation, mode)
        with self._entry(key) as entry:
            try:
                return self._snapshot_locked(entry, key)
            except Exception:
                entry["state"] = None
                logger.warning("Could not calculate dynamic channel weights", exc_info=True)
                return {"channels": {}, "updatedAt": None, "error": True}

    def _snapshot_locked(self, entry: dict[str, Any], key: tuple[str, str, str, str]) -> dict[str, Any]:
        now, wall = self.clock(), self.wall_clock()
        with self.database.connect() as connection:
            ids = tuple(row[0] for row in connection.execute(
                "SELECT channel_id FROM project_model_channels WHERE project_name=? AND model_alias=? ORDER BY channel_id", key[:2]
            ))
            state = entry["state"]
            if state is not None and state["ids"] != ids:
                state = entry["state"] = None
            if state is not None and now < state["refresh"] and wall < state["deadline"]:
                return state["snapshot"]

            data = {cid: {"sampleCount": 0, "durationCount": 0, "successRate": None,
                          "averageResponseMs": None, "factor": 1.0, "targetFactor": 1.0,
                          "status": "insufficient"} for cid in ids}
            samples: dict[str, dict[str, Any]] = {cid: {"successes": 0, "sum": 0, "known20": None, "duration20": None} for cid in ids}
            cutoff = datetime.fromtimestamp(wall - 3600, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            until = datetime.fromtimestamp(wall, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            rows = connection.execute(
                "SELECT channel_id,COALESCE(score_status,status) AS score_result,score_duration_ms,CAST(strftime('%s',created_at) AS INTEGER) AS created "
                "FROM provider_request_metrics WHERE project_name=? AND model_alias=? AND COALESCE(score_operation,operation)=? AND response_mode=? "
                "AND created_at>? AND created_at<=? AND COALESCE(score_status,status) IN ('succeeded','failed') ORDER BY created_at DESC, rowid DESC",
                (*key, cutoff, until),
            )
            for row in rows:
                cid = row["channel_id"]
                if cid not in data:
                    continue
                item, sample = data[cid], samples[cid]
                item["sampleCount"] += 1
                sample["successes"] += row["score_result"] == "succeeded"
                if item["sampleCount"] == 20:
                    sample["known20"] = row["created"] + 3600
                duration = row["score_duration_ms"]
                if duration is not None:
                    item["durationCount"] += 1
                    sample["sum"] += duration
                    if item["durationCount"] == 20:
                        sample["duration20"] = row["created"] + 3600

        eligible: list[dict[str, Any]] = []
        deadlines = []
        for cid, item in data.items():
            sample = samples[cid]
            if item["sampleCount"]:
                item["successRate"] = sample["successes"] / item["sampleCount"]
            if item["durationCount"]:
                item["averageResponseMs"] = sample["sum"] / item["durationCount"]
            if item["sampleCount"] >= 20 and item["durationCount"] >= 20:
                item["status"] = "ready"
                eligible.append(item)
                deadlines.extend((sample["known20"], sample["duration20"]))
        if len(eligible) >= 2:
            reference = statistics.median(item["averageResponseMs"] for item in eligible)
            scores = [((item["successRate"] * item["sampleCount"] + 1) / (item["sampleCount"] + 2)) * max(reference, 1) / max(item["averageResponseMs"], 1) for item in eligible]
            middle = statistics.median(scores)
            for item, score in zip(eligible, scores):
                item["targetFactor"] = max(0.5, min(2.0, score / middle))
        else:
            for item in eligible:
                item["status"] = "comparison_insufficient"

        normal_refresh = state is not None and now >= state["refresh"]
        if state is not None:
            previous = state["snapshot"]["channels"]
            for cid, item in data.items():
                if item["status"] != "ready":
                    continue
                old = previous.get(cid, {})
                old_factor = old.get("factor", 1.0) if old.get("status") == "ready" else 1.0
                if normal_refresh:
                    item["factor"] = max(0.5, min(2.0, max(old_factor * 0.8, min(old_factor * 1.2, item["targetFactor"]))))
                else:
                    item["factor"] = old_factor
        snapshot = {"channels": data, "updatedAt": datetime.fromtimestamp(wall, timezone.utc).isoformat()}
        entry["state"] = {"ids": ids, "snapshot": snapshot,
                          "refresh": now + 60 if state is None or normal_refresh else state["refresh"],
                          "deadline": min(deadlines, default=float("inf"))}
        return snapshot
