"""Direct Pi 3B+ / L298N drive. All GPIO numbers use BCM numbering."""

from __future__ import annotations

import threading
import time
from contextlib import ExitStack

import config
from hal.base_driver import RobotDriver, quantize_turn_90, snap_heading_90

# IN1, IN2, IN3, IN4. Turns pivot in place.
DIRECTIONS = {
    "forward": (1, 0, 1, 0),
    "backward": (0, 1, 0, 1),
    "left": (0, 1, 1, 0),
    "right": (1, 0, 0, 1),
}


class GpioRobotDriver(RobotDriver):
    """Time-based pose estimates and injected alerts, without physical sensors."""

    def __init__(self, start_node=config.START_NODE, start_xy=(92.9, 71.04),
                 start_heading=config.START_HEADING_DEG, *, pin_factory=None):
        self._lock = threading.RLock()
        self._closed = False
        self._timer = None
        self._generation = 0
        self._manual_turn = None
        self._state = dict(front_cm=None, rear_cm=None, obstacle_active=False,
                           user_far_active=False, motor_pwm=0, escort_mode="Idle")
        # Claim enables first, initially low. Release them last on partial setup.
        with ExitStack() as stack:
            self._setup_devices(stack, pin_factory)
            self.set_position(start_node, *start_xy, start_heading)
            self._devices = stack.pop_all()

    def _setup_devices(self, stack, pin_factory):
        from gpiozero import DigitalOutputDevice, PWMOutputDevice

        self._enables = [
            stack.enter_context(PWMOutputDevice(pin, initial_value=0, pin_factory=pin_factory))
            for pin in (12, 13)
        ]
        self._inputs = [
            stack.enter_context(DigitalOutputDevice(pin, initial_value=False, pin_factory=pin_factory))
            for pin in (17, 27, 22, 23)
        ]

    def _off(self):
        # Attempt every output even when one GPIO write fails.
        self._state.update(motor_pwm=0, escort_mode="Stopped")
        with ExitStack() as cleanup:
            for device in reversed(self._enables + self._inputs):
                cleanup.callback(device.off)

    def _brake(self, duration_ms=None):
        """Apply L298N dynamic short-brake (all inputs HIGH, enables 100%), then release."""
        brake_ms = config.TURN_BRAKE_MS if duration_ms is None else int(duration_ms)
        if self._closed or brake_ms <= 0:
            self._off()
            return
        try:
            for enable in self._enables:
                enable.value = 0
            for output in self._inputs:
                output.value = 1
            for enable in self._enables:
                enable.value = 1.0
            self._state.update(motor_pwm=0, escort_mode="Braking")
            time.sleep(brake_ms / 1000.0)
        finally:
            self._off()

    def _drive(self, direction, pwm):
        self._off()
        for output, value in zip(self._inputs, DIRECTIONS[direction]):
            output.value = value
        for enable in self._enables:
            enable.value = pwm / 255
        self._state.update(motor_pwm=pwm, escort_mode=direction.title())

    def _flush_manual_turn(self):
        if not self._manual_turn:
            return
        direction, started_at = self._manual_turn
        self._manual_turn = None
        dt = max(0.0, time.monotonic() - started_at)
        current = float(self._state.get("heading", 0.0))
        if direction == "left":
            deg_per_s = 90.0 / max(0.05, config.TURN_LEFT_90_MS / 1000.0)
            self._state["heading"] = snap_heading_90(current - deg_per_s * dt)
        elif direction == "right":
            deg_per_s = 90.0 / max(0.05, config.TURN_RIGHT_90_MS / 1000.0)
            self._state["heading"] = snap_heading_90(current + deg_per_s * dt)

    def stop(self):
        with self._lock:
            self._generation += 1
            if self._timer:
                self._timer.cancel()
                self._timer = None
            self._flush_manual_turn()
            self._state["target_node"] = None
            if not self._closed:
                self._off()

    def close(self):
        with self._lock:
            if not self._closed:
                try:
                    self.stop()
                finally:
                    self._closed = True
                    self._devices.close()

    def get_telemetry(self):
        with self._lock:
            return self._state.copy()

    def set_position(self, node_id, x, y, heading=0.0):
        with self._lock:
            self.stop()
            self._state.update(current_node=node_id, x=float(x), y=float(y),
                               heading=snap_heading_90(heading), segment_progress=0.0)

    def _blocked(self):
        return self._state["obstacle_active"] or self._state["user_far_active"]

    def _alert(self, key, active):
        with self._lock:
            self._state[key] = bool(active)
            if self._closed:
                return
            if self._blocked():
                self._off()
                self._state["escort_mode"] = "Paused (alert)"
            elif not self._state["motor_pwm"]:
                self._state["escort_mode"] = "Stopped"

    def set_obstacle(self, active):
        self._alert("obstacle_active", active)

    def set_user_far(self, active):
        self._alert("user_far_active", active)

    def _expire(self, generation):
        with self._lock:
            if generation == self._generation:
                self.stop()

    def manual_drive(self, direction, duration_ms=400, pwm=None):
        with self._lock:
            self.stop()
            direction = direction.strip().lower()
            if self._closed or self._blocked() or direction == "stop":
                return
            if direction not in DIRECTIONS:
                raise ValueError(f"Unsupported direction: {direction}")
            duty = min(255, int(config.PWM_CRUISE if pwm is None else pwm))
            duration = min(2000, int(duration_ms))
            if duty <= 0 or duration <= 0:
                return
            try:
                self._drive(direction, duty)
                if direction in ("left", "right"):
                    self._manual_turn = (direction, time.monotonic())
                self._timer = threading.Timer(duration / 1000, self._expire, (self._generation,))
                self._timer.daemon = True
                self._timer.start()
            except BaseException:
                self.stop()
                raise

    @staticmethod
    def _compute_turn_phase(segment, current_heading=None):
        if current_heading is not None and segment.get("heading") is not None:
            raw_delta = snap_heading_90(segment["heading"]) - snap_heading_90(current_heading)
        elif segment.get("turn_deg") is not None:
            raw_delta = float(segment["turn_deg"])
        else:
            fallback = {"straight": 0.0, "left": -90.0, "right": 90.0, "u_turn": 180.0}
            raw_delta = fallback.get(segment.get("turn", "straight"), 0.0)
        delta = quantize_turn_90(raw_delta)
        if delta == 0.0:
            return None, 0.0
        if delta == -90.0:
            turn_ms = max(40, int(config.TURN_LEFT_90_MS))
            return ("left", turn_ms, config.TURN_PWM), -90.0
        if delta == 90.0:
            turn_ms = max(40, int(config.TURN_RIGHT_90_MS))
            return ("right", turn_ms, config.TURN_PWM), 90.0
        turn_ms = max(40, int(config.TURN_180_MS))
        return ("right", turn_ms, config.TURN_PWM), 180.0

    def _run_phase_loop(self, direction, ms, pwm, generation, stop_event, *,
                        start_heading=0.0, delta=0.0, target_heading=0.0,
                        x=0.0, y=0.0, tx=0.0, ty=0.0, brake_on_end=False):
        elapsed = 0.0
        duration = ms / 1000.0
        last = time.monotonic()
        while True:
            with self._lock:
                if generation != self._generation or (stop_event and stop_event.is_set()):
                    return False
                now = time.monotonic()
                if self._state["motor_pwm"]:
                    elapsed += now - last
                    last = now
                else:
                    last = now
                if elapsed >= duration:
                    if brake_on_end:
                        self._brake()
                    else:
                        self._off()
                    return True
                if not self._blocked() and not self._state["motor_pwm"]:
                    self._drive(direction, pwm)
                    # Start counting only after the motor command has been applied.
                    last = time.monotonic()
                ratio = min(1.0, elapsed / duration)
                if direction in ("left", "right"):
                    self._state["heading"] = round((start_heading + delta * ratio) % 360.0, 1)
                elif direction in ("forward", "backward"):
                    self._state.update(heading=target_heading,
                                       x=x + (tx - x) * ratio, y=y + (ty - y) * ratio,
                                       segment_progress=round(ratio, 3))
            time.sleep(min(0.01 if direction in ("left", "right") else 0.02, max(0.002, duration - elapsed)))

    def _run_timed_turn(self, direction, ms, pwm, generation, stop_event, *,
                        start_heading, delta, target_heading):
        return self._run_phase_loop(
            direction, ms, pwm, generation, stop_event,
            start_heading=start_heading, delta=delta, target_heading=target_heading,
            brake_on_end=True,
        )

    def move_segment(self, segment, stop_event=None):
        with self._lock:
            self.stop()
            if self._closed or (stop_event and stop_event.is_set()):
                return False
            generation = self._generation
            raw_motion = str(segment.get("motion", "forward")).strip().lower()
            motion = "backward" if raw_motion in ("backward", "reverse") else "forward"
            drive_dir = "backward" if motion == "backward" else "forward"
            start_heading = snap_heading_90(self._state.get("heading", 0.0))
            turn_phase, delta = self._compute_turn_phase(segment, current_heading=start_heading)
            distance = float(segment.get("distance_m", config.DEMO_EDGE_METERS))
            forward_ms = (
                0
                if distance <= 0.0
                else config.compute_forward_ms(distance, real_distance=config.GPIO_REAL_DISTANCE)
            )
            x, y = segment["from_xy"]
            tx, ty = segment["to_xy"]
            if delta != 0.0:
                target_heading = snap_heading_90(start_heading + delta)
            elif segment.get("heading") is not None:
                target_heading = snap_heading_90(segment["heading"])
            else:
                target_heading = start_heading
            self._state.update(current_node=segment["from"], target_node=segment["to"],
                               x=x, y=y, segment_progress=0.0)

        # Only the current command may change outputs or finish a route.
        try:
            if turn_phase is not None:
                direction, ms, pwm = turn_phase
                if config.PRE_TURN_SETTLE_S > 0:
                    if stop_event and stop_event.wait(config.PRE_TURN_SETTLE_S):
                        return False
                    if not stop_event:
                        time.sleep(config.PRE_TURN_SETTLE_S)
                if not self._run_timed_turn(
                    direction, ms, pwm, generation, stop_event,
                    start_heading=start_heading, delta=delta, target_heading=target_heading,
                ):
                    return False
                with self._lock:
                    if generation != self._generation or (stop_event and stop_event.is_set()):
                        return False
                    self._state["heading"] = target_heading
                if config.TURN_SETTLE_S > 0:
                    if stop_event and stop_event.wait(config.TURN_SETTLE_S):
                        return False
                    if not stop_event:
                        time.sleep(config.TURN_SETTLE_S)

            if forward_ms > 0 and not self._run_phase_loop(
                drive_dir, forward_ms, config.PWM_CRUISE, generation, stop_event,
                start_heading=target_heading, delta=0.0, target_heading=target_heading,
                x=x, y=y, tx=tx, ty=ty, brake_on_end=True,
            ):
                return False

            with self._lock:
                if generation != self._generation or (stop_event and stop_event.is_set()):
                    return False
                self._state.update(current_node=segment["to"], heading=target_heading,
                                   x=tx, y=ty, segment_progress=1.0)
                return True
        finally:
            with self._lock:
                if generation == self._generation:
                    self.stop()
