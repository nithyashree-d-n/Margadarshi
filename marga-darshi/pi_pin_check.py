"""Offline header test for Python 3.5+. Disconnect the L298N before running."""
import sys
import time

# BCM, header, intended L298N signal
PINS = [(12, 32, "ENA"), (13, 33, "ENB"), (17, 11, "IN1"),
        (27, 13, "IN2"), (22, 15, "IN3"), (23, 16, "IN4")]


def main():
    try:
        import RPi.GPIO as gpio
    except ImportError:
        sys.exit("RPi.GPIO is missing. No pins changed. Use the modern OS setup.")
    print("Python {} / RPi.GPIO {}".format(sys.version.split()[0], gpio.VERSION))
    print("Unplug ALL motor driver connections before starting. Use a DC voltmeter only.")
    print("Black probe to GND (pin 6). Check the announced physical pin with red.")
    if input("Type DISCONNECTED to test outputs: ") != "DISCONNECTED":
        return
    claimed = []
    gpio.setmode(gpio.BCM)
    try:
        for pin, physical, name in PINS:
            gpio.setup(pin, gpio.OUT, initial=gpio.LOW)
            claimed.append(pin)
        for pin, physical, name in PINS:
            input("Pin {} / GPIO{} / {}. Press Enter for 3.3 V for 5 seconds. ".format(
                physical, pin, name))
            gpio.output(pin, gpio.HIGH)
            time.sleep(5)
            gpio.output(pin, gpio.LOW)
            print("Back to 0 V. Verify on the meter.")
    finally:
        if claimed:
            gpio.cleanup(claimed)


if __name__ == "__main__":
    main()
