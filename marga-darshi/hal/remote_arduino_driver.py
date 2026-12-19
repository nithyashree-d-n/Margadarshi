"""Remote HTTP-to-Pi RobotDriver for Laptop Server -> Pi 3B+ -> Arduino."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from typing import Any

import config
from hal.base_driver import RobotDriver


class RemoteArduinoDriver(RobotDriver):
    """Sends motor commands from Laptop server to pi_motor_bridge.py over Wi-Fi."""

    def __init__(
        self,
        bridge_url: str = config.PI_BRIDGE_URL,
        start_node: str = config.START_NODE,
        start_xy: tuple[float, float] = (50.0, 90.0),
        start_heading: float = config.START_HEADING_DEG,
    ) -> None:
        self._base_url = bridge_url.rstrip("/")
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

    def _post_cmd(self, cmd: str) -> dict[str, Any]:
        req = urllib.request.Request(
            f"{self._base_url}/cmd",
            data=json.dumps({"cmd": cmd}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _get_status(self) -> dict[str, Any]:
        with urllib.request.urlopen(f"{self._base_url}/status", timeout=2.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _run_timed_cmd(
        self,
        cmd: str,
        expected_ms: int,
        stop_event: threading.Event | None,
        x1: float | None = None,
        y1: float | None = None,
        x2: float | None = None,
        y2: float | None = None,
    ) -> bool:
        before = self._get_status()
        target_seq = int(before.get("done_seq", 0)) + 1
        self._post_cmd(cmd)

        active_elapsed_s = 0.0
        expected_s = max(0.1, expected_ms / 1000.0)
        watchdog_s = expected_s + 12.0
        wall_idle_s = 0.0
        tick = 0.08

        while True:
            if stop_event is not None and stop_event.is_set():
                self.stop()
                return False

            st = self._get_status()
            if int(st.get("done_seq", 0)) >= target_seq and not st.get("busy", False):
                return True

            with self._lock:
                paused = self._obstacle_active or self._user_far_active
                if paused:
                    self._motor_pwm = config.PWM_STOP
                    self._escort_mode = (
                        "Halted (Obstacle)" if self._obstacle_active else "Paused (Visitor Far)"
                    )
                    wall_idle_s = 0.0
                else:
                    self._motor_pwm = config.PWM_CRUISE
                    self._escort_mode = f"Pi->Arduino Drive ({config.PWM_CRUISE} PWM)"
                    active_elapsed_s = min(expected_s, active_elapsed_s + tick)
                    wall_idle_s += tick
                    if x1 is not None and y1 is not None and x2 is not None and y2 is not None:
                        ratio = active_elapsed_s / expected_s
                        self._segment_progress = round(ratio, 3)
                        self._x = round(x1 + (x2 - x1) * ratio, 2)
                        self._y = round(y1 + (y2 - y1) * ratio, 2)

            if wall_idle_s > watchdog_s:
                self.stop()
                return False
            time.sleep(tick)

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
        turn = str(segment.get("turn", "straight"))

        with self._lock:
            self._current_node = from_node
            self._target_node = to_node
            self._heading = heading
            self._segment_progress = 0.0

        if turn == "left":
            if not self._run_timed_cmd(f"L:{config.TURN_LEFT_90_MS}", config.TURN_LEFT_90_MS, stop_event):
                return False
        elif turn == "right":
            if not self._run_timed_cmd(f"R:{config.TURN_RIGHT_90_MS}", config.TURN_RIGHT_90_MS, stop_event):
                return False
        elif turn == "u_turn":
            if not self._run_timed_cmd(f"R:{config.TURN_180_MS}", config.TURN_180_MS, stop_event):
                return False

        fwd_ms = config.compute_forward_ms(float(segment.get("distance_m", config.DEMO_EDGE_METERS)))
        ok = self._run_timed_cmd(
            f"F:{fwd_ms}:{config.PWM_CRUISE}",
            fwd_ms,
            stop_event,
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
        )
        if not ok:
            return False

        with self._lock:
            self._current_node = to_node
            self._target_node = None
            self._x = x2
            self._y = y2
            self._segment_progress = 1.0
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Idle (0 PWM)"
        return True

    def stop(self) -> None:
        try:
            self._post_cmd("S")
        except Exception:
            pass
        with self._lock:
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Stopped (0 PWM)"

    def manual_drive(
        self,
        direction: str,
        duration_ms: int = 400,
        pwm: int | None = None,
    ) -> None:
        direction = direction.strip().lower()
        if direction == "stop":
            self.stop()
            return
        dur = max(50, min(5000, int(duration_ms)))
        pwm_val = int(pwm if pwm is not None else config.PWM_CRUISE)
        cmd_map = {
            "forward": f"F:{dur}:{pwm_val}",
            "backward": f"B:{dur}:{pwm_val}",
            "left": f"L:{dur}:{pwm_val}",
            "right": f"R:{dur}:{pwm_val}",
        }
        if direction not in cmd_map:
            raise ValueError(f"Unsupported manual direction: {direction}")
        try:
            self._post_cmd(cmd_map[direction])
        except Exception:
            pass
        with self._lock:
            self._motor_pwm = pwm_val
            self._escort_mode = f"Manual: {direction.title()} ({pwm_val} PWM)"

    def set_obstacle(self, active: bool) -> None:
        with self._lock:
            self._obstacle_active = bool(active)
            self._front_cm = 25.0 if self._obstacle_active else 180.0
            paused_now = self._obstacle_active or self._user_far_active
        try:
            self._post_cmd("PAUSE" if paused_now else "RESUME")
        except Exception:
            pass

    def set_user_far(self, active: bool) -> None:
        with self._lock:
            self._user_far_active = bool(active)
            self._rear_cm = 165.0 if self._user_far_active else 80.0
            paused_now = self._obstacle_active or self._user_far_active
        try:
            self._post_cmd("PAUSE" if paused_now else "RESUME")
        except Exception:
            pass

    def set_position(
        self,
        node_id: str,
        x: float,
        y: float,
        heading: float = 0.0,
    ) -> None:
        self.stop()
        with self._lock:
            self._current_node = node_id
            self._target_node = None
            self._x = float(x)
            self._y = float(y)
            self._heading = float(heading)
            self._segment_progress = 0.0
            self._motor_pwm = config.PWM_STOP
            self._escort_mode = "Idle (0 PWM)"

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
