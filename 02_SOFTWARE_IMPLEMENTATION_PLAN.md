# 02 — Software Implementation Plan: Marga-Darshi

> **Target Runtime:** Raspberry Pi (Python 3.10+) running an HTTPS Flask server, accessed via Chrome on the personal Android phone (and optionally monitored via SSH/RealVNC on the i7 laptop).  
> **Design Goal:** Zero-hardware-dependency Kannada voice loop, Adaption AI English reasoning, deterministic BFS + Hotspot scoring, and a live 2D campus map UI.

---

## 1. Software Architecture ("Kannada Sandwich" + Phone Web Bridge)

```text
[Personal Android Phone — Chrome HTTPS (`https://<pi-ip>:5000`)]
   • Mic Input (`MediaRecorder` WAV/WebM) ──POST /api/talk──► [Raspberry Pi]
   • Speaker Output (`<audio autoplay>`) ◄──MP3 Stream─────── [Raspberry Pi]
   • Live 2D Map + Face + Obstacle/Pacing Sim Buttons
       │
       ▼
┌───────────────────────────────────────────────────────────┐
│ LAYER 1: KANNADA INPUT (audio/stt_wrapper.py)             │
│ • Converts browser audio (`ffmpeg`/`pydub` -> 16kHz WAV)  │
│ • Primary: Sarvam `saaras` (if key) or Google STT (`kn-IN`)│
└──────────────────────────────┬────────────────────────────┘
                               │ (Clean Text)
                               ▼
┌───────────────────────────────────────────────────────────┐
│ LAYER 2: ENGLISH CORE + NAV (core/)                       │
│ • brain.py: Adaption AI Responses API (`deepseek-v4-flash`│
│   or `gemma-4-26b-a4b-it`, 4s timeout) -> Strict JSON     │
│   + Offline keyword fallback if network/API fails         │
│ • navigator.py: BFS shortest path over `campus_map.json`  │
│ • hotspot.py: Post-dropoff demand scoring                 │
└──────────────────────────────┬────────────────────────────┘
                               │ (Reply + Movement Plan)
                               ▼
┌───────────────────────────────────────────────────────────┐
│ LAYER 3: KANNADA OUTPUT + 2D SIMULATOR (audio/ & sim/)    │
│ • Pre-cached MP3s in `audio/cache/` for instant alerts    │
│ • Dynamic TTS: `edge-tts` (`kn-IN-SapnaNeural`)           │
│ • Virtual Navigator Thread updates live node/progress     │
│   and reacts to `/api/sim/obstacle` & `/api/sim/user_far` │
└───────────────────────────────────────────────────────────┘
```

---

## 2. Repository Structure (`~/marga-darshi` on Pi)

```text
marga-darshi/
├── app.py                   # Flask HTTPS server (`ssl_context="adhoc"`) + REST endpoints
├── main.py                  # Finite State Machine + Virtual Escort Runner
├── config.py                # API keys (loaded from .env), timeouts, virtual walk speed
├── requirements.txt         # flask, pyopenssl, adaption, edge-tts, SpeechRecognition, pydub
├── templates/
│   └── index.html           # Mobile-first UI: Talk button, Bot Face, 2D SVG Map, Sim Controls
├── data/
│   ├── campus_map.json      # Nodes, 2D (x,y) coords for UI, edges, distances, base priorities
│   ├── campus_facts.json    # Safe, 1-sentence destination facts
│   └── demand_log.json      # Auto-updated request counts per node
├── audio/
│   ├── cache/               # Pre-generated MP3s (greeting, thinking, obstacle, follow_me, wait_check, arrived, unsafe)
│   ├── generate_cache.py    # One-time script to generate all static Kannada MP3s
│   ├── stt_wrapper.py       # Browser audio conversion + Kannada/Kanglish STT
│   └── tts_wrapper.py       # English/Kannada -> MP3 file URL for browser playback
└── core/
    ├── brain.py             # Adaption AI client + strict JSON parser + privacy guardrail + offline fallback
    ├── navigator.py         # BFS pathfinder + turn-by-turn verbal & 2D step generator
    └── hotspot.py           # Demand scoring engine
