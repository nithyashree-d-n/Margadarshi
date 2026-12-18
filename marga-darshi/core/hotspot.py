"""Hotspot demand scoring engine and thread-safe demand log manager."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import config
from core.navigator import CampusNavigator


class HotspotEngine:
    """Computes explainable repositioning scores and persists demand counts."""

    def __init__(
        self,
        navigator: CampusNavigator | None = None,
        demand_log_path: Path | str | None = None,
    ) -> None:
        self.navigator = navigator or CampusNavigator()
        self.demand_log_path = (
            Path(demand_log_path) if demand_log_path else config.DEMAND_LOG_PATH
        )
        self._lock = threading.Lock()
        self._ensure_demand_log()

    def _default_counts(self) -> dict[str, int]:
        return {node_id: 0 for node_id in self.navigator.nodes}

    def _ensure_demand_log(self) -> None:
        with self._lock:
            if not self.demand_log_path.exists():
                self._write_counts_locked(self._default_counts())

    def _read_counts_locked(self) -> dict[str, int]:
        if not self.demand_log_path.exists():
            return self._default_counts()
        with self.demand_log_path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        counts = self._default_counts()
        for node_id in counts:
            counts[node_id] = int(raw.get(node_id, 0))
        return counts

    def _write_counts_locked(self, counts: dict[str, int]) -> None:
        self.demand_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.demand_log_path.open("w", encoding="utf-8") as fh:
            json.dump(counts, fh, indent=2)
            fh.write("\n")

    def get_demand_counts(self) -> dict[str, int]:
        """Return a snapshot of recent request counts per node."""
        with self._lock:
            return dict(self._read_counts_locked())

    def record_request(self, node_id: str) -> dict[str, int]:
        """Increment request count for a valid campus node and persist."""
        if node_id not in self.navigator.nodes:
            raise ValueError(f"Unknown campus node: '{node_id}'")
        with self._lock:
            counts = self._read_counts_locked()
            counts[node_id] = counts.get(node_id, 0) + 1
            self._write_counts_locked(counts)
            return dict(counts)

    def reset_demand(self) -> dict[str, int]:
        """Reset all node demand counters to zero and persist."""
        with self._lock:
            counts = self._default_counts()
            self._write_counts_locked(counts)
            return dict(counts)

    def score_all(
        self,
        current_node: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Evaluate every node and return explainable hotspot scores + winner.

        Score(n) = BasePriority(n) + TimeBoost(n)
                   + (2 * RecentRequests(n)) - (0.5 * DistanceMeters(n))
        """
        if current_node not in self.navigator.nodes:
            raise ValueError(f"Unknown current node: '{current_node}'")

        eval_time = now or datetime.now()
        current_hour = eval_time.hour
        counts = self.get_demand_counts()

        breakdowns: dict[str, dict[str, Any]] = {}
        for node_id, node_info in self.navigator.nodes.items():
            base_priority = float(node_info.get("base_priority", 0.0))
            peak_hours = node_info.get("peak_hours", [])
            time_boost = config.HOTSPOT_TIME_BOOST if current_hour in peak_hours else 0.0
            recent_requests = counts.get(node_id, 0)
            request_bonus = config.HOTSPOT_REQUEST_WEIGHT * recent_requests
            distance_m = self.navigator.shortest_distance(current_node, node_id)
            distance_penalty = config.HOTSPOT_DISTANCE_PENALTY * distance_m

            total_score = round(
                base_priority + time_boost + request_bonus - distance_penalty,
                2,
            )

            breakdowns[node_id] = {
                "node_id": node_id,
                "label": node_info.get("label", node_id),
                "base_priority": base_priority,
                "time_boost": time_boost,
                "recent_requests": recent_requests,
                "request_bonus": round(request_bonus, 2),
                "distance_m": round(distance_m, 2),
                "distance_penalty": round(distance_penalty, 2),
                "total_score": total_score,
                "formula": (
                    f"{base_priority:g} + {time_boost:g} + "
                    f"{config.HOTSPOT_REQUEST_WEIGHT:g}*{recent_requests} - "
                    f"{config.HOTSPOT_DISTANCE_PENALTY:g}*{distance_m:g}"
                ),
                "is_winner": False,
            }

        # Deterministic tie-break: highest score, highest base_priority, shortest distance, node_id
        winner_id = max(
            breakdowns.keys(),
            key=lambda nid: (
                breakdowns[nid]["total_score"],
                breakdowns[nid]["base_priority"],
                -breakdowns[nid]["distance_m"],
                nid,
            ),
        )
        breakdowns[winner_id]["is_winner"] = True

        ranked = sorted(
            breakdowns.values(),
            key=lambda item: item["total_score"],
            reverse=True,
        )

        return {
            "current_node": current_node,
            "hour": current_hour,
            "winner": winner_id,
            "winner_label": breakdowns[winner_id]["label"],
            "winner_score": breakdowns[winner_id]["total_score"],
            "scores": breakdowns,
            "ranked": ranked,
        }

    def pick_best_hotspot(
        self,
        current_node: str,
        now: datetime | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Convenience helper returning (winning_node_id, full_score_report)."""
        report = self.score_all(current_node=current_node, now=now)
        return report["winner"], report
