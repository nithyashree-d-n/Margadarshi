"""USB Serial RobotDriver for Arduino Uno/Nano + L298N differential drive."""

from __future__ import annotations

import glob
import queue
import threading
import time
from typing import Any

import serial

import config
from hal.base_driver import RobotDriver


def detect_serial_port(preferred: str = "") -> str:
    """Find an available Arduino serial port (USB or HC-05 Bluetooth) on Pi or Windows."""
    if preferred:
        return preferred
    candidates = (
        sorted(glob.glob("/dev/ttyACM*"))
        + sorted(glob.glob("/dev/ttyUSB*"))
        + sorted(glob.glob("/dev/rfcomm*"))
        + sorted(glob.glob("COM*"))
    )
    if candidates:
        return candidates[0]
    return "/dev/ttyACM0"


class ArduinoRobotDriver(RobotDriver):
    """Drives real Arduino motors over pyserial while tracking 2D pose for the UI."""

    def __init__(
        self,
        port: str = config.SERIAL_PORT,
        baud: int = config.SERIAL_BAUD,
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

        resolved_port = detect_serial_port(port)
        self._ser = serial.Serial(resolved_port, baudrate=baud, timeout=0.1)
        self._events: queue.Queue[str] = queue.Queue()
        self._closing = threading.Event()
        self._reader_thread = threading.Thread(
            target=self._read_loop,
            daemon=True,
            name="ArduinoSerialReader",
        )
        self._reader_thread.start()

        # Arduino Uno/Nano resets on serial open; wait for READY or 2.0s max
        deadline = time.monotonic() + 2.2
        while time.monotonic() < deadline:
            try:
                msg = self._events.get(timeout=0.1)
                if msg == "READY":
                    break
            except queue.Empty:
                continue

    def _read_loop(self) -> None:
        while not self._closing.is_set():
            try:
                raw = self._ser.readline()
                if raw:
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if line:
                        self._events.put(line)
            except Exception:
                if self._closing.is_set():
                    break
                time.sleep(0.05)

    def _send(self, cmd: str) -> None:
        with self._lock:
            if self._ser.is_open:
                self._ser.write(f"{cmd}\n".encode("ascii"))
                self._ser.flush()

    def _drain_events(self) -> None:
        while not self._events.empty():
            try:
                self._events.get_nowait()
            except queue.Empty:
                break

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
        self._drain_events()
        self._send(cmd)

        active_elapsed_s = 0.0
        expected_s = max(0.1, expected_ms / 1000.0)
        watchdog_s = expected_s + 12.0
        wall_idle_s = 0.0
        tick = 0.05

        while True:
            if stop_event is not None and stop_event.is_set():
                self.stop()
                return False

            try:
                ev = self._events.get(timeout=tick)
                if ev == "DONE":
                    return True
            except queue.Empty:
                pass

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
                    self._escort_mode = f"Arduino Drive ({config.PWM_CRUISE} PWM)"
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

        # 1. Execute calibrated turn if needed
        if turn == "left":
            if not self._run_timed_cmd(f"L:{config.TURN_LEFT_90_MS}", config.TURN_LEFT_90_MS, stop_event):
                return False
        elif turn == "right":
            if not self._run_timed_cmd(f"R:{config.TURN_RIGHT_90_MS}", config.TURN_RIGHT_90_MS, stop_event):
                return False
        elif turn == "u_turn":
            if not self._run_timed_cmd(f"R:{config.TURN_180_MS}", config.TURN_180_MS, stop_event):
                return False

        # 2. Execute calibrated forward drive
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
        self._send("S")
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
        self._send(cmd_map[direction])
        with self._lock:
            self._motor_pwm = pwm_val
            self._escort_mode = f"Manual: {direction.title()} ({pwm_val} PWM)"

    def set_obstacle(self, active: bool) -> None:
        with self._lock:
            self._obstacle_active = bool(active)
            self._front_cm = 25.0 if self._obstacle_active else 180.0
            paused_now = self._obstacle_active or self._user_far_active
        self._send("PAUSE" if paused_now else "RESUME")

    def set_user_far(self, active: bool) -> None:
        with self._lock:
            self._user_far_active = bool(active)
            self._rear_cm = 165.0 if self._user_far_active else 80.0
            paused_now = self._obstacle_active or self._user_far_active
        self._send("PAUSE" if paused_now else "RESUME")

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

    def close(self) -> None:
        self.stop()
        self._closing.set()
        with self._lock:
            if self._ser.is_open:
                self._ser.close()
