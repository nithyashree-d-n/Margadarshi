# 02 — Software Implementation Plan: Marga-Darshi

> **Target Runtime:** Raspberry Pi (Python 3.10+) connected to **Arduino via USB Serial (`115200` baud)** and to **Personal Android Phone via Flask HTTPS (`5000`)**.  
> **Design Goal:** Combine real physical motor control (`hal/arduino_driver.py`) with the Phone Chrome HTTPS mic/speaker/UI bridge and a 3-Tier Zero-Token-Runout AI core.

---

## 1. Software Architecture (Pi + Phone Web Bridge + Arduino)

```text
[Personal Android Phone — Chrome HTTPS (`https://<pi-ip>:5000`)]
   • Mic Input (`MediaRecorder` WebM) ──POST /api/talk──► [Raspberry Pi]
   • Speaker Output (`<audio autoplay>`) ◄──MP3 Stream──── [Raspberry Pi]
   • Live JNNCE 2D Map + Face + Sim Obstacle/Pacing Buttons
       │
       ▼
┌───────────────────────────────────────────────────────────┐
│ LAYER 1: KANNADA INPUT (audio/stt_wrapper.py)             │
│ • `ffmpeg` WebM->16kHz WAV + Google STT (`kn-IN`)         │
└──────────────────────────────┬────────────────────────────┘
                               │
                               ▼
┌───────────────────────────────────────────────────────────┐
│ LAYER 2: ZERO-TOKEN CORE & JNNCE NAV (core/)              │
│ • `brain.py`: Tier 0 Local Fast-Path (0 tokens, ~80% turns│
│   -> Tier 1 Cache -> Tier 2 Adaption AI (max 120 tok, 4s) │
│ • `navigator.py`: Weighted Dijkstra over JNNCE map        │
│ • `hotspot.py`: Post-dropoff demand scoring               │
└──────────────────────────────┬────────────────────────────┘
                               │
                               ▼
┌───────────────────────────────────────────────────────────┐
│ LAYER 3: KANNADA OUTPUT + HAL (audio/ & hal/)             │
│ • `edge-tts` (`kn-IN-SapnaNeural`) + Pre-cached MP3s      │
│ • `hal/arduino_driver.py`: Sends `F/L/R/S/PAUSE/RESUME`   │
│   over `pyserial` (`115200` baud) to Arduino              │
│ • `hal/sim_driver.py`: `--mock-serial` for desk testing   │
└───────────────────────────────────────────────────────────┘
```

---

## 2. Repository Structure (`~/marga-darshi` on Pi)

```text
marga-darshi/
├── app.py                   # Flask HTTPS server (`ssl_context="adhoc"`) + REST API
├── main.py                  # Thread-safe FSM + Physical Escort/Reposition Runner
├── config.py                # METER_MS, TURN_LEFT_90_MS, TURN_RIGHT_90_MS, PWM, timeouts
├── requirements.txt         # flask, pyopenssl, pyserial, adaption, edge-tts, SpeechRecognition, python-dotenv
├── templates/
│   └── index.html           # Phone/Laptop UI: Talk button, Face, JNNCE 2D Map, Obstacle/Far triggers
├── data/
│   ├── campus_map.json      # JNNCE 6 nodes (x,y, aliases, base_priority, peak_hours) + weighted edges
│   ├── campus_facts.json    # Safe 1-sentence JNNCE block facts
│   └── demand_log.json      # Persistent request counter
├── audio/
│   ├── cache/               # Pre-generated MP3s (greeting, thinking, obstacle, follow_me, wait_check, arrived, unsafe)
│   ├── generate_cache.py    # One-time MP3 generator
│   ├── stt_wrapper.py       # ffmpeg WebM->WAV + Google STT (kn-IN)
│   └── tts_wrapper.py       # edge-tts wrapper + temp file auto-cleanup (>5 min)
├── core/
│   ├── brain.py             # 3-Tier Zero-Token-Runout Engine + Privacy Guardrail
│   ├── navigator.py         # Weighted Dijkstra + verbal turns + motor command segments
│   └── hotspot.py           # Demand scoring + explainable breakdown
└── hal/
    ├── base_driver.py       # Abstract interface (move_forward, turn, pause, resume, stop)
    ├── arduino_driver.py    # Real pyserial driver talking to Arduino Uno/Nano
    └── sim_driver.py        # Virtual driver (--mock-serial) for testing without Arduino
```

---

## 3. Core Module Specifications

### A. `core/brain.py` (3-Tier Zero-Token-Runout Engine)
- **Tier 0 (0 Tokens, `< 5 ms`):** Local regex/keyword matcher for JNNCE nodes (`main_gate`, `admin_block`, `library`, `cse_block`, `ece_block`, `auditorium`), confirmations (`yes`, `hogi`, `karkond`, `no`, `beda`), and PII/unsafe blocks. Handles ~80% of demo turns with zero API calls.
- **Tier 1 (0 Tokens):** In-memory cache of normalized queries.
- **Tier 2 (Adaption AI):** Only for ambiguous/open queries (`max_tokens=120`, `timeout=4.0s`, `--mock-llm` dev flag). Returns strict JSON with both `english_reply` and `kannada_reply`.

### B. `core/navigator.py` (Weighted Dijkstra for JNNCE)
- Solves shortest `distance_m` path across `campus_map.json`.
- Converts each edge into:
  1. **Verbal Directions** using real JNNCE `distance_m` (e.g., *"60 meters straight to Administrative Block"*).
  2. **Scaled Motor Commands** for the demo room using `DEMO_SCALE` (e.g., `1.0 meter` on demo floor per edge, `ms = demo_m * config.METER_MS`) so the robot fits comfortably inside the judging area!

### C. `hal/arduino_driver.py` (Serial Bridge)
- Auto-detects `/dev/ttyACM0` or `/dev/ttyUSB0` at `115200` baud; sleeps `2.0s` on connect for Arduino boot reset.
- Background reader thread listens for `READY`, `DONE` and pushes them to a `queue.Queue`.
- Sends `PAUSE\n` / `RESUME\n` immediately when `/api/sim/obstacle` or `/api/sim/user_far` is toggled on the phone/laptop UI.
- `try ... finally` in `main.py` guarantees `S\n` (emergency stop) is sent on `Ctrl+C` or exit.

---

## 4. Flask HTTPS Endpoints (`app.py`)

| Endpoint | Method | Purpose |
| :--- | :---: | :--- |
| `/` | `GET` | Serves `templates/index.html` (Phone Mic/Speaker + JNNCE 2D Map + Sim Triggers) |
| `/api/talk` | `POST` | Receives phone audio blob (or text chip), runs STT $\rightarrow$ `brain.py` $\rightarrow$ TTS, triggers FSM |
| `/api/state` | `GET` | Polled every `500 ms` for live state, current node, 2D progress, hotspot scores, and alert MP3 |
| `/api/sim/obstacle` | `POST` | Sends `PAUSE` / `RESUME` to Arduino + plays `obstacle.mp3` |
| `/api/sim/user_far` | `POST` | Sends `PAUSE` / `RESUME` to Arduino + plays `wait_check.mp3` |
| `/api/stop` | `POST` | Emergency stop: sends `S\n` to Arduino immediately and resets FSM to `IDLE` |
