"""Dijkstra pathfinder, turn/heading generator, and virtual segment builder."""

from __future__ import annotations

import heapq
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import config

_TURN_TEXT: dict[str, tuple[str, str]] = {
    "straight": ("Go straight", "ನೇರವಾಗಿ ಹೋಗಿ"),
    "right": ("Turn right", "ಬಲಕ್ಕೆ ತಿರುಗಿ"),
    "left": ("Turn left", "ಎಡಕ್ಕೆ ತಿರುಗಿ"),
    "u_turn": ("Turn around", "ಹಿಂದಕ್ಕೆ ತಿರುಗಿ"),
}


@dataclass(frozen=True)
class RouteSegment:
    """Single directed edge step for verbal guidance and HAL simulation."""

    from_node: str
    to_node: str
    from_label: str
    to_label: str
    distance_m: float
    duration_s: float
    heading: float
    turn: str
    from_xy: tuple[float, float]
    to_xy: tuple[float, float]
    turn_deg: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-friendly dict matching the HAL/UI contract."""
        data = asdict(self)
        data["from"] = data.pop("from_node")
        data["to"] = data.pop("to_node")
        return data


@dataclass(frozen=True)
class RoutePlan:
    """Complete shortest-path navigation plan between two campus nodes."""

    start_node: str
    target_node: str
    path: list[str]
    total_distance_m: float
    total_duration_s: float
    segments: list[RouteSegment]
    final_heading: float
    english_directions: str
    kannada_directions: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize route plan for API responses and logging."""
        return {
            "start_node": self.start_node,
            "target_node": self.target_node,
            "path": list(self.path),
            "total_distance_m": round(self.total_distance_m, 2),
            "total_duration_s": round(self.total_duration_s, 2),
            "segments": [seg.to_dict() for seg in self.segments],
            "final_heading": self.final_heading,
            "english_directions": self.english_directions,
            "kannada_directions": self.kannada_directions,
        }


def compute_turn_angle(current_heading: float, next_heading: float) -> float:
    """Return signed shortest turn angle in degrees [-180, 180] (+right, -left)."""
    delta = ((next_heading - current_heading + 180.0) % 360.0) - 180.0
    if delta == -180.0:
        return 180.0
    return round(delta, 1)


def compute_turn(current_heading: float, next_heading: float) -> str:
    """Classify turn direction from current heading to next edge heading."""
    delta = compute_turn_angle(current_heading, next_heading)
    if abs(delta) <= 25.0:
        return "straight"
    if 25.0 < delta <= 135.0:
        return "right"
    if -135.0 <= delta < -25.0:
        return "left"
    return "u_turn"


def _format_distance_m(distance_m: float) -> str:
    """Format meter distances cleanly (preserving sub-meter prototype values)."""
    if distance_m >= 10.0:
        return str(int(round(distance_m)))
    text = f"{distance_m:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def compute_sim_duration(distance_m: float) -> float:
    """Scale physical campus distance (m) to demo-friendly 2D animation seconds."""
    if distance_m <= 0.0:
        return 0.0
    raw_s = distance_m / 15.0
    return round(
        min(config.SIM_EDGE_MAX_DURATION_S, max(config.SIM_EDGE_MIN_DURATION_S, raw_s)),
        2,
    )


