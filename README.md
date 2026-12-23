# Marga-Darshi

**Autonomous Bilingual Campus Guide Robot for JNNCE Shivamogga**

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-REST%20%2B%20SSE-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![Raspberry Pi](https://img.shields.io/badge/Hardware-Raspberry%20Pi%203B%2B%20%2B%20L298N-C51A4A?logo=raspberrypi&logoColor=white)](marga-darshi/GPIO.md)
[![Tests](https://img.shields.io/badge/Tests-39%20Passing-2EA043)](#testing)

Marga-Darshi is an autonomous campus guide robot built with **Flask**, **orientation-aware Dijkstra pathfinding**, **Kannada + English voice interaction** (Edge-TTS & Google SpeechRecognition), and a **3-tier AI NLU pipeline** powered by Adaption AI. It drives an **L298N H-bridge directly from Raspberry Pi 3B+ GPIO pins** (no Arduino required) and ships with a live 2D digital twin, mobile HTTPS interface, and remote manual override.

---

## Key Features

- **3 Deployment Modes (`--driver`)**
  - **`sim`** (default): Real-time 2D software digital twin on any laptop or Pi.
  - **`gpio`**: Runs Flask, navigation, voice, and motor GPIO **directly on the Raspberry Pi** via `gpiozero`.
  - **`ssh-gpio`**: Runs Flask, AI, and voice on a laptop while streaming motor commands over OpenSSH to `pi_gpio_bridge.py` (`RPi.GPIO`) with a **1.2 s watchdog** and automatic session reconnect.
- **38-Node Orthogonal Campus Graph (`300 cm × 300 cm`)**
  - Models **4 entry gates, 10 road junctions, and 24 JNNCE landmarks** with real road-centerline geometry and `30 cm` lanes.
  - Internal navigation stays **off Savalanga main road** (gates are used strictly as endpoints).
  - Headings and turns are strictly quantized to exact perpendicular cardinal angles (`0°`, `±90°`, `180°`).
- **Smart Routing & Autonomous Behavior**
  - **No-U-turn forward Dijkstra**: Searches over `(node_id, heading_deg)` to avoid unnecessary 180° turns during visitor escorts and pings.
  - **Drop-off hold**: After arriving at a destination, the robot remains `IDLE` at that node until called elsewhere — no wasteful auto-return to Gate 2.
  - **Reverse backstep reset**: Calling `/api/reset` physically drives the robot back to Gate 2 in reverse along the shortest path and aligns it to face into campus (`270° W`).
  - **Active L298N short-braking**: Crisp corners on hardware using calibrated timed turns (`TURN_PWM = 190`, `TURN_BRAKE_MS = 60`).
- **3-Tier AI Engine & Privacy Guardrail**
  - **Tier 0 (Local fast-path, 0 tokens)**: Instant keyword/regex NLU for campus blocks, FAQs, escort confirmations, and **PII/safety blocking** (phone numbers, USN, Aadhaar, email, OTP, unsafe terms).
  - **Tier 1 (In-memory cache, 0 tokens)**: Caches previous LLM resolutions per `(query, current_node, awaiting_confirm)`.
  - **Tier 2 (Adaption AI with offline fallback)**: Structured JSON NLU via `deepseek-v4-flash` / `gemma-4-26b-a4b-it`, gracefully falling back to deterministic responses if offline or in `--mock-llm` mode.
- **Bilingual Kannada & English Voice**
  - Dynamic Kannada TTS via `edge-tts` (`kn-IN-SapnaNeural`) with static pre-cached phrases and temp-file cleanup.
  - Browser microphone STT (`kn-IN`) via `ffmpeg` (`imageio-ffmpeg` fallback) and `SpeechRecognition`.
- **Explainable Hotspot Advisory & Live Mobile UI**
  - Demand-aware scoring: `Score(n) = BasePriority + TimeBoost + (2 × RecentRequests) − (0.5 × DistanceMeters)`.
  - Real-time SSE telemetry (`/api/stream`), live phone GPS tracking with accuracy-weighted EMA smoothing, route preview, obstacle / visitor-far pause controls, and manual D-pad override.

---

## System Architecture

```mermaid
flowchart LR
    UI["Mobile / Desktop Browser<br/>(HTTPS, Mic, GPS, 2D Map, D-Pad)"] <-->|REST + SSE| API["Flask Server<br/>(app.py)"]
    API --> FSM["MargaDarshiFSM<br/>(main.py)"]
    FSM --> BRAIN["3-Tier AI Brain<br/>(core/brain.py)"]
    FSM --> NAV["Dijkstra Navigator<br/>(core/navigator.py)"]
    FSM --> HOT["Hotspot Engine<br/>(core/hotspot.py)"]
    FSM --> AUDIO["Kannada TTS / STT<br/>(audio/)"]
    FSM --> HAL{"HAL RobotDriver<br/>(hal/)"}
    HAL -->|"--driver sim"| SIM["SimRobotDriver<br/>2D Digital Twin"]
    HAL -->|"--driver gpio"| GPIO["GpioRobotDriver<br/>gpiozero on Pi 3B+"]
    HAL -->|"--driver ssh-gpio"| SSH["SshGpioDriver<br/>OpenSSH + Watchdog"]
    SSH --> BRIDGE["pi_gpio_bridge.py<br/>RPi.GPIO on Pi 3B+"]
    GPIO --> L298N["L298N Motor Driver<br/>(2x DC Motors)"]
    BRIDGE --> L298N
```

---

## Hardware Wiring (Raspberry Pi 3B+ → L298N)

![Marga-Darshi Raspberry Pi 3B+ to L298N Wiring Diagram](docs/Margadarshi-Pi3-Wiring.png)

| L298N Signal | BCM GPIO | Physical Pin | Role |
| --- | --- | --- | --- |
| `ENA` | `12` | `32` | Left motor PWM enable |
| `IN1` | `17` | `11` | Left motor direction A |
| `IN2` | `27` | `13` | Left motor direction B |
| `IN3` | `22` | `15` | Right motor direction A |
| `IN4` | `23` | `16` | Right motor direction B |
| `ENB` | `13` | `33` | Right motor PWM enable |
| `GND` | Ground | `6` | Common ground (Pi + L298N + Battery) |

> [!WARNING]
> Always remove both `ENA`/`ENB` jumpers, add `10 kΩ` pull-down resistors to `GND` on `ENA`/`ENB`, keep `5 V` away from Pi GPIO pins, and verify outputs with `pi_pin_check.py` before connecting the L298N. Full safety checklist: [GPIO.md](marga-darshi/GPIO.md).

---

## Repository Structure

```text
Margadarshi/
├── assets/maps/                 # Printable floor maps (JPG & SVG)
├── docs/
│   ├── COMMANDS.md              # Step-by-step command reference (Windows & Pi)
│   ├── SETUP.md                 # Direct Pi & Laptop-SSH hardware setup
│   ├── JNNCE_REAL_GROUND_GUIDE.md
│   ├── Margadarshi-Pi3-Wiring.png / .pdf
│   └── archive/                 # Historical design docs (superseded)
└── marga-darshi/
    ├── app.py                   # Flask HTTPS/HTTP server, CLI & REST/SSE APIs
    ├── main.py                  # MargaDarshiFSM thread-safe orchestrator
    ├── config.py                # Central config, calibration & .env loader
    ├── GPIO.md                  # L298N wiring table & direct Pi GPIO guide
    ├── pi_gpio_bridge.py        # Standalone Pi motor bridge (Python 3.5+ / RPi.GPIO)
    ├── pi_pin_check.py          # Offline voltmeter pin check script
    ├── requirements.txt
    ├── .env.example
    ├── audio/                   # Edge-TTS cache generator, TTS & STT wrappers
    ├── core/                    # brain.py, navigator.py, hotspot.py, geo.py
    ├── data/                    # campus_map.json (38 nodes), campus_facts.json, demand_log.json
    ├── hal/                     # base_driver.py, sim_driver.py, gpio_driver.py, ssh_gpio_driver.py
    ├── templates/index.html     # Single-page operator & visitor web UI
    └── tests/                   # 39 unit & integration tests (no hardware required)
```

---

## Quick Start

### 1. Simulation Mode (Windows PowerShell)

```powershell
cd Margadarshi\marga-darshi
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --driver sim --mock-llm --skip-audio-cache --no-ssl
```

Open `http://127.0.0.1:5000`.

- For **live Adaption AI & Kannada voice**, copy `.env.example` to `.env`, set `ADAPTION_API_KEY`, and omit `--mock-llm --skip-audio-cache`.
- For **mobile phone mic & GPS**, omit `--no-ssl` and open `https://<LAPTOP_IP>:5000` (accept the local self-signed certificate).

### 2. Direct on Raspberry Pi (`--driver gpio`)

```sh
cd ~/Margadarshi/marga-darshi
python3 pi_pin_check.py   # Offline DC voltmeter check with L298N unplugged
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py --driver gpio --mock-llm --skip-audio-cache --no-ssl
```

### 3. Laptop + Raspberry Pi over SSH (`--driver ssh-gpio`)

```powershell
$PiIP = "<PI_IP>"
scp .\pi_gpio_bridge.py "pi@${PiIP}:pi_gpio_bridge.py"
# Dry run first (motor pins stay off)
.\.venv\Scripts\python.exe app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --mock-llm --skip-audio-cache --no-ssl
# Add --live-gpio only when wheels are raised and a cutoff switch is ready
```

> [!CAUTION]
> Control endpoints have no user authentication. Always operate hardware on a trusted, isolated local network / mobile hotspot.

---

## REST & SSE API Summary

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | Operator & visitor web UI |
| `GET` | `/api/map` | Campus nodes, edges, and prototype dimensions |
| `GET` | `/api/route?from=&to=&heading=&motion=` | Preview orthogonal shortest route (forward or backward) |
| `POST` | `/api/map/save` | Save updated nodes/edges and hot-reload navigator |
| `GET` | `/api/state` | Current FSM, pose, telemetry, GPS, and caption snapshot |
| `GET` | `/api/stream` | Server-Sent Events (SSE) live state stream |
| `POST` | `/api/talk` | Voice (`audio` upload) or text query through 3-tier AI |
| `POST` | `/api/ping` | Summon robot to a node (`node_id` or `use_gps: true`) |
| `POST` | `/api/manual` | Manual remote override (`forward`, `backward`, `left`, `right`, `stop`) |
| `POST` | `/api/gps` | Ingest browser GPS fix with EMA smoothing |
| `POST` | `/api/sim/obstacle` | Toggle front obstacle halt alert |
| `POST` | `/api/sim/user_far` | Toggle rear visitor-far pause alert |
| `POST` | `/api/reset` | Physically backstep-return to Gate 2 and face into campus |
| `POST` | `/api/stop` | Immediately halt in place |

---

## Testing

All **39 unit & integration tests** run safely without physical hardware (using `gpiozero`'s `MockFactory` and subprocess dry-run bridges):

```powershell
cd marga-darshi
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Coverage includes:
- All-pairs (`38 × 37`) inside-campus orthogonal routing & no-U-turn guarantees
- Exact `90°` turn quantization and active L298N short-brake timing
- Drop-off hold, consecutive trips, and reverse backstep reset return
- 3-tier AI local fast-path, privacy guardrail, and hotspot scoring
- Direct `gpiozero` virtual-pin tests & SSH bridge watchdog / auto-reconnect tests

---

## Documentation

| Document | Description |
| --- | --- |
| [docs/COMMANDS.md](docs/COMMANDS.md) | Copy-paste command reference for Windows & Raspberry Pi |
| [docs/SETUP.md](docs/SETUP.md) | Direct Pi (`gpio`) and Laptop-SSH (`ssh-gpio`) setup guide |
| [marga-darshi/GPIO.md](marga-darshi/GPIO.md) | L298N wiring, pull-down safety checklist & calibration |
| [docs/JNNCE_REAL_GROUND_GUIDE.md](docs/JNNCE_REAL_GROUND_GUIDE.md) | Physical floor grid layout & `--distance-scale` guide |
| [docs/archive/](docs/archive/README.md) | Historical design plans (archived for reference) |

---

## Future Roadmap

- Physical front/rear ultrasonic sensors (HC-SR04) for closed-loop obstacle and visitor pacing
- Wheel encoders / IMU feedback for closed-loop odometry and heading hold
- Authentication layer for operator endpoints on shared campus networks
- Expanded Kannada voice phrase cache matching all 24 campus landmarks

---

## Built For

Jawaharlal Nehru New College of Engineering (**JNNCE**), Navule, Shivamogga.
