"""Abstract Hardware Abstraction Layer (HAL) interface for Marga-Darshi."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from typing import Any


def snap_heading_90(deg: float) -> float:
    """Snap a heading angle to the nearest exact cardinal 90° increment (0, 90, 180, 270)."""
    norm = float(deg) % 360.0
    quadrant = int((norm + 45.0) // 90.0) % 4
    return float(quadrant * 90)


def quantize_turn_90(delta_deg: float) -> float:
    """Quantize a relative turn delta to exact perpendicular increments: -90, 0, +90, or +180."""
    wrapped = ((float(delta_deg) + 180.0) % 360.0) - 180.0
    if wrapped == -180.0:
        wrapped = 180.0
    if abs(wrapped) < 45.0:
        return 0.0
    if abs(wrapped) >= 135.0:
        return 180.0
    return 90.0 if wrapped > 0 else -90.0


class RobotDriver(ABC):
    """Abstract robot mobility and sensor driver."""

    @abstractmethod
    def move_segment(
        self,
        segment: dict[str, Any],
        stop_event: threading.Event | None = None,
    ) -> bool:
        """Execute a single navigation segment.

        Returns True if the segment completed, False if cancelled via stop_event.
        """

    @abstractmethod
    def stop(self) -> None:
        """Immediately halt robot motors."""

    @abstractmethod
    def get_telemetry(self) -> dict[str, Any]:
        """Return live sensor, actuator, and 2D pose telemetry."""

    @abstractmethod
    def set_obstacle(self, active: bool) -> None:
        """Simulate or inject front obstacle detection state."""

    @abstractmethod
    def set_user_far(self, active: bool) -> None:
        """Simulate or inject rear visitor pacing state."""

    @abstractmethod
    def set_position(
        self,
        node_id: str,
        x: float,
        y: float,
        heading: float = 0.0,
    ) -> None:
        """Snap or initialize robot pose to a known campus node."""

    @abstractmethod
    def manual_drive(
        self,
        direction: str,
        duration_ms: int = 400,
        pwm: int | None = None,
    ) -> None:
        """Execute a manual remote-control command (forward, backward, left, right, stop)."""
