# Margadarshi over SSH with Raspbian Stretch

The laptop runs Flask and navigation. The Pi only needs SSH, Python 3.5 and,
for live outputs, RPi.GPIO. Keep the motor supply disconnected for the dry run.
Use an isolated private network. Stretch is obsolete. Do not expose it to the internet.

## On the Pi

Run these in the existing terminal. Note the Wi-Fi IP from the first command.

```sh
hostname -I
python3 -c "import RPi.GPIO as GPIO; print(GPIO.VERSION)"
```

If RPi.GPIO is missing, dry run still works. Do not enable live mode yet.

## Windows PowerShell in the marga-darshi folder containing app.py

Use Python 3.11 or 3.12 and Windows OpenSSH. Enter your actual Pi IP when prompted.
Use the Pi account password when SSH prompts for it. Confirm the host fingerprint
against the Pi on first connection. The transfer places one script in the home
directory of the pi account. The existing marga-darshi folder stays untouched.

```powershell
$PiIP = Read-Host "Pi IP address"
scp .\pi_gpio_bridge.py "pi@${PiIP}:pi_gpio_bridge.py"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --mock-llm --skip-audio-cache --no-ssl
```

Open http://127.0.0.1:5000 on the laptop. Test the manual buttons. The console
should say DRY RUN. No pins are claimed in this mode. The app automatically starts
the bridge. Ctrl+C ends the session. If SSH fails, first test ssh pi@IP in PowerShell.
If you lack permission to start the bridge, check the pi user's GPIO access.
Do not replace system Python or install the Flask requirements on the Pi.

## Live mode

Only use a verified L298N with working enable connections. Follow [GPIO.md](../marga-darshi/GPIO.md) for
wiring only. The direct Pi app installation in that document is for modern OS
versions and does not apply to Stretch. Keep a physical power switch nearby.
Disconnect power before wiring. Keep the wheels off the ground. Leave motor
power off until the bridge reports LIVE. In the same PowerShell window run:

```powershell
.\.venv\Scripts\python.exe app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --mock-llm --skip-audio-cache --no-ssl --live-gpio
```

Test a brief manual pulse and stop. Each manual command is limited to 2 seconds.
If commands stop reaching the Pi while moving for 0.5 s, the bridge stops and exits.
Restart the laptop app after a lost connection. A browser disconnect alone does
not cancel an autonomous route. Physical cutoffs are essential if the OS hangs.
Obstacle and visitor alerts are simulated. Route timing needs physical calibration.

## Optional Android UI

The default SSH mode listens on the laptop only. On a private isolated hotspot
set $env:HOST to the laptop Wi-Fi IPv4 address in PowerShell before launch.
Omit --no-ssl and visit https://LAPTOP_IP:5000 from the phone. The server uses
a temporary certificate. Only allow trusted devices because the app does not
authenticate remote users. Remove the HOST override to return to local mode.
For voice, omit --skip-audio-cache and allow internet access on the laptop.
For live AI, configure ADAPTION_API_KEY on the laptop and omit --mock-llm. Never put credentials in the Pi script.
