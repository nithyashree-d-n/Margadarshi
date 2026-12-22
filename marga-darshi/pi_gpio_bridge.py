"""Standalone Python 3.5+ Pi motor endpoint. Run over SSH, one process per session."""
from __future__ import print_function

import argparse
import queue
import sys
import threading

PINS = (17, 27, 22, 23)
ENABLES = (12, 13)
BITS = {"forward": (1, 0, 1, 0), "backward": (0, 1, 0, 1),
        "left": (0, 1, 1, 0), "right": (1, 0, 0, 1)}
WATCHDOG = 1.2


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

    def apply(self, line):
        if line == "stop":
            self.stop()
            return
        direction, raw = line.split()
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
            motors.apply(line.strip())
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
