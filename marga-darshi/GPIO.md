# Direct Raspberry Pi 3B+ motor control

For laptop control, use [SSH setup](../docs/SETUP.md) and the wiring table below.
The direct installation instructions apply only to a modern Pi running Flask.
Simulation is still the default. Use a trusted isolated network as the manual
control endpoints do not authenticate users.

## Wiring with all power disconnected

[View wiring diagram](../docs/Margadarshi-Pi3-Wiring.png) | [Printable PDF](../docs/Margadarshi-Pi3-Wiring.pdf)

| L298N signal | BCM | Header pin |
| --- | --- | --- |
| ENA | 12 | 32 |
| IN1 | 17 | 11 |
| IN2 | 27 | 13 |
| IN3 | 22 | 15 |
| IN4 | 23 | 16 |
| ENB | 13 | 33 |
| GND | Ground | 6 |

Use a verified driver. Remove both enable caps, check the signal side of each
header and add a 10 kΩ pull-down from each enable signal to ground. Keep 5 V
away from GPIO. Use separate Pi and motor supplies with a common ground.
Set the regulator jumper according to the exact driver's voltage rating.
Wire the left motor to OUT1/2 and the right motor to OUT3/4.

## First run

From this directory, use a Raspberry Pi OS environment with access to the
system GPIO backend (for example a virtual environment with system site packages).
Install the app dependencies and run one server process.

```sh
python3 -m pip install -r requirements.txt
python3 app.py --driver gpio --mock-llm
```

Alternatively set DRIVER_MODE=gpio in .env. Keep motor power switched off
until startup completes. Raise the wheels and keep a physical motor cutoff
within reach. Test short forward pulses, stop and each turn before driving.
Manual commands expire after at most two seconds. A browser disconnect
does not cancel an autonomous route. Software timers cannot protect against
a frozen process or OS.

Distance sensors are absent. Alerts are injected by the app. Clearing both
alerts resumes a paused route, while manual motion needs a new command.
Position is an estimate from timed route progress. Manual driving does not
relocate the map marker. Re-establish the start position after moving by hand.

GPIO defaults to one demo metre per edge (2 s at PWM 175). Calibrate METER_MS
and TURN_*_MS in config.py before opting into map distances with --real-road.
Only use supervised routes in a clear area.

Run the GPIO tests with virtual pins from this directory.

```sh
python3 -m unittest discover -s tests -p test_gpio_driver.py
```