class CampusNavigator:
    """Weighted graph navigator over JNNCE campus landmarks."""

    def __init__(self, map_path: Path | str | None = None) -> None:
        self.map_path = Path(map_path) if map_path else config.CAMPUS_MAP_PATH
        self.nodes: dict[str, dict[str, Any]] = {}
        self.adj: dict[str, list[dict[str, Any]]] = {}
        self.reload()

    def reload(self) -> None:
        """Load or reload campus nodes and directed edges from JSON."""
        with self.map_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)

        self.nodes = data.get("nodes", {})
        self.adj = {node_id: [] for node_id in self.nodes}

        for edge in data.get("edges", []):
            src = edge["from"]
            dst = edge["to"]
            if src not in self.nodes or dst not in self.nodes:
                raise ValueError(f"Edge references unknown node: {src} -> {dst}")
            self.adj[src].append(
                {
                    "to": dst,
                    "distance_m": float(edge["distance_m"]),
                    "heading": float(edge["heading"]),
                }
            )

    def _validate_node(self, node_id: str) -> None:
        if node_id not in self.nodes:
            raise ValueError(f"Unknown campus node: '{node_id}'")

    def find_path(self, start_node: str, target_node: str) -> tuple[list[str], float, list[dict[str, Any]]]:
        """Compute shortest weighted path via Dijkstra's algorithm.

        Returns (node_path, total_distance_m, edge_list).
        """
        self._validate_node(start_node)
        self._validate_node(target_node)

        if start_node == target_node:
            return [start_node], 0.0, []

        dist: dict[str, float] = {start_node: 0.0}
        prev: dict[str, tuple[str, dict[str, Any]]] = {}
        heap: list[tuple[float, str]] = [(0.0, start_node)]

        while heap:
            cur_dist, u = heapq.heappop(heap)
            if cur_dist > dist.get(u, float("inf")):
                continue
            if u == target_node:
                break

            for edge in self.adj.get(u, []):
                v = edge["to"]
                alt = cur_dist + edge["distance_m"]
                if alt < dist.get(v, float("inf")):
                    dist[v] = alt
                    prev[v] = (u, edge)
                    heapq.heappush(heap, (alt, v))

        if target_node not in dist:
            raise ValueError(f"No path found from '{start_node}' to '{target_node}'")

        node_path: list[str] = []
        edge_list: list[dict[str, Any]] = []
        cur = target_node
        while cur != start_node:
            node_path.append(cur)
            parent, edge = prev[cur]
            edge_list.append(edge)
            cur = parent
        node_path.append(start_node)
        node_path.reverse()
        edge_list.reverse()

        return node_path, dist[target_node], edge_list

    def shortest_distance(self, start_node: str, target_node: str) -> float:
        """Return shortest path distance in meters between two nodes."""
        _, total_dist, _ = self.find_path(start_node, target_node)
        return total_dist

    def build_route(
        self,
        start_node: str,
        target_node: str,
        current_heading: float = config.START_HEADING_DEG,
    ) -> RoutePlan:
        """Build a full RoutePlan with virtual segments and bilingual directions."""
        node_path, total_dist, edges = self.find_path(start_node, target_node)

        if not edges:
            label = self.nodes[start_node]["label"]
            kn_label = self.nodes[start_node].get("kannada_label", label)
            return RoutePlan(
                start_node=start_node,
                target_node=target_node,
                path=node_path,
                total_distance_m=0.0,
                total_duration_s=0.0,
                segments=[],
                final_heading=current_heading,
                english_directions=f"You are already at {label}.",
                kannada_directions=f"ನೀವು ಈಗಾಗಲೇ {kn_label} ಬಳಿ ಇದ್ದೀರಿ.",
            )

        segments: list[RouteSegment] = []
        en_steps: list[str] = []
        kn_steps: list[str] = []
        heading = current_heading

        for idx, edge in enumerate(edges):
            u = node_path[idx]
            v = node_path[idx + 1]
            u_info = self.nodes[u]
            v_info = self.nodes[v]
            edge_heading = edge["heading"]
            dist_m = edge["distance_m"]
            turn_deg = compute_turn_angle(heading, edge_heading)
            turn = compute_turn(heading, edge_heading)
            duration_s = compute_sim_duration(dist_m)

            segments.append(
                RouteSegment(
                    from_node=u,
                    to_node=v,
                    from_label=u_info["label"],
                    to_label=v_info["label"],
                    distance_m=dist_m,
                    duration_s=duration_s,
                    heading=edge_heading,
                    turn=turn,
                    from_xy=(float(u_info["x"]), float(u_info["y"])),
                    to_xy=(float(v_info["x"]), float(v_info["y"])),
                    turn_deg=turn_deg,
                )
            )

            en_turn, kn_turn = _TURN_TEXT[turn]
            dist_str = _format_distance_m(dist_m)
            v_label = v_info["label"]
            v_kn_label = v_info.get("kannada_label", v_label)

            en_steps.append(f"{en_turn} {dist_str}m to {v_label}")
            kn_steps.append(f"{v_kn_label} ಕಡೆಗೆ {dist_str} ಮೀಟರ್ {kn_turn}")
            heading = edge_heading

        return RoutePlan(
            start_node=start_node,
            target_node=target_node,
            path=node_path,
            total_distance_m=total_dist,
            total_duration_s=sum(seg.duration_s for seg in segments),
            segments=segments,
            final_heading=heading,
            english_directions=", then ".join(en_steps) + ".",
            kannada_directions=", ನಂತರ ".join(kn_steps) + ".",
        )
