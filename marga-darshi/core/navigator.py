"""Dijkstra pathfinder, turn/heading generator, and virtual segment builder."""

from __future__ import annotations

import heapq
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import config
from core.geo import snap_heading_90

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
    motion: str = "forward"
    travel_heading: float | None = None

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
    motion: str = "forward"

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
            "motion": self.motion,
        }


def compute_turn_angle(current_heading: float, next_heading: float) -> float:
    """Return exact orthogonal signed turn angle in {-90.0, 0.0, 90.0, 180.0} (+right, -left)."""
    cur = snap_heading_90(current_heading)
    nxt = snap_heading_90(next_heading)
    delta = ((nxt - cur + 180.0) % 360.0) - 180.0
    if delta == -180.0:
        return 180.0
    return float(delta)


def compute_turn(current_heading: float, next_heading: float) -> str:
    """Classify exact perpendicular turn direction from current heading to next edge heading."""
    delta = compute_turn_angle(current_heading, next_heading)
    if delta == 0.0:
        return "straight"
    if delta == 90.0:
        return "right"
    if delta == -90.0:
        return "left"
    return "u_turn"


def _axis_heading(dx: float, dy: float) -> float:
    """Return exact cardinal compass heading (0=N, 90=E, 180=S, 270=W) for an axis-aligned SVG delta."""
    if abs(dx) >= abs(dy):
        return 90.0 if dx >= 0.0 else 270.0
    return 180.0 if dy >= 0.0 else 0.0


def _orthogonalize_edge(
    u_xy: tuple[float, float],
    v_xy: tuple[float, float],
    dist_m: float,
    edge_heading: float,
    current_heading: float,
    min_leg_svg: float = 1.0,
) -> list[tuple[tuple[float, float], tuple[float, float], float, float]]:
    """Decompose a diagonal segment into exact perpendicular Manhattan legs (0/90/180/270)."""
    x1, y1 = u_xy
    x2, y2 = v_xy
    dx = x2 - x1
    dy = y2 - y1

    if abs(dx) < min_leg_svg or abs(dy) < min_leg_svg:
        return [(u_xy, v_xy, snap_heading_90(edge_heading), dist_m)]

    horiz_heading = 90.0 if dx > 0.0 else 270.0
    vert_heading = 180.0 if dy > 0.0 else 0.0
    total_svg = abs(dx) + abs(dy)
    horiz_dist = round(dist_m * (abs(dx) / total_svg), 3)
    vert_dist = round(max(0.0, dist_m - horiz_dist), 3)

    # Prefer the leg order that minimizes the initial turn angle; break ties by longer leg first.
    horiz_turn = abs(compute_turn_angle(current_heading, horiz_heading))
    vert_turn = abs(compute_turn_angle(current_heading, vert_heading))
    if (horiz_turn < vert_turn) or (horiz_turn == vert_turn and abs(dx) >= abs(dy)):
        corner = (x2, y1)
        return [
            (u_xy, corner, horiz_heading, horiz_dist),
            (corner, v_xy, vert_heading, vert_dist),
        ]
    corner = (x1, y2)
    return [
        (u_xy, corner, vert_heading, vert_dist),
        (corner, v_xy, horiz_heading, horiz_dist),
    ]


def _format_distance_m(distance_m: float) -> str:
    """Format meter distances cleanly (preserving sub-meter prototype values)."""
    if distance_m >= 10.0:
        return str(int(round(distance_m)))
    text = f"{distance_m:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def compute_sim_duration(distance_m: float) -> float:
    """Scale physical floor-prototype distance (m) to demo-friendly 2D animation seconds."""
    if distance_m <= 0.0:
        return 0.0
    raw_s = distance_m / 0.5
    return round(min(config.SIM_EDGE_MAX_DURATION_S, max(0.6, raw_s)), 2)


