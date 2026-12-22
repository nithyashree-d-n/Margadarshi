"""Direct Pi 3B+ / L298N drive. All GPIO numbers use BCM numbering."""

from __future__ import annotations

import threading
import time
from contextlib import ExitStack

import config
from hal.base_driver import RobotDriver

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
        if direction == "left":
            deg_per_s = 90.0 / max(0.05, config.TURN_LEFT_90_MS / 1000.0)
            self._state["heading"] = round((self._state.get("heading", 0.0) - deg_per_s * dt) % 360.0, 1)
        elif direction == "right":
            deg_per_s = 90.0 / max(0.05, config.TURN_RIGHT_90_MS / 1000.0)
            self._state["heading"] = round((self._state.get("heading", 0.0) + deg_per_s * dt) % 360.0, 1)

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
                               heading=float(heading), segment_progress=0.0)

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
    def _compute_turn_phase(segment):
        if segment.get("turn_deg") is not None:
            delta = float(segment["turn_deg"])
        else:
            fallback = {"straight": 0.0, "left": -90.0, "right": 90.0, "u_turn": 180.0}
            delta = fallback.get(segment.get("turn", "straight"), 0.0)
        delta = ((delta + 180.0) % 360.0) - 180.0
        if delta == -180.0:
            delta = 180.0
        if abs(delta) < 2.0:
            return None, 0.0
        if delta < 0:
            turn_ms = max(40, int(round(abs(delta) / 90.0 * config.TURN_LEFT_90_MS)))
            return ("left", turn_ms, config.TURN_PWM), delta
        if delta > 135.0:
            extra = (delta - 90.0) / 90.0
            turn_ms = max(
                40,
                int(round(config.TURN_RIGHT_90_MS + extra * (config.TURN_180_MS - config.TURN_RIGHT_90_MS))),
            )
        else:
            turn_ms = max(40, int(round(delta / 90.0 * config.TURN_RIGHT_90_MS)))
        return ("right", turn_ms, config.TURN_PWM), delta

    def move_segment(self, segment, stop_event=None):
        with self._lock:
            self.stop()
            if self._closed or (stop_event and stop_event.is_set()):
                return False
            generation = self._generation
            turn_phase, delta = self._compute_turn_phase(segment)
            distance = float(segment.get("distance_m", config.DEMO_EDGE_METERS))
            forward_ms = config.compute_forward_ms(distance, real_distance=config.GPIO_REAL_DISTANCE)
            phases = [("forward", forward_ms, config.PWM_CRUISE)]
            if turn_phase:
                phases.insert(0, turn_phase)
            x, y = segment["from_xy"]
            tx, ty = segment["to_xy"]
            start_heading = float(self._state.get("heading", 0.0))
            target_heading = float(segment.get("heading", start_heading))
            self._state.update(current_node=segment["from"], target_node=segment["to"],
                               x=x, y=y, segment_progress=0.0)

        # Only the current command may change outputs or finish a route.
        try:
            for idx, (direction, ms, pwm) in enumerate(phases):
                elapsed = 0.0
                duration = ms / 1000
                last = time.monotonic()
                while True:
                    with self._lock:
                        if generation != self._generation or (stop_event and stop_event.is_set()):
                            return False
                        now = time.monotonic()
                        if self._state["motor_pwm"]:
                            elapsed += now - last
                        last = now
                        if elapsed >= duration:
                            self._off()
                            break
                        if not self._blocked() and not self._state["motor_pwm"]:
                            self._drive(direction, pwm)
                        ratio = min(1.0, elapsed / duration)
                        if direction in ("left", "right"):
                            self._state["heading"] = round((start_heading + delta * ratio) % 360.0, 1)
                        elif direction == "forward":
                            self._state.update(heading=target_heading,
                                               x=x + (tx - x) * ratio, y=y + (ty - y) * ratio,
                                               segment_progress=round(ratio, 3))
                    time.sleep(min(0.02, duration - elapsed))
                if idx == 0 and len(phases) > 1 and config.TURN_SETTLE_S > 0:
                    if stop_event and stop_event.wait(config.TURN_SETTLE_S):
                        return False
                    if not stop_event:
                        time.sleep(config.TURN_SETTLE_S)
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
