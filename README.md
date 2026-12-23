# Marga-Darshi

Autonomous JNNCE campus guide robot powered by Flask, Dijkstra routing, Kannada/English voice (Edge TTS + SpeechRecognition), and Adaption AI.

Motor control runs **directly from the Raspberry Pi 3B+ GPIO pins to an L298N motor driver** (no Arduino in between). You can run the app in three modes (`--driver`):

- **`sim`** (default): 2D software simulation on a laptop or Pi.
- **`gpio`**: Runs Flask, navigation, voice, and motor GPIO **directly on the Raspberry Pi** via `gpiozero`.
- **`ssh-gpio`**: Runs Flask, AI, and voice on a Windows/Linux laptop and streams motor commands over OpenSSH to `pi_gpio_bridge.py` on a Raspberry Pi (`RPi.GPIO`).

## Navigation Behavior

- **Drop-off hold**: After dropping off a visitor at any destination, the robot remains at that node (idle and ready) until it is pinged or dispatched to another location — it does not automatically return to Gate 2.
- **Exact 90° turns**: Bearings, turn instructions, route previews, and motor turns are snapped to perpendicular cardinal angles (`0°`, `±90°`, `180°`).

## Code Structure

```text
Margadarshi/
├── assets/maps/                 # Printable 6 ft x 6 ft JNNCE floor maps (JPG/SVG)
├── docs/
│   ├── COMMANDS.md              # Full command reference (Windows & Raspberry Pi)
│   ├── SETUP.md                 # Direct Pi & Laptop-SSH hardware setup
│   ├── JNNCE_REAL_GROUND_GUIDE.md
│   ├── Margadarshi-Pi3-Wiring.png / .pdf
│   └── archive/                 # Historical design docs (superseded)
└── marga-darshi/
    ├── app.py                   # Flask HTTPS/HTTP server, CLI, and REST/SSE APIs
    ├── main.py                  # MargaDarshiFSM orchestrator
    ├── config.py                # Central config & .env loader
    ├── GPIO.md                  # L298N wiring table & direct Pi GPIO guide
    ├── pi_gpio_bridge.py        # Standalone Pi motor bridge for ssh-gpio mode
    ├── pi_pin_check.py          # Offline voltmeter pin check script (disconnect L298N)
    ├── requirements.txt
    ├── .env.example
    ├── audio/                   # Edge-TTS cache generator, TTS & STT wrappers
    ├── core/                    # brain.py (3-tier AI), navigator.py, hotspot.py, geo.py
    ├── data/                    # campus_map.json, campus_facts.json, demand_log.json
    ├── hal/                     # base_driver.py, sim_driver.py, gpio_driver.py, ssh_gpio_driver.py
    ├── templates/               # index.html (operator/visitor UI), map_builder.html
    └── tests/                   # Unit & driver tests (test_margadarshi, test_gpio_driver, test_ssh_gpio)
```

## Quick Start in Simulation (Windows PowerShell)

Run from the repository root (`D:\Margadarshi`):

```powershell
Set-Location .\marga-darshi
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm --skip-audio-cache --no-ssl
```

Open `http://127.0.0.1:5000` (or `http://127.0.0.1:5000/map-builder`).

- For **live Adaption AI & Kannada voice**, copy `marga-darshi/.env.example` to `marga-darshi/.env`, set `ADAPTION_API_KEY`, and omit `--mock-llm --skip-audio-cache`.
- Use an isolated private network when driving hardware because control endpoints have no authentication.

## Run Directly on Raspberry Pi (`gpio`)

1. Wire the Raspberry Pi 3B+ directly to the L298N using [GPIO.md](marga-darshi/GPIO.md) with all power disconnected, and verify pins first with `pi_pin_check.py`.
2. On the Pi (`~/Margadarshi/marga-darshi`):

```sh
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py --driver gpio --mock-llm --skip-audio-cache --no-ssl
```

## Run from Laptop over SSH (`ssh-gpio`)

1. Follow [SETUP.md](docs/SETUP.md) for SSH setup (`--driver ssh-gpio` starts in **dry run**; add `--live-gpio` only when ready to spin motors).
2. Use [COMMANDS.md](docs/COMMANDS.md) for all test, calibration, HTTPS, and production launch commands.
3. Follow [JNNCE_REAL_GROUND_GUIDE.md](docs/JNNCE_REAL_GROUND_GUIDE.md) and [assets/maps](assets/maps) for the 6 ft × 6 ft floor layout.
