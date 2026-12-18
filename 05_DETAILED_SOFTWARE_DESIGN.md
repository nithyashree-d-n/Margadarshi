# 05 — Detailed Software Architecture & Design: Marga-Darshi

> **Status:** Implementation Active (Pi Flask + Arduino `margadarshi.ino` + `.venv` initialized)  
> **Target Hardware:** Lab Raspberry Pi 3B+ (Python 3.10+) $\longleftrightarrow$ **Arduino Uno/Nano** (`pyserial`, `115200` baud) + **L298N Motor Driver**  
> **Cost Constraint:** **₹0 / $0** (Uses Adaption Labs Builder 650 free credits + free `edge-tts` + free Google SpeechRecognition / Browser Web Speech + local Python)  
> **Security & Env Constraint:** Zero-Trust against Public Lab Raspberry Pi; personal devices never share storage, USB data, or credentials. **All Python work/installs run strictly inside `.venv`.**

---

## 1. High-Level IoT Software Architecture

We design Marga-Darshi using a **clean IoT Edge Architecture** with a **Hardware Abstraction Layer (HAL)**. That means the core brain and FSM don't know (or care) whether movement/telemetry comes from our **Virtual Telemetry Simulator** (`hal/sim_driver.py` via `--driver sim`) or the **physical Arduino Uno/Nano + L298N chassis** (`hal/arduino_driver.py` via `--driver arduino`).

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ PRESENTATION / HMI LAYER (Android Phone Chrome + Optional Laptop View)  │
│  • Expressive Robot Face (Idle / Listening / Thinking / Speaking / Warn)│
│  • Live 2D SVG Campus Map + Highlighted Dijkstra Path + Moving Bot      │
│  • Live IoT Telemetry HUD (Front cm, Rear cm, Motor PWM, State)         │
│  • Push-to-Talk Mic + Quick-Tap Kannada Chips + Noisy-Room Text Box     │
│  • Hotspot Explainability Scoreboard + Privacy Shield Badge             │
└───────────────────────────────▲────────────────────────┬────────────────┘
                                │ HTTPS (JSON + MP3)     │ POST /api/talk
                                │ Poll /api/state (500ms)│ POST /api/sim/*
┌───────────────────────────────┴────────────────────────▼────────────────┐
│ EDGE APPLICATION LAYER (Raspberry Pi — Python 3.10+ Flask HTTPS)        │
│                                                                         │
│  1. Audio I/O Layer (`audio/`)                                          │
│     • `stt_wrapper.py`: WebM->WAV (`ffmpeg`) + `SpeechRecognition(kn-IN)`│
│     • `tts_wrapper.py`: `edge-tts` (`kn-IN-SapnaNeural`) + MP3 cache    │
│                                                                         │
│  2. Intelligence & Navigation Core (`core/`)                            │
│     • `brain.py`: Adaption Labs Responses API (4s timeout)              │
│       + Privacy/Word-Limit Guardrail + Offline Keyword Fallback         │
│     • `navigator.py`: Dijkstra Pathfinder + Turn/Distance Segmenter     │
│     • `hotspot.py`: Demand Scoring Engine + Explainable Breakdown       │
│                                                                         │
│  3. Orchestrator (`main.py` FSM)                                        │
│     • IDLE -> DIRECTIONS -> ESCORT -> ARRIVAL -> REPOSITION             │
│                                                                         │
│  4. Hardware Abstraction Layer (`hal/`)                                 │
│     • `base_driver.py`    (Abstract Interface)                          │
│     • `sim_driver.py`     (--driver sim: Virtual 2D + PWM + sensors)    │
│     • `arduino_driver.py` (--driver arduino: pyserial F/L/R/PAUSE/S)    │
│     • `gpio_driver.py`    (Optional: Direct Pi GPIO L298N + HC-SR04)    │
└───────────────────────────────┬────────────────────────▲────────────────┘
                                │ USB Serial (115200)    │ READY / DONE
                                │ (or HC-05 @ 9600)      │
┌───────────────────────────────▼────────────────────────┴────────────────┐
│ PHYSICAL ACTUATION LAYER (`arduino/margadarshi/margadarshi.ino`)        │
│  • Arduino Uno/Nano non-blocking `millis()` differential drive          │
│  • L298N Motor Driver: `D5/D6` (ENA/ENB PWM), `D7-D10` (IN1-IN4), `D13` │
│  • Instant `PAUSE` / `RESUME` / `S` motor freeze from UI Sim Triggers   │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Smart Engineer Review: Questioning Every Decision

Before writing a single line of code, let's challenge every technical choice:

| Decision | Why We Chose It | What Could Go Wrong? | How We Mitigate / Alternative |
| :--- | :--- | :--- | :--- |
| **1. STT: Phone `MediaRecorder` $\rightarrow$ Pi `ffmpeg` $\rightarrow$ `SpeechRecognition` (`kn-IN`)** | Zero cost; works on any Android Chrome; handles Kannada & Kanglish. | `ffmpeg` + Google STT round-trip takes ~1.5–2.5s; noisy demo halls hurt accuracy. | **Mitigation:** Immediately play `thinking.mp3` (*"ಒಂದು ನಿಮಿಷ..."*) to mask latency + add **1-Tap Quick Kannada Chips** & a **Text Box** on UI for noisy rooms. *(Bonus: we can also test browser-native `webkitSpeechRecognition` `kn-IN` as an optional fast-path!)* |
| **2. TTS: `edge-tts` (`kn-IN-SapnaNeural`) + Pre-cached MP3s** | Completely free, natural Indian Kannada voice, no paid Sarvam key required. | Requires internet for *dynamic* replies; if Wi-Fi drops, `edge-tts` fails. | **Mitigation:** Pre-cache all 7 common phrases (`greeting`, `thinking`, `follow_me`, `obstacle`, `wait_check`, `arrived`, `unsafe`) + 5 destination direction templates locally in `audio/cache/`. Zero internet needed for fallback! |
| **3. LLM: 3-Tier Zero-Token-Runout Engine (`brain.py`)** | **Zero risk of token/quota runout** during dev or live demo: **Tier 0** Local Fast-Path handles ~80% of navigation turns (`0` tokens, `< 5 ms`); **Tier 1** In-Memory Cache reuses repeated queries (`0` tokens); **Tier 2** calls Adaption AI (`deepseek-v4-flash`) only for ambiguous/open queries. | Network lag (>4s), `429` rate limit, or burning tokens during dev testing. | **Mitigation:** `--mock-llm` flag for `0`-token dev testing, `max_tokens=120`, hard `4.0s` timeout, and automatic local fallback so the bot works even completely offline. |
| **4. Real-time UI Sync: `500 ms` HTTP Polling (`/api/state`) vs. WebSockets** | Polling in plain Flask requires **zero** extra libraries (`flask-socketio` / `eventlet` often break on Pi Python versions) and auto-recovers if a packet drops. | Slightly higher HTTP overhead (2 tiny JSON requests/sec). | **Verdict:** Keep `500 ms` polling! For 1–2 clients on a local hotspot, it uses `< 1%` Pi CPU and is 10x easier to debug in 22 hours. |
| **5. HTTPS on Local IP: `ssl_context="adhoc"` (`pyopenssl`)** | Required by Android Chrome to unlock `getUserMedia` (mic) on non-localhost IPs; takes 1 line of Python. | User sees a *"Your connection is not private"* warning once per session. | **Verdict:** Acceptable for a hackathon demo (tap *Advanced $\rightarrow$ Proceed* before judges arrive). |
| **6. Audio Format: Browser `WebM` vs. Client-side WAV** | `MediaRecorder` outputs `audio/webm;codecs=opus` natively on Android Chrome with tiny upload size (~30 KB for 4s). | Requires `ffmpeg` installed on Pi (`sudo apt install ffmpeg`). | **Verdict:** `sudo apt install -y ffmpeg` takes 15 seconds on Pi and is rock-solid. |
| **7. Zero-Cost `campus_map.json` + Dijkstra vs. Vector DB / RAG** | 6 JNNCE nodes fit in ~35 lines of JSON; weighted Dijkstra is `< 1 ms`, deterministic, and guarantees shortest physical distance. | None—RAG/vector DBs would only add latency and complexity for 6 campus blocks. | **Verdict:** Keep `campus_map.json` + Dijkstra. |

---

## 3. Software Polish & Live Telemetry (High Judge Impact)

Alongside our physical Arduino + L298N drive base, software polish makes the demo look like a complete, thoughtful product:

1. **Expressive Animated Robot Face (CSS/SVG):**
   - Changes expression based on FSM state:
     - `IDLE`: Friendly blinking eyes.
     - `LISTENING`: Pulsing blue microphone ring.
     - `THINKING`: Animated thinking dots.
     - `SPEAKING`: Smooth mouth bar synced while audio plays.
     - `OBSTACLE` / `USER_FAR`: Amber/Red alert icon with clear Kannada caption.
2. **IoT-Style Live Telemetry HUD:**
   - Displays live sensor & actuator values in real time (from `sim_driver.py` or `arduino_driver.py`):
     - `Front Ultrasonic`: `180 cm` (drops to `25 cm` when **Obstacle** is triggered, sending `PAUSE` to Arduino)
     - `Rear Pacing`: `80 cm` (Cruise `PWM: 175`) $\rightarrow$ `35 cm` (Brisk `PWM: 220`) $\rightarrow$ `165 cm` (Paused `PWM: 0`, sending `PAUSE` to Arduino)
     - `Active State`: `ESCORT` | `Current Node`: `admin_block` | `Heading`: `90° E`
3. **Explainable Hotspot Scoreboard:**
   - When `REPOSITION` runs, a live card shows the exact score breakdown for every node (`Base + TimeBoost + 2*Requests - 0.5*Distance`) and highlights the winning destination.
4. **Live Privacy Shield & Audit Log:**
   - Displays `"PII Stored: 0 bytes"` and logs blocked queries (`UC-08`) in red so judges see the privacy guardrail working live.
5. **1-Tap Quick-Query Chips (Noisy Hallway Lifesaver):**
   - Small, clean chips below the Talk button: `CSE Lab?`, `Library?`, `Auditorium?`, `Yes (ಕರೆದುಕೊಂಡು ಹೋಗಿ)`, `No (ಬೇಡ)`. Clicking a chip hits `/api/talk` with text, bypassing mic noise if needed.

---

## 4. Detailed Module & File Blueprint (`marga-darshi/`)

```text
marga-darshi/
├── app.py                   # Flask HTTPS server, routes, --driver sim|arduino, startup cache check
├── config.py                # Loads .env, defines timeouts, walk speed, Arduino serial & PWM/turn ms
├── main.py                  # Thread-safe FSM Controller + Background Escort/Reposition Loop
├── requirements.txt         # flask, pyopenssl, adaption, edge-tts, SpeechRecognition, python-dotenv, pyserial
├── .env.example             # ADAPTION_API_KEY=... (real .env stays ONLY on Pi, wiped post-demo)
├── arduino/
│   └── margadarshi/
│       └── margadarshi.ino  # Non-blocking Arduino Uno/Nano + L298N differential drive firmware
├── data/
│   ├── campus_map.json      # Nodes (with x,y, base_priority, peak_hours) + directed edges
│   ├── campus_facts.json    # Safe 1-sentence trivia per destination
│   └── demand_log.json      # Persistent request counter per node (resets cleanly via /api/reset)
├── audio/
│   ├── cache/               # Pre-generated Kannada MP3s (for offline/instant playback)
│   ├── generate_cache.py    # Script to build all static + destination fallback MP3s
│   ├── stt_wrapper.py       # ffmpeg WebM->WAV + Google STT (kn-IN) + error handling
│   └── tts_wrapper.py       # edge-tts async->sync wrapper + temp MP3 cleanup
├── core/
│   ├── brain.py             # Adaption AI client + strict JSON schema + guardrail + offline fallback
│   ├── navigator.py         # Dijkstra shortest path + verbal instructions + drive segments
│   └── hotspot.py           # Demand scoring + explainable breakdown dict
├── hal/
│   ├── base_driver.py       # Abstract RobotDriver (move_segment, stop, get_telemetry)
│   ├── arduino_driver.py    # Real pyserial driver (115200 baud USB / HC-05) for Arduino + L298N
│   ├── sim_driver.py        # Virtual 2D interpolator (--driver sim) + simulated sensors + PWM
│   └── gpio_driver.py       # Optional direct Pi GPIO L298N + HC-SR04 driver
└── templates/
    └── index.html           # Single-file responsive HTML/CSS/JS (Face + 2D SVG Map + HUD + Controls)
```

---

## 5. Exact Finite State Machine (FSM) Transitions

```text
[IDLE] ──(Talk / Text)──► [DIRECTIONS]
  ▲                           │
  │ (decline_escort /         ├─(ask_location)──► Speak directions, ask escort
  │  unsafe_or_unknown)       │
  │                           ▼ (confirm_escort)
  │                       [ESCORT] ──(Obstacle / User Far)──► [PAUSED_ALERT] ──(Clear)──► [ESCORT]
  │                           │
  │                           ▼ (All segments complete)
  │                       [ARRIVAL]
  │                           │
  │                           ▼ (3s dwell + hotspot.py)
  └─────(At top hotspot)──[REPOSITION]
```

- **Concurrency Guard:** Only one `ESCORT` or `REPOSITION` background thread can run at a time (protected by `threading.Lock()`). If a user taps **Reset** (`/api/reset`), the thread exits cleanly within `100 ms`.
