"""Virtual 2D twin and IoT telemetry simulator for Marga-Darshi."""

from __future__ import annotations

import threading
import time
from typing import Any

import config
from hal.base_driver import RobotDriver


class SimRobotDriver(RobotDriver):
    """Simulates 2D movement, front/rear ultrasonic sensors, and motor PWM."""

    def __init__(
        self,
        start_node: str = config.START_NODE,
        start_xy: tuple[float, float] = (50.0, 90.0),
        start_heading: float = config.START_HEADING_DEG,
    ) -> None:
        self._lock = threading.Lock()
        self._current_node: str = start_node
        self._target_node: str | None = None
        self._x: float = float(start_xy[0])
        self._y: float = float(start_xy[1])
        self._heading: float = float(start_heading)
        self._segment_progress: float = 0.0

        self._front_cm: float = 180.0
        self._rear_cm: float = 80.0
        self._motor_pwm: int = config.PWM_STOP
        self._escort_mode: str = "Idle (0 PWM)"

        self._obstacle_active: bool = False
        self._user_far_active: bool = False

    def set_position(
        self,
        node_id: str,
        x: float,
        y: float,
        heading: float = 0.0,
    ) -> None:
        with self._lock:
            self._current_node = node_id
            self._target_node = None
            self._x = float(x)
            self._y = float(y)
            self._heading = float(heading)
            self._segment_progress = 0.0
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Idle (0 PWM)"

    def set_obstacle(self, active: bool) -> None:
        with self._lock:
            self._obstacle_active = bool(active)
            # Respect hysteresis thresholds: <35 cm stops, >=45 cm resumes
            self._front_cm = 25.0 if self._obstacle_active else 180.0
            if self._obstacle_active:
                self._motor_pwm = config.PWM_STOP
                self._escort_mode = "Halted (Obstacle)"

    def set_user_far(self, active: bool) -> None:
        with self._lock:
            self._user_far_active = bool(active)
            self._rear_cm = 165.0 if self._user_far_active else 80.0
            if self._user_far_active:
                self._motor_pwm = config.PWM_STOP
                self._escort_mode = "Paused (Visitor Far)"

    def stop(self) -> None:
        with self._lock:
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Stopped (0 PWM)"

    def _compute_active_pwm_locked(self) -> tuple[int, str]:
        if self._rear_cm < config.REAR_USER_CLOSE_CM:
            return config.PWM_BRISK, f"Brisk ({config.PWM_BRISK} PWM)"
        return config.PWM_CRUISE, f"Cruise ({config.PWM_CRUISE} PWM)"

    def _is_paused_locked(self) -> tuple[bool, str]:
        if self._obstacle_active or self._front_cm < config.FRONT_OBSTACLE_STOP_CM:
            return True, "Halted (Obstacle)"
        if self._user_far_active or self._rear_cm > config.REAR_USER_FAR_CM:
            return True, "Paused (Visitor Far)"
        return False, ""

    def move_segment(
        self,
        segment: dict[str, Any],
        stop_event: threading.Event | None = None,
    ) -> bool:
        from_node = segment["from"]
        to_node = segment["to"]
        x1, y1 = float(segment["from_xy"][0]), float(segment["from_xy"][1])
        x2, y2 = float(segment["to_xy"][0]), float(segment["to_xy"][1])
        heading = float(segment.get("heading", 0.0))
        duration_s = max(0.1, float(segment.get("duration_s", 2.5)))

        with self._lock:
            self._current_node = from_node
            self._target_node = to_node
            self._heading = heading
            self._segment_progress = 0.0

        elapsed = 0.0
        tick = config.SIM_TICK_INTERVAL_S

        while elapsed < duration_s:
            if stop_event is not None and stop_event.is_set():
                self.stop()
                return False

            with self._lock:
                paused, pause_reason = self._is_paused_locked()
                if paused:
                    self._motor_pwm = config.PWM_STOP
                    self._escort_mode = pause_reason
                else:
                    pwm, mode_label = self._compute_active_pwm_locked()
                    self._motor_pwm = pwm
                    self._escort_mode = mode_label
                    elapsed = min(duration_s, elapsed + tick)
                    ratio = elapsed / duration_s
                    self._segment_progress = round(ratio, 3)
                    self._x = round(x1 + (x2 - x1) * ratio, 2)
                    self._y = round(y1 + (y2 - y1) * ratio, 2)

            time.sleep(tick)

        with self._lock:
            self._current_node = to_node
            self._target_node = None
            self._x = x2
            self._y = y2
            self._segment_progress = 1.0
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Idle (0 PWM)"
        return True

    def get_telemetry(self) -> dict[str, Any]:
        with self._lock:
            return {
                "current_node": self._current_node,
                "target_node": self._target_node,
                "x": self._x,
                "y": self._y,
                "heading": self._heading,
                "segment_progress": self._segment_progress,
                "front_cm": self._front_cm,
                "rear_cm": self._rear_cm,
                "motor_pwm": self._motor_pwm,
                "escort_mode": self._escort_mode,
                "obstacle_active": self._obstacle_active,
                "user_far_active": self._user_far_active,
            }