```

---

## 3. Data Schemas (`data/`)

### `data/campus_map.json`
Includes `(x, y)` coordinates (0–100%) so the browser UI renders a clean 2D map automatically:

```json
{
  "nodes": {
    "main_gate":        { "label": "Main Gate",        "x": 50, "y": 85, "base_priority": 10, "peak_hours": [8, 9, 10] },
    "central_junction": { "label": "Central Junction", "x": 50, "y": 50, "base_priority": 8,  "peak_hours": [12, 13, 14] },
    "cse_lab":          { "label": "CSE Lab",          "x": 85, "y": 50, "base_priority": 4,  "peak_hours": [] },
    "library":          { "label": "Library",          "x": 15, "y": 50, "base_priority": 5,  "peak_hours": [] },
    "auditorium":       { "label": "Auditorium",       "x": 50, "y": 15, "base_priority": 7,  "peak_hours": [15, 16] }
  },
  "edges": [
    { "from": "main_gate",        "to": "central_junction", "distance_m": 2.0, "heading": 0 },
    { "from": "central_junction", "to": "main_gate",        "distance_m": 2.0, "heading": 180 },
    { "from": "central_junction", "to": "cse_lab",          "distance_m": 1.5, "heading": 90 },
    { "from": "cse_lab",          "to": "central_junction", "distance_m": 1.5, "heading": 270 },
    { "from": "central_junction", "to": "library",          "distance_m": 1.5, "heading": 270 },
    { "from": "library",          "to": "central_junction", "distance_m": 1.5, "heading": 90 },
    { "from": "central_junction", "to": "auditorium",       "distance_m": 2.0, "heading": 0 },
    { "from": "auditorium",       "to": "central_junction", "distance_m": 2.0, "heading": 180 }
  ]
}
```

### `data/campus_facts.json`
```json
{
  "cse_lab": "The CSE Lab has 60 high-performance systems and is open until 6 PM.",
  "library": "The Central Library holds over 25,000 books and a quiet reading hall on the first floor.",
  "auditorium": "The Main Auditorium seats 500 guests and hosts today's project expo.",
  "main_gate": "The Main Gate helpdesk operates from 8 AM to 7 PM.",
  "central_junction": "Central Junction connects the academic blocks, library, and auditorium."
}
```

---

## 4. Core Module Specifications

### A. `core/brain.py` (Adaption AI + Offline Fallback)
1. **Startup Check:** Run `client.models.list(type="hosted")` once and select `deepseek-v4-flash` (fallback `gemma-4-26b-a4b-it`).
2. **Strict JSON Output:**
   ```json
   {
     "intent": "ask_location | confirm_escort | decline_escort | chat_yes | chat_no | unsafe_or_unknown",
     "destination": "cse_lab | library | auditorium | main_gate | central_junction | null",
     "english_reply": "Go straight to Central Junction and turn right for CSE Lab. Would you like me to escort you?",
     "kannada_reply": "ಕೇಂದ್ರ ಜಂಕ್ಷನ್‌ಗೆ ನೇರವಾಗಿ ಹೋಗಿ ಬಲಕ್ಕೆ ತಿರುಗಿ. ನಾನು ನಿಮ್ಮನ್ನು ಅಲ್ಲಿಗೆ ಕರೆದುಕೊಂಡು ಹೋಗಲಾ?"
   }
   ```
3. **Privacy Guardrail:** Instruct the model never to ask for or repeat personal data (names, phone numbers, roll numbers, age) and to keep replies under 20 words.
4. **4-Second Timeout + Offline Fallback:** Wrap `client.responses.create(...)` in `timeout=4.0`. On timeout or `RateLimitError`, match keywords (`"cse"`, `"library"`, `"auditorium"`, `"gate"`, `"yes"`, `"hogi"`, `"no"`, `"beda"`) locally so the demo never stalls.

### B. `core/navigator.py` (BFS Pathfinder)
- Computes shortest path from `current_node` to `target_node` using BFS.
- Produces both **verbal directions** and a list of **virtual segments** (`{from, to, duration_s, turn}`) for the live 2D map runner.

### C. `core/hotspot.py` (Smart Repositioning)
Executed after every `ARRIVAL`:
$$\text{Score}(n) = \text{BasePriority}(n) + \text{TimeBoost}(n) + (2 \times \text{RecentRequests}(n)) - (0.5 \times \text{DistanceMeters}(n))$$

### D. `audio/generate_cache.py`
Pre-generates static Kannada MP3s via `edge-tts --voice kn-IN-SapnaNeural`:
- `greeting.mp3`, `thinking.mp3`, `follow_me.mp3`, `obstacle.mp3`, `wait_check.mp3`, `arrived.mp3`, `unsafe.mp3`.

---

## 5. Flask HTTPS Endpoints (`app.py`)

| Endpoint | Method | Purpose |
| :--- | :---: | :--- |
| `/` | `GET` | Serves `templates/index.html` (Phone UI + 2D Map + Sim Controls) |
| `/api/talk` | `POST` | Accepts recorded audio blob from phone Chrome (or text fallback), runs STT $\rightarrow$ `brain.py` $\rightarrow$ TTS, returns JSON + `audio_url` |
| `/api/state` | `GET` | Polled every `500 ms` by browser to update current node, `(x, y)` progress, state (`IDLE`, `ESCORT`, etc.), and active alert MP3 |
| `/api/sim/obstacle` | `POST` | Toggles simulated front obstacle (`< 35 cm`) $\rightarrow$ pauses escort & queues `obstacle.mp3` |
| `/api/sim/user_far` | `POST` | Toggles simulated rear pacing alert (`> 150 cm`) $\rightarrow$ pauses escort & queues `wait_check.mp3` |
| `/audio/<path>` | `GET` | Serves cached or newly generated Kannada MP3s |

---

## 6. Headless Pi Setup & Laptop Backup

1. **On Lab Pi:** Connect to mobile hotspot, install `ffmpeg`, `python3-pip`, `pyopenssl`. Run `python app.py` (binds `0.0.0.0:5000` with `ssl_context="adhoc"`).
2. **On Personal Phone:** Open Chrome $\rightarrow$ `https://<pi-ip>:5000` $\rightarrow$ tap **Advanced $\rightarrow$ Proceed** once to allow mic access.
3. **On Personal i7 Laptop (Backup):** Keep an identical copy of `marga-darshi/` ready so if the lab Pi ever drops Wi-Fi, you can run `python app.py` on `https://localhost:5000` in 30 seconds.
