"""Virtual 2D twin and IoT telemetry simulator for Marga-Darshi."""

from __future__ import annotations

import math
import threading
import time
from typing import Any

import config
from hal.base_driver import RobotDriver, quantize_turn_90, snap_heading_90


class SimRobotDriver(RobotDriver):
    """Simulates 2D movement, front/rear ultrasonic sensors, and motor PWM."""

    def __init__(
        self,
        start_node: str = config.START_NODE,
        start_xy: tuple[float, float] = (92.9, 71.04),
        start_heading: float = config.START_HEADING_DEG,
    ) -> None:
        self._lock = threading.Lock()
        self._current_node: str = start_node
        self._target_node: str | None = None
        self._x: float = float(start_xy[0])
        self._y: float = float(start_xy[1])
        self._heading: float = snap_heading_90(start_heading)
        self._segment_progress: float = 0.0

        self._front_cm: float = 180.0
        self._rear_cm: float = 80.0
        self._motor_pwm: int = config.PWM_STOP
        self._escort_mode: str = "Idle (0 PWM)"

        self._obstacle_active: bool = False
        self._user_far_active: bool = False
        self._manual_stop = threading.Event()
        self._manual_thread: threading.Thread | None = None

    def set_position(
        self,
        node_id: str,
        x: float,
        y: float,
        heading: float = 0.0,
    ) -> None:
        self._stop_manual_thread()
        with self._lock:
            self._current_node = node_id
            self._target_node = None
            self._x = float(x)
            self._y = float(y)
            self._heading = snap_heading_90(heading)
            self._segment_progress = 0.0
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Idle (0 PWM)"

    def set_obstacle(self, active: bool) -> None:
        with self._lock:
            self._obstacle_active = bool(active)
            # Use a close front reading when active (below resume threshold) and clear distance when off.
            self._front_cm = 10.0 if self._obstacle_active else 180.0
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
        self._stop_manual_thread()
        with self._lock:
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Stopped (0 PWM)"

    def _stop_manual_thread(self) -> None:
        self._manual_stop.set()
        if self._manual_thread is not None and self._manual_thread.is_alive():
            if threading.current_thread() is not self._manual_thread:
                self._manual_thread.join(timeout=0.3)
        self._manual_thread = None

    def manual_drive(
        self,
        direction: str,
        duration_ms: int = 400,
        pwm: int | None = None,
    ) -> None:
        direction = direction.strip().lower()
        self._stop_manual_thread()

        if direction == "stop":
            with self._lock:
                self._motor_pwm = config.PWM_STOP
                self._escort_mode = "Idle (0 PWM)"
            return

        if direction not in {"forward", "backward", "left", "right"}:
            raise ValueError(f"Unsupported manual direction: {direction}")

        pwm_val = int(pwm if pwm is not None else config.PWM_CRUISE)
        dur_s = max(0.05, min(5.0, float(duration_ms) / 1000.0))
        self._manual_stop.clear()

        def _run_manual() -> None:
            tick = 0.05
            elapsed = 0.0
            # 0.5 m/s scaled to 0-100 SVG units on the configured map width and PWM ratio
            sim_speed_mps = 0.5
            speed_units_per_s = (
                (sim_speed_mps / max(0.5, config.MAP_WIDTH_M))
                * 100.0
                * (pwm_val / max(1, config.PWM_CRUISE))
            )
            turn_deg_per_s = 90.0 / max(0.1, config.TURN_LEFT_90_MS / 1000.0)
            with self._lock:
                start_heading = float(self._heading)
            turn_accum = 0.0

            while elapsed < dur_s and not self._manual_stop.is_set():
                with self._lock:
                    self._motor_pwm = pwm_val
                    self._escort_mode = f"Manual: {direction.title()} ({pwm_val} PWM)"
                    if direction == "left":
                        turn_accum -= turn_deg_per_s * tick
                        self._heading = round((start_heading + turn_accum) % 360.0, 1)
                    elif direction == "right":
                        turn_accum += turn_deg_per_s * tick
                        self._heading = round((start_heading + turn_accum) % 360.0, 1)
                    else:
                        sign = 1.0 if direction == "forward" else -1.0
                        rad = math.radians(self._heading)
                        dx = math.sin(rad) * speed_units_per_s * tick * sign
                        dy = -math.cos(rad) * speed_units_per_s * tick * sign
                        self._x = round(max(2.0, min(98.0, self._x + dx)), 2)
                        self._y = round(max(2.0, min(102.0, self._y + dy)), 2)
                elapsed += tick
                time.sleep(tick)

            with self._lock:
                if direction in ("left", "right"):
                    self._heading = snap_heading_90(start_heading + turn_accum)
                if not self._manual_stop.is_set():
                    self._motor_pwm = config.PWM_STOP
                    self._escort_mode = "Idle (0 PWM)"

        self._manual_thread = threading.Thread(target=_run_manual, daemon=True, name="SimManualDrive")
        self._manual_thread.start()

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
        self._stop_manual_thread()
        from_node = segment["from"]
        to_node = segment["to"]
        x1, y1 = float(segment["from_xy"][0]), float(segment["from_xy"][1])
        x2, y2 = float(segment["to_xy"][0]), float(segment["to_xy"][1])
        raw_duration = segment.get("duration_s", 2.5)
        raw_distance = segment.get("distance_m")
        raw_motion = str(segment.get("motion", "forward")).strip().lower()
        motion = "backward" if raw_motion in ("backward", "reverse") else "forward"
        is_turn_only = (raw_distance is not None and float(raw_distance) <= 0.0) or (
            raw_duration is not None and float(raw_duration) <= 0.0
        )
        duration_s = 0.0 if is_turn_only else max(0.1, float(raw_duration))
        tick = config.SIM_TICK_INTERVAL_S

        with self._lock:
            start_heading = snap_heading_90(self._heading)
            if segment.get("heading") is not None:
                delta = quantize_turn_90(snap_heading_90(segment["heading"]) - start_heading)
            elif segment.get("turn_deg") is not None:
                delta = quantize_turn_90(float(segment["turn_deg"]))
            elif segment.get("turn") is not None:
                fallback = {"straight": 0.0, "left": -90.0, "right": 90.0, "u_turn": 180.0}
                delta = quantize_turn_90(fallback.get(segment.get("turn", "straight"), 0.0))
            else:
                delta = 0.0
            target_heading = snap_heading_90(start_heading + delta)
            self._current_node = from_node
            self._target_node = to_node
            self._heading = start_heading
            self._segment_progress = 0.0

        # Execute exact quantized 90° pivot turn phase before advancing straight
        if delta != 0.0:
            if delta == -90.0:
                turn_duration_s = max(0.05, config.TURN_LEFT_90_MS / 1000.0)
                turn_label = "Turning Left 90°"
            elif delta == 90.0:
                turn_duration_s = max(0.05, config.TURN_RIGHT_90_MS / 1000.0)
                turn_label = "Turning Right 90°"
            else:
                turn_duration_s = max(0.05, config.TURN_180_MS / 1000.0)
                turn_label = "Turning 180°"
            turn_elapsed = 0.0
            while turn_elapsed < turn_duration_s:
                if stop_event is not None and stop_event.is_set():
                    self.stop()
                    return False
                with self._lock:
                    paused, pause_reason = self._is_paused_locked()
                    if paused:
                        self._motor_pwm = config.PWM_STOP
                        self._escort_mode = pause_reason
                    else:
                        self._motor_pwm = config.TURN_PWM
                        self._escort_mode = turn_label
                        turn_elapsed = min(turn_duration_s, turn_elapsed + tick)
                        ratio = turn_elapsed / turn_duration_s
                        self._heading = round((start_heading + delta * ratio) % 360.0, 1)
                time.sleep(min(tick, max(0.01, turn_duration_s - turn_elapsed)))
            with self._lock:
                self._heading = target_heading

        with self._lock:
            self._heading = target_heading

        elapsed = 0.0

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
                    if motion == "backward":
                        mode_label = f"Backstep ({pwm} PWM)"
                    self._motor_pwm = pwm
                    self._escort_mode = mode_label
                    self._heading = target_heading
                    elapsed = min(duration_s, elapsed + tick)
                    ratio = elapsed / duration_s
                    self._segment_progress = round(ratio, 3)
                    self._x = round(x1 + (x2 - x1) * ratio, 2)
                    self._y = round(y1 + (y2 - y1) * ratio, 2)

            time.sleep(tick)

        with self._lock:
            self._current_node = to_node
            self._target_node = None
            self._heading = target_heading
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
