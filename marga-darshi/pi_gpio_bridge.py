"""Standalone Python 3.5+ Pi motor endpoint. Run over SSH, one process per session."""
from __future__ import print_function

import argparse
import queue
import sys
import threading
import time

PINS = (17, 27, 22, 23)
ENABLES = (12, 13)
BITS = {"forward": (1, 0, 1, 0), "backward": (0, 1, 0, 1),
        "left": (0, 1, 1, 0), "right": (1, 0, 0, 1)}
BRAKE_BITS = (1, 1, 1, 1)
WATCHDOG = 1.2
MAX_TURN_MS = 5000
MAX_BRAKE_MS = 300


class Motors(object):
    def __init__(self, gpio):
        self.gpio = gpio
        self.pwm = []
        self.claimed = []
        self.current = None
        if gpio is None:
            return
        gpio.setmode(gpio.BCM)
        try:
            for pin in ENABLES + PINS:
                gpio.setup(pin, gpio.OUT, initial=gpio.LOW)
                self.claimed.append(pin)
            for pin in ENABLES:
                channel = gpio.PWM(pin, 500)
                channel.start(0)
                self.pwm.append(channel)
        except BaseException:
            self.close()
            raise

    def stop(self):
        self.current = None
        for channel in self.pwm:
            channel.ChangeDutyCycle(0)
        for pin in PINS:
            if pin in self.claimed:
                self.gpio.output(pin, 0)

    def brake(self, duration_ms):
        """Apply L298N dynamic short-brake (IN1=IN2=IN3=IN4=HIGH, ENA=ENB=100%), then release."""
        brake_ms = max(0, min(MAX_BRAKE_MS, int(duration_ms)))
        self.current = None
        if brake_ms <= 0:
            self.stop()
            return
        try:
            if self.gpio:
                for channel in self.pwm:
                    channel.ChangeDutyCycle(0)
                for pin, value in zip(PINS, BRAKE_BITS):
                    if pin in self.claimed:
                        self.gpio.output(pin, value)
                for channel in self.pwm:
                    channel.ChangeDutyCycle(100.0)
            time.sleep(brake_ms / 1000.0)
        finally:
            self.stop()

    def run_timed_turn(self, direction, duty, duration_ms, brake_ms, inbox=None):
        """Execute a jitter-free timed pivot turn directly on the Pi with active braking."""
        if direction not in ("left", "right"):
            raise ValueError("Invalid turn direction")
        if not 1 <= duty <= 255:
            raise ValueError("Invalid turn PWM")
        dur_ms = max(1, min(MAX_TURN_MS, int(duration_ms)))
        brk_ms = max(0, min(MAX_BRAKE_MS, int(brake_ms)))
        aborted = False
        self.stop()
        try:
            if self.gpio:
                for pin, value in zip(PINS, BITS[direction]):
                    self.gpio.output(pin, value)
                for channel in self.pwm:
                    channel.ChangeDutyCycle(duty * 100.0 / 255)
            self.current = (direction, duty)
            deadline = time.monotonic() + (dur_ms / 1000.0)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    break
                if inbox is not None:
                    try:
                        pending = inbox.get(timeout=min(0.005, remaining))
                        # Any incoming command (stop/EOF) aborts the active turn immediately.
                        if not pending or pending.strip() == "stop":
                            aborted = True
                            break
                    except queue.Empty:
                        pass
                else:
                    time.sleep(min(0.005, remaining))
        finally:
            if brk_ms > 0:
                self.brake(brk_ms)
            else:
                self.stop()
        return not aborted

    def apply(self, line, inbox=None):
        if line == "stop":
            self.stop()
            return
        parts = line.split()
        if parts and parts[0] == "brake":
            if len(parts) not in (1, 2):
                raise ValueError("Invalid brake command")
            brake_ms = int(parts[1]) if len(parts) == 2 else 60
            self.brake(brake_ms)
            return
        if parts and parts[0] == "turn":
            if len(parts) not in (4, 5):
                raise ValueError("Invalid turn command")
            direction = parts[1]
            duty = int(parts[2])
            dur_ms = int(parts[3])
            brake_ms = int(parts[4]) if len(parts) == 5 else 60
            self.run_timed_turn(direction, duty, dur_ms, brake_ms, inbox=inbox)
            return
        if len(parts) != 2:
            raise ValueError("Invalid motor command")
        direction, raw = parts
        duty = int(raw)
        if direction not in BITS or not 1 <= duty <= 255:
            raise ValueError("Invalid motor command")
        if self.current == (direction, duty):
            return
        self.stop()
        if self.gpio:
            for pin, value in zip(PINS, BITS[direction]):
                self.gpio.output(pin, value)
            for channel in self.pwm:
                channel.ChangeDutyCycle(duty * 100.0 / 255)
        self.current = (direction, duty)

    def close(self):
        try:
            self.stop()
        finally:
            try:
                for channel in self.pwm:
                    channel.stop()
            finally:
                if self.claimed:
                    self.gpio.cleanup(self.claimed)


def serve(motors, inbox):
    try:
        while True:
            try:
                line = inbox.get(timeout=WATCHDOG if motors.current else None)
            except queue.Empty:
                # End the session so delayed traffic cannot restart the wheels.
                return
            if not line:
                return
            motors.apply(line.strip(), inbox=inbox)
            print("OK", flush=True)
    finally:
        motors.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    gpio = None
    if args.live:
        import RPi.GPIO as gpio

    inbox = queue.Queue(maxsize=1)

    def read_commands():
        while True:
            line = sys.stdin.readline(64)
            inbox.put(line)
            if not line:
                return

    threading.Thread(target=read_commands, daemon=True).start()
    motors = Motors(gpio)
    print("LIVE" if args.live else "DRY", flush=True)
    serve(motors, inbox)


if __name__ == "__main__":
    main()
