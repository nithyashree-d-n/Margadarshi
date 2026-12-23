"""Zero-cost geodesic math, SVG projection, and accuracy-weighted GPS smoothing."""

from __future__ import annotations

import math
import threading
import time
from typing import Any

EARTH_RADIUS_M = 6_371_000.0

# Default JNNCE Navule, Shivamogga bounding box (used if nodes lack lat/lon)
DEFAULT_JNNCE_BOUNDS: tuple[float, float, float, float] = (
    13.9665,  # min_lat (South)
    13.9705,  # max_lat (North)
    75.5765,  # min_lon (West)
    75.5815,  # max_lon (East)
)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def compass_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return initial compass bearing in degrees [0, 360) from point 1 to point 2."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    y = math.sin(dlambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    return round((math.degrees(math.atan2(y, x)) + 360.0) % 360.0, 1)


def snap_heading_90(heading_deg: float) -> float:
    """Snap any heading in degrees to the nearest exact cardinal angle (0, 90, 180, 270)."""
    normalized = float(heading_deg) % 360.0
    return float((int(math.floor((normalized + 45.0) / 90.0)) * 90) % 360)


def compute_geo_bounds(nodes: dict[str, dict[str, Any]]) -> tuple[float, float, float, float]:
    """Compute padded (min_lat, max_lat, min_lon, max_lon) from geo-tagged nodes."""
    lats = [float(n["lat"]) for n in nodes.values() if "lat" in n and "lon" in n]
    lons = [float(n["lon"]) for n in nodes.values() if "lat" in n and "lon" in n]
    if len(lats) < 2 or len(lons) < 2:
        return DEFAULT_JNNCE_BOUNDS
    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)
    lat_pad = max(0.00025, (max_lat - min_lat) * 0.12)
    lon_pad = max(0.00025, (max_lon - min_lon) * 0.12)
    return (min_lat - lat_pad, max_lat + lat_pad, min_lon - lon_pad, max_lon + lon_pad)


def latlon_to_svg_xy(
    lat: float,
    lon: float,
    bounds: tuple[float, float, float, float],
) -> tuple[float, float]:
    """Project WGS84 (lat, lon) onto the [8, 92] SVG map canvas (North = top)."""
    min_lat, max_lat, min_lon, max_lon = bounds
    span_lon = max(1e-6, max_lon - min_lon)
    span_lat = max(1e-6, max_lat - min_lat)
    nx = (lon - min_lon) / span_lon
    ny = (max_lat - lat) / span_lat
    x = max(4.0, min(96.0, 8.0 + nx * 84.0))
    y = max(6.0, min(96.0, 8.0 + ny * 84.0))
    return round(x, 2), round(y, 2)


class LiveGpsTracker:
    """Thread-safe accuracy-weighted EMA filter for live browser GPS streams."""

    def __init__(
        self,
        nodes: dict[str, dict[str, Any]],
        max_accuracy_m: float = 35.0,
        max_speed_mps: float = 20.0,
    ) -> None:
        self._lock = threading.Lock()
        self._max_accuracy_m = max_accuracy_m
        self._max_speed_mps = max_speed_mps
        self._nodes: dict[str, dict[str, Any]] = {}
        self._bounds: tuple[float, float, float, float] = DEFAULT_JNNCE_BOUNDS
        self.refresh_nodes(nodes)

        self._lat: float | None = None
        self._lon: float | None = None
        self._x: float | None = None
        self._y: float | None = None
        self._accuracy_m: float | None = None
        self._speed_mps: float | None = None
        self._heading_deg: float | None = None
        self._nearest_node: str | None = None
        self._nearest_dist_m: float | None = None
        self._last_ts: float = 0.0
        self._snap_enabled: bool = False
        self._rejected_count: int = 0

    def refresh_nodes(self, nodes: dict[str, dict[str, Any]]) -> None:
        with self._lock:
            self._nodes = dict(nodes)
            self._bounds = compute_geo_bounds(self._nodes)

    def set_snap_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._snap_enabled = bool(enabled)

    def update(
        self,
        lat: float,
        lon: float,
        accuracy_m: float = 10.0,
        speed_mps: float | None = None,
        heading_deg: float | None = None,
        snap_enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Ingest a raw GPS fix, reject high-error outliers, and smooth with EMA."""
        now = time.time()
        acc = max(1.0, float(accuracy_m))

        with self._lock:
            if snap_enabled is not None:
                self._snap_enabled = bool(snap_enabled)

            if acc > self._max_accuracy_m:
                self._rejected_count += 1
                return self._snapshot_locked(now)

            if self._lat is not None and self._lon is not None and self._last_ts > 0.0:
                dt = max(0.2, now - self._last_ts)
                jump_m = haversine_m(self._lat, self._lon, lat, lon)
                if jump_m / dt > self._max_speed_mps and acc > 8.0:
                    self._rejected_count += 1
                    return self._snapshot_locked(now)
                alpha = min(0.75, max(0.18, 4.0 / max(2.0, acc)))
                self._lat = self._lat + alpha * (lat - self._lat)
                self._lon = self._lon + alpha * (lon - self._lon)
            else:
                self._lat = float(lat)
                self._lon = float(lon)

            self._accuracy_m = round(acc, 1)
            self._speed_mps = round(float(speed_mps), 2) if speed_mps is not None else None
            self._heading_deg = round(float(heading_deg), 1) if heading_deg is not None else None
            self._last_ts = now
            self._x, self._y = latlon_to_svg_xy(self._lat, self._lon, self._bounds)

            best_id: str | None = None
            best_dist: float | None = None
            for nid, ndata in self._nodes.items():
                if "lat" in ndata and "lon" in ndata:
                    d = haversine_m(self._lat, self._lon, float(ndata["lat"]), float(ndata["lon"]))
                else:
                    # Fallback estimate when node doesn't yet have lat/lon
                    d = math.hypot(self._x - float(ndata["x"]), self._y - float(ndata["y"])) * 2.5
                if best_dist is None or d < best_dist:
                    best_dist = d
                    best_id = nid

            self._nearest_node = best_id
            self._nearest_dist_m = round(best_dist, 1) if best_dist is not None else None
            return self._snapshot_locked(now)

    def _snapshot_locked(self, now: float | None = None) -> dict[str, Any]:
        ts = now if now is not None else time.time()
        age_s = round(ts - self._last_ts, 1) if self._last_ts > 0 else None
        active = self._lat is not None and age_s is not None and age_s <= 15.0
        return {
            "gps_active": active,
            "gps_lat": round(self._lat, 7) if self._lat is not None else None,
            "gps_lon": round(self._lon, 7) if self._lon is not None else None,
            "gps_x": self._x,
            "gps_y": self._y,
            "gps_accuracy_m": self._accuracy_m,
            "gps_speed_mps": self._speed_mps,
            "gps_heading_deg": self._heading_deg,
            "gps_nearest_node": self._nearest_node,
            "gps_nearest_dist_m": self._nearest_dist_m,
            "gps_age_s": age_s,
            "gps_snap_enabled": self._snap_enabled,
            "gps_rejected_count": self._rejected_count,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._snapshot_locked()
