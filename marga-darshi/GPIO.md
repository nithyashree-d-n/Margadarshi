# Direct Raspberry Pi 3B+ Motor Control (No Arduino)

Marga-Darshi drives the **L298N H-bridge directly from Raspberry Pi 3B+ GPIO pins** (BCM numbering) using `gpiozero` (`--driver gpio`) when running directly on the Pi, or `RPi.GPIO` (`pi_gpio_bridge.py`) when controlled from a laptop (`--driver ssh-gpio`).

Simulation (`--driver sim`) remains the default if no driver is specified. Always run on a trusted, isolated network because the web control endpoints do not authenticate users.

## 1. Wiring (Disconnect All Power First)

[View wiring diagram](../docs/Margadarshi-Pi3-Wiring.png) | [Printable PDF](../docs/Margadarshi-Pi3-Wiring.pdf)

| L298N signal | BCM GPIO | Physical header pin | Role |
| --- | --- | --- | --- |
| `ENA` | 12 | 32 | Left motor PWM enable |
| `IN1` | 17 | 11 | Left motor direction A |
| `IN2` | 27 | 13 | Left motor direction B |
| `IN3` | 22 | 15 | Right motor direction A |
| `IN4` | 23 | 16 | Right motor direction B |
| `ENB` | 13 | 33 | Right motor PWM enable |
| `GND` | Ground | 6 | Common ground (Pi + L298N + Battery) |

### Electrical Safety Checklist

- Remove **both** `ENA` and `ENB` jumpers on the L298N so PWM pins 12 and 13 control speed.
- Add a `10 kΩ` pull-down resistor from `ENA` to `GND` and from `ENB` to `GND` so motors stay off during Pi boot.
- Keep 5 V away from Raspberry Pi GPIO pins (Pi logic is 3.3 V).
- Use separate power supplies for the Pi (5 V power bank) and motors (battery pack) with a **common ground** (`GND` pin 6).
- Check the L298N onboard 5 V regulator jumper against your motor battery voltage rating.
- Wire the left motor to `OUT1`/`OUT2` and the right motor to `OUT3`/`OUT4`.

## 2. Offline Pin Verification (L298N Unplugged)

Before connecting the L298N, verify each GPIO pin with a DC voltmeter using `pi_pin_check.py`:

```sh
cd ~/Margadarshi/marga-darshi
python3 pi_pin_check.py
```

Type `DISCONNECTED` when prompted, then probe each announced header pin against pin 6 (`GND`) to confirm `3.3 V` high and `0 V` back to low.

## 3. Direct On-Pi Installation & First Run

On a modern Raspberry Pi OS (Bookworm/Bullseye), create a virtual environment with `--system-site-packages` so `gpiozero` can access the system GPIO backend (`lgpio` / `RPi.GPIO`):

```sh
cd ~/Margadarshi/marga-darshi
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` if you want to set defaults (`DRIVER_MODE=gpio`, `ADAPTION_API_KEY=...`, etc.):

```sh
cp .env.example .env
```

### Run Offline / Mock Test (No Internet or API Key Needed)

```sh
.venv/bin/python app.py --driver gpio --mock-llm --skip-audio-cache --no-ssl
```

### Run Full System (Live Adaption AI + Kannada Voice + HTTPS for Phone Mic)

```sh
.venv/bin/python app.py --driver gpio
```

- Open `http://<PI_IP>:5000` (with `--no-ssl`) or `https://<PI_IP>:5000` (with HTTPS for browser microphone access).
- To use a custom port: add `--port 5005`.

## 4. Safety & Operating Behavior

- Keep motor power switched **off** until startup completes and the server reports listening.
- Raise the wheels off the ground for your first test and keep a physical motor cutoff switch within reach.
- Test short manual pulses (`forward`, `stop`, `left`, `right`, `backward`) from the UI before running an autonomous route.
- Manual commands auto-expire after at most **2 seconds** (`2000 ms`).
- A browser disconnect does **not** cancel an active autonomous route; press **Stop/Reset** in the UI or `Ctrl+C` in the terminal.
- Physical ultrasonic sensors are not wired in `gpio` mode; obstacle and visitor-far alerts are injected via the UI (`/api/sim/obstacle`, `/api/sim/user_far`). Clearing both alerts resumes a paused route.
- Position is estimated from timed open-loop progress (`METER_MS`, `TURN_LEFT_90_MS`, `TURN_RIGHT_90_MS`, `TURN_180_MS` in `config.py`).
- Autonomous turns are strictly quantized to exact perpendicular increments (`0°`, `±90°`, `180°`) and headings snap to cardinal directions (`0°`, `90°`, `180°`, `270°`) to avoid diagonal drift.

## 5. Calibration & Distance Modes

By default, `gpio` and `ssh-gpio` modes use **real `campus_map.json` edge distances** (`GPIO_REAL_DISTANCE = True`, `USE_REAL_DISTANCE = True`, `DISTANCE_SCALE = 1.0`):

- `METER_MS = 2000` (2 s per meter at `PWM_CRUISE = 175`)
- `TURN_PWM = 190`, `TURN_BRAKE_MS = 60` (active L298N short-brake for crisp 90° corners)
- `TURN_LEFT_90_MS = 550`, `TURN_RIGHT_90_MS = 550`, `TURN_180_MS = 1100`

You can scale real-road distances explicitly or override the starting pose via CLI:

```sh
.venv/bin/python app.py --driver gpio --real-road --distance-scale 1.0 --start-node gate_2 --start-heading 270 --no-ssl
```

To fall back to fixed `1.0 m` demo edges (`DEMO_EDGE_METERS = 1.0`), set `GPIO_REAL_DISTANCE=false` and `USE_REAL_DISTANCE=false` in `.env`.

## 6. Run Virtual-Pin GPIO Tests

Run unit tests safely on any machine (using `gpiozero` mock pins, no physical hardware touched):

```sh
.venv/bin/python -m unittest discover -s tests -p "test_gpio_driver.py"
```
