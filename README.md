# Marga-Darshi

The Windows laptop runs the JNNCE campus map, Flask UI, navigation, voice
and Adaption AI. One SSH session sends motor commands to a Raspberry Pi 3
running pi_gpio_bridge.py. The Pi drives the L298N through GPIO.

## Start in simulation

Use Python 3.11 or 3.12 in PowerShell from the repository root.

~~~powershell
Set-Location .\marga-darshi
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm --skip-audio-cache --no-ssl
~~~

Open http://127.0.0.1:5000. Keep API keys in marga-darshi/.env on the laptop.
Use an isolated network because the control endpoints have no authentication.

## Run with the robot

1. Check the [wiring table](marga-darshi/GPIO.md) with power disconnected.
2. Follow [SSH setup](docs/SETUP.md). The ssh-gpio driver starts in dry mode.
   Only --live-gpio activates SSH motor output. The separate gpio driver runs
   directly on a modern Pi and operates physical pins immediately.
3. Use the [command reference](docs/COMMANDS.md) for tests and startup.
4. Check the [floor layout](docs/JNNCE_REAL_GROUND_GUIDE.md) and
   [printable maps](assets/maps). The app reads marga-darshi/data/campus_map.json.

The [original plans](docs/archive) describe earlier hardware and software.
Use the current setup guide for wiring and operation.
