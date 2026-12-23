# Hardware & Software Setup Guide

Marga-Darshi connects the **Raspberry Pi 3B+ directly to the L298N motor driver** (no Arduino in between). Choose one of two hardware deployment options depending on your Raspberry Pi OS:

- **Option A — Direct on Raspberry Pi (`--driver gpio`)**: Recommended for modern Raspberry Pi OS (Bullseye / Bookworm, Python 3.9+). Flask, AI, voice, and motor GPIO all run directly on the Pi.
- **Option B — Laptop + Pi over SSH (`--driver ssh-gpio`)**: Useful if your Pi runs an older OS (e.g. Raspbian Stretch, Python 3.5+) or you want AI/TTS/UI on a Windows laptop while streaming motor commands to `pi_gpio_bridge.py` over OpenSSH.

Always use an **isolated private network** (e.g. dedicated mobile hotspot) because the web control endpoints have no user authentication.

---

## Step 1: Wire Pi 3B+ Directly to L298N & Verify Pins

1. Disconnect all power and follow the wiring table and safety checklist in [GPIO.md](../marga-darshi/GPIO.md).
2. Before plugging in the L298N, verify the 6 GPIO outputs (`12, 13, 17, 27, 22, 23`) with a voltmeter on the Pi:

```sh
cd ~/Margadarshi/marga-darshi
python3 pi_pin_check.py
```

---

## Option A: Direct Execution on Raspberry Pi (`--driver gpio`)

1. Create a virtual environment with system site-packages (so `gpiozero` sees the system GPIO backend) and install dependencies:

```sh
cd ~/Margadarshi/marga-darshi
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
```

2. (Optional) Configure `.env` for live AI:

```sh
cp .env.example .env
# Edit .env and set ADAPTION_API_KEY=your_key_here
```

3. Start the server directly on the Pi (keep wheels raised for first test):

```sh
# Offline / mock test
.venv/bin/python app.py --driver gpio --mock-llm --skip-audio-cache --no-ssl

# Full live mode (Adaption AI + Kannada TTS + HTTPS for phone mic)
.venv/bin/python app.py --driver gpio
```

See [GPIO.md](../marga-darshi/GPIO.md) for calibration (`METER_MS`, `TURN_*_MS`) and `--real-road`.

---

## Option B: Windows Laptop + Pi over SSH (`--driver ssh-gpio`)

The laptop runs Flask, navigation, voice, and AI. The Pi only needs SSH, Python 3.5+, and `RPi.GPIO` (for `--live-gpio`).

### 1. On the Raspberry Pi

Find the Pi's Wi-Fi IP and verify `RPi.GPIO`:

```sh
hostname -I
python3 -c "import RPi.GPIO as GPIO; print(GPIO.VERSION)"
```

*(If `RPi.GPIO` is missing, dry-run mode still works. Do not install Flask requirements on the Pi in this mode.)*

### 2. On the Windows Laptop (PowerShell)

Run from `marga-darshi/` inside your cloned repository:

```powershell
Set-Location .\marga-darshi
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

$PiIP = Read-Host "Pi IP address"
scp .\pi_gpio_bridge.py "pi@${PiIP}:pi_gpio_bridge.py"
```

Start in **dry run** first (motor outputs stay disabled, console prints `Pi GPIO: DRY RUN`):

```powershell
.\.venv\Scripts\python.exe app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --mock-llm --skip-audio-cache --no-ssl
```

Open `http://127.0.0.1:5000` and test the manual buttons.

### 3. Enable Live Motors over SSH (`--live-gpio`)

Keep motor power off until the console prints `Pi GPIO: LIVE`. Raise the wheels and keep a physical cutoff switch within reach:

```powershell
.\.venv\Scripts\python.exe app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --mock-llm --skip-audio-cache --no-ssl --live-gpio
```

- Manual commands are capped at **2 seconds** (`2000 ms`).
- If the SSH heartbeat stops for **1.2 s** (`WATCHDOG = 1.2`) while moving, `pi_gpio_bridge.py` halts the motors and exits. The laptop driver (`SshGpioDriver`) will automatically attempt to reconnect on the next command, or you can restart the app.

---

## Step 3: Live AI, Kannada Voice & Phone UI (HTTPS)

1. **Live Adaption AI**: Copy `marga-darshi/.env.example` to `marga-darshi/.env`, set `ADAPTION_API_KEY`, and omit `--mock-llm`. Never copy `.env` onto a shared/public Pi.
2. **Kannada Voice (Edge-TTS)**: Allow internet access on first run and omit `--skip-audio-cache` (or pre-warm with `generate_cache.py`).
3. **Phone / Tablet Browser Access**:
   - In `sim` or `gpio` mode, the server binds to `0.0.0.0:5000` by default.
   - In `ssh-gpio` mode, it binds to `127.0.0.1` by default; to allow a phone on your private hotspot, set `$env:HOST = "<LAPTOP_WIFI_IP>"` in PowerShell before launching.
   - Omit `--no-ssl` so Flask serves adhoc HTTPS (`https://<HOST_IP>:5000`), which browsers require for microphone (`Talk`) and GPS access.