class CampusNavigator:
    """Weighted graph navigator over JNNCE campus landmarks."""

    def __init__(self, map_path: Path | str | None = None) -> None:
        self.map_path = Path(map_path) if map_path else config.CAMPUS_MAP_PATH
        self.nodes: dict[str, dict[str, Any]] = {}
        self.adj: dict[str, list[dict[str, Any]]] = {}
        self.meta: dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        """Load or reload campus nodes and directed edges from JSON."""
        with self.map_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)

        width_cm = float(data.get("width_cm", config.MAP_WIDTH_CM))
        height_cm = float(data.get("height_cm", config.MAP_HEIGHT_CM))
        width_m = float(data.get("width_m", width_cm / 100.0))
        height_m = float(data.get("height_m", height_cm / 100.0))
        road_width_cm = float(data.get("road_width_cm", config.ROAD_WIDTH_CM))
        self.meta = {
            "campus": str(data.get("campus", "JNNCE Shivamogga — 300 cm × 300 cm Floor Prototype")),
            "width_cm": width_cm,
            "height_cm": height_cm,
            "width_m": width_m,
            "height_m": height_m,
            "road_width_cm": road_width_cm,
        }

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
                    "heading": snap_heading_90(float(edge["heading"])),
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

    def find_path_no_uturn(
        self,
        start_node: str,
        target_node: str,
        start_heading: float,
    ) -> tuple[list[str], float, list[dict[str, Any]]]:
        """Compute shortest path via Dijkstra over (node_id, heading_deg) forbidding 180° U-turns.

        Allowed relative turn angles are -90.0, 0.0, and 90.0. A small tie-break penalty
        of 0.001 per 90° turn prefers fewer turns on equal-distance routes. Falls back to
        plain shortest-path ``find_path()`` only if ``target_node`` is unreachable without
        a U-turn (e.g., starting inside a dead-end gate spur facing outward).
        """
        self._validate_node(start_node)
        self._validate_node(target_node)

        if start_node == target_node:
            return [start_node], 0.0, []

        init_heading = snap_heading_90(start_heading)
        start_state = (start_node, init_heading)
        turn_penalty_per_90 = 0.001

        best_cost: dict[tuple[str, float], float] = {start_state: 0.0}
        prev: dict[tuple[str, float], tuple[tuple[str, float], dict[str, Any]]] = {}
        heap: list[tuple[float, str, float]] = [(0.0, start_node, init_heading)]
        goal_state: tuple[str, float] | None = None

        while heap:
            cur_cost, u, cur_heading = heapq.heappop(heap)
            state = (u, cur_heading)
            if cur_cost > best_cost.get(state, float("inf")):
                continue
            if u == target_node:
                goal_state = state
                break

            for edge in self.adj.get(u, []):
                edge_heading = snap_heading_90(edge["heading"])
                turn_deg = compute_turn_angle(cur_heading, edge_heading)
                if turn_deg not in (-90.0, 0.0, 90.0):
                    continue
                v = edge["to"]
                next_state = (v, edge_heading)
                turn_penalty = turn_penalty_per_90 if turn_deg != 0.0 else 0.0
                alt_cost = cur_cost + edge["distance_m"] + turn_penalty
                if alt_cost < best_cost.get(next_state, float("inf")):
                    best_cost[next_state] = alt_cost
                    prev[next_state] = (state, edge)
                    heapq.heappush(heap, (alt_cost, v, edge_heading))

        if goal_state is None:
            return self.find_path(start_node, target_node)

        node_path: list[str] = []
        edge_list: list[dict[str, Any]] = []
        cur_state = goal_state
        while cur_state != start_state:
            node_path.append(cur_state[0])
            parent_state, edge = prev[cur_state]
            edge_list.append(edge)
            cur_state = parent_state
        node_path.append(start_node)
        node_path.reverse()
        edge_list.reverse()

        total_dist = sum(edge["distance_m"] for edge in edge_list)
        return node_path, total_dist, edge_list

    def shortest_distance(self, start_node: str, target_node: str) -> float:
        """Return shortest path distance in meters between two nodes."""
        _, total_dist, _ = self.find_path(start_node, target_node)
        return total_dist

    def build_route(
        self,
        start_node: str,
        target_node: str,
        current_heading: float = config.START_HEADING_DEG,
        *,
        allow_uturn: bool = False,
        motion: str = "forward",
    ) -> RoutePlan:
        """Build a full RoutePlan with virtual segments and bilingual directions."""
        motion_norm = "backward" if str(motion).strip().lower() in {"backward", "reverse"} else "forward"
        if motion_norm == "backward" or allow_uturn:
            node_path, total_dist, edges = self.find_path(start_node, target_node)
        else:
            node_path, total_dist, edges = self.find_path_no_uturn(
                start_node, target_node, start_heading=current_heading
            )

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
                final_heading=snap_heading_90(current_heading),
                english_directions=f"You are already at {label}.",
                kannada_directions=f"ನೀವು ಈಗಾಗಲೇ {kn_label} ಬಳಿ ಇದ್ದೀರಿ.",
                motion=motion_norm,
            )

        segments: list[RouteSegment] = []
        en_steps: list[str] = []
        kn_steps: list[str] = []
        heading = snap_heading_90(current_heading)

        for idx, edge in enumerate(edges):
            u = node_path[idx]
            v = node_path[idx + 1]
            u_info = self.nodes[u]
            v_info = self.nodes[v]
            u_xy = (float(u_info["x"]), float(u_info["y"]))
            v_xy = (float(v_info["x"]), float(v_info["y"]))
            edge_heading = snap_heading_90(edge["heading"])
            dist_m = edge["distance_m"]

            ortho_ref_heading = (
                snap_heading_90((heading + 180.0) % 360.0) if motion_norm == "backward" else heading
            )
            legs = _orthogonalize_edge(
                u_xy=u_xy,
                v_xy=v_xy,
                dist_m=dist_m,
                edge_heading=edge_heading,
                current_heading=ortho_ref_heading,
            )

            v_label = v_info["label"]
            v_kn_label = v_info.get("kannada_label", v_label)

            for leg_idx, (leg_from_xy, leg_to_xy, leg_heading, leg_dist_m) in enumerate(legs):
                is_final_leg = leg_idx == len(legs) - 1
                travel_heading = snap_heading_90(leg_heading)
                if motion_norm == "backward":
                    seg_heading = snap_heading_90((travel_heading + 180.0) % 360.0)
                else:
                    seg_heading = travel_heading
                turn_deg = compute_turn_angle(heading, seg_heading)
                turn = compute_turn(heading, seg_heading)
                duration_s = compute_sim_duration(leg_dist_m)
                seg_to_node = v if is_final_leg else u
                seg_to_label = v_label if is_final_leg else f"{v_label} corner"

                segments.append(
                    RouteSegment(
                        from_node=u,
                        to_node=seg_to_node,
                        from_label=u_info["label"],
                        to_label=seg_to_label,
                        distance_m=leg_dist_m,
                        duration_s=duration_s,
                        heading=seg_heading,
                        turn=turn,
                        from_xy=leg_from_xy,
                        to_xy=leg_to_xy,
                        turn_deg=turn_deg,
                        motion=motion_norm,
                        travel_heading=travel_heading,
                    )
                )

                en_turn, kn_turn = _TURN_TEXT[turn]
                dist_str = _format_distance_m(leg_dist_m)
                if motion_norm == "backward":
                    if turn == "straight":
                        en_step = f"Reverse straight {dist_str}m"
                        kn_step = f"{dist_str} ಮೀಟರ್ ನೇರವಾಗಿ ಹಿಂದಕ್ಕೆ ಚಲಿಸಿ"
                    else:
                        en_step = f"{en_turn}, then reverse {dist_str}m"
                        kn_step = f"{kn_turn}, ನಂತರ {dist_str} ಮೀಟರ್ ಹಿಂದಕ್ಕೆ ಚಲಿಸಿ"
                    if is_final_leg:
                        en_steps.append(f"{en_step} to {v_label}")
                        kn_steps.append(f"{v_kn_label} ಕಡೆಗೆ {kn_step}")
                    else:
                        en_steps.append(en_step)
                        kn_steps.append(kn_step)
                else:
                    if is_final_leg:
                        en_steps.append(f"{en_turn} {dist_str}m to {v_label}")
                        kn_steps.append(f"{v_kn_label} ಕಡೆಗೆ {dist_str} ಮೀಟರ್ {kn_turn}")
                    else:
                        en_steps.append(f"{en_turn} {dist_str}m")
                        kn_steps.append(f"{dist_str} ಮೀಟರ್ {kn_turn}")
                heading = seg_heading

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
            motion=motion_norm,
        )
