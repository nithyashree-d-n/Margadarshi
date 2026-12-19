"""Future physical Raspberry Pi GPIO driver stub (L298N + HC-SR04)."""

from __future__ import annotations

import threading
from typing import Any

from hal.base_driver import RobotDriver


class GpioRobotDriver(RobotDriver):
    """Hardware driver stub for L298N motor controller and HC-SR04 ultrasonics."""

    def __init__(self) -> None:
        raise NotImplementedError(
            "GpioRobotDriver requires physical Raspberry Pi GPIO hardware; "
            "use SimRobotDriver for virtual twin mode."
        )

    def move_segment(
        self,
        segment: dict[str, Any],
        stop_event: threading.Event | None = None,
    ) -> bool:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def get_telemetry(self) -> dict[str, Any]:
        raise NotImplementedError

    def set_obstacle(self, active: bool) -> None:
        raise NotImplementedError

    def set_user_far(self, active: bool) -> None:
        raise NotImplementedError

    def set_position(
        self,
        node_id: str,
        x: float,
        y: float,
        heading: float = 0.0,
    ) -> None:
        raise NotImplementedError

    def manual_drive(
        self,
        direction: str,
        duration_ms: int = 400,
        pwm: int | None = None,
    ) -> None:
        raise NotImplementedError
