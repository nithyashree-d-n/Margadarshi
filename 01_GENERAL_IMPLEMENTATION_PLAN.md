# 01 — General Implementation Plan: Marga-Darshi (ಮಾರ್ಗದರ್ಶಿ)

> **Team Size:** 2 Members (Member A: Pi Setup, Web UI & Demo Ops | Member B: AI Core, Speech & Navigation)  
> **Total Time Budget:** **22 Hours** (realistic target inside the 18–25 hour window)  
> **Available Hardware:** **Public Lab Raspberry Pi** + **Personal i7 Laptop** + **Personal Android Phone** (No physical sensors, no USB mic/speaker, no motors/Arduino)  
> **Core Philosophy:** Build a **100% working, zero-hardware-risk Kannada/English Campus Guide & Live 2D Navigator** running on the Raspberry Pi, using the Android phone over HTTPS as the wireless mic, speaker, and visitor-facing UI.

---

## 1. Realistic Scope: What We Will Build vs. What We Will Cut

With 2 people, ~22 hours, and **no external sensors/motors/audio peripherals**, the smart move is a **Raspberry Pi + Phone HTTPS Web Bridge**:

### MVP Scope (Guaranteed Working in 22 Hours)
- **Raspberry Pi Backend Server:** Runs the entire Python stack (Flask HTTPS server, Adaption AI core, Kannada STT/TTS, BFS pathfinder, Hotspot engine, and FSM).
- **Android Phone as Wireless Mic, Speaker & Face (Chrome HTTPS):**
  - Visitor taps **"ಮಾತನಾಡಿ / Talk"** in Chrome $\rightarrow$ speaks Kannada/Kanglish into the phone's mic $\rightarrow$ hears natural spoken Kannada through the phone's speaker.
  - Displays Marga-Darshi's animated status/face and live route progress.
- **Adaption Labs English Core (`deepseek-v4-flash` or `gemma-4-26b-a4b-it`):** Strict JSON intent + destination extraction, 20-word privacy-safe replies, and **instant offline keyword fallback** if Wi-Fi drops.
- **Live 2D Animated Campus Map + Simulated Sensor Triggers:**
  - Shows Marga-Darshi moving node-by-node across a 5-node orthogonal map (`Main_Gate`, `Central_Junction`, `CSE_Lab`, `Library`, `Auditorium`).
  - Interactive **Demo Control Triggers** (keyboard/UI buttons) simulate **Front Obstacle (`< 35 cm`)** and **Visitor Far (`> 150 cm`)** to demonstrate `UC-05` and `UC-06` reflexes live.
- **Post-Dropoff Smart Repositioning:** Deterministic hotspot formula (`BasePriority + TimeBoost + 2*RecentRequests - 0.5*Distance`) autonomously moves the bot on the 2D map to the highest-demand zone.

### Explicitly Cut (Do Not Attempt in 18–25 Hours)
- **No flaky DIY motor/ultrasonic wiring** (we don't have the sensors/chassis, and trying to source/calibrate them late risks a broken demo).
- **No continuous wake-word detection:** Use the Push-to-Talk button on the phone Chrome UI.
- **No AutoScientist fine-tuning or Stack Memory** on Adaption Labs: Use fast Responses API inference (`~0.05` credits per 1,000 turns) and keep navigation state in local Python variables.
- **No Bluetooth pairing to the Pi:** Audio plays cleanly through the Android phone's speaker via Chrome.

---

## 2. Team Role Split (2 Members)

| Area | Member A — Pi Setup, Web UI & Ops | Member B — AI Core, Speech & Nav |
| :--- | :--- | :--- |
| **Primary Stack** | Lab Pi setup, HTTPS Flask server, Phone Chrome Mic/Audio JS, 2D Campus Map UI, Security | Adaption AI (`brain.py`), Kannada STT/TTS, `campus_map.json`, BFS `navigator.py`, `hotspot.py` |
| **Key Deliverables** | • Secure headless Pi + mobile hotspot<br>• Self-signed HTTPS Flask server (`app.py`)<br>• Mobile-friendly Talk + 2D Map + Obstacle/Pacing trigger UI<br>• Post-demo Pi cleanup | • `stt_wrapper.py` & `tts_wrapper.py` + cached MP3s<br>• `brain.py` (Adaption API + offline fallback)<br>• `navigator.py` & `hotspot.py`<br>• `main.py` FSM |
| **Shared Ownership** | **Integration (Hours 13–17)** & **Demo Rehearsal (Hours 18–22)** | **Integration (Hours 13–17)** & **Demo Rehearsal (Hours 18–22)** |

---

## 3. Realistic 22-Hour Implementation Schedule

| Phase | Hours | Member A (Pi & Web UI) | Member B (AI, Voice & Nav) | Milestone / Exit Gate |
| :--- | :---: | :--- | :--- | :--- |
| **1. Secure Setup** | **1–4** | Boot lab Pi, connect to mobile hotspot, enable SSH/RealVNC, configure laptop Windows Firewall (`Public`), test Flask `ssl_context="adhoc"` on phone Chrome. | Verify Adaption AI key (`models.list`), test `edge-tts` (`kn-IN-SapnaNeural`) + STT on sample audio, write `generate_cache.py`. | Phone Chrome accesses `https://<pi-ip>:5000` and records/plays a test audio clip. |
| **2. Core Modules** | **5–10** | Build mobile-friendly UI: big **Talk** button, `<audio autoplay>`, animated bot face, and 2D SVG/Canvas campus map. | Build `brain.py` (JSON + 4s timeout + offline fallback), `campus_map.json`, `campus_facts.json`, `navigator.py` (BFS), `hotspot.py`. | Phone records Kannada $\rightarrow$ Pi transcribes; `brain.py` + `navigator.py` pass desk tests. |
| **3. FSM & Map Sync** | **11–14** | Add `/status` polling (or WebSocket) so the 2D map animates node-by-node movement and supports **Obstacle (`O`)** & **Visitor Far (`F`)** triggers. | Wire `main.py` FSM (`IDLE -> DIRECTIONS -> ESCORT -> ARRIVAL -> REPOSITION`) with `demand_log.json` and pre-cached MP3s. | Full `UC-01` to `UC-08` flow works end-to-end on Pi + Phone. |
| **4. Polish & Stress Test** | **15–19** | Test network drop (verify offline keyword fallback), tune audio recording length (4–5s) & UI responsiveness on phone. | Refine Kannada prompts (*"ನೀವು"* polite tone), test all 5 destinations + unsafe/PII rejection (`UC-08`). | 3 consecutive error-free runs on Pi + Phone. |
| **5. Rehearsal & Backup** | **20–22** | Verify laptop emergency mirror (same Python folder ready on i7 laptop), charge phone & Pi power. | Run 3 timed 3-minute judge rehearsals; prepare clean terminal log view for judges. | **Demo-ready.** |

---

## 4. Device Safety & Zero-Trust Security Rules (Critical)

Because the **Raspberry Pi (and any lab SD card/accessories)** comes from a **public laboratory**, treat it as **untrusted hardware** to protect your personal i7 laptop and personal Android phone:

1. **No Physical USB/SD Cross-Connection:**
   - **Never** insert a public lab SD card, USB pendrive, or unknown lab cable into your personal laptop.
   - **Never** connect your personal Android phone to the lab Pi via USB (`adb` or file transfer).
2. **One-Way Network Isolation:**
   - Keep Windows Defender Firewall **ON** and set the hotspot Wi-Fi on your laptop to **Public Network** (blocks all incoming connections/file sharing to your laptop).
   - Your laptop and phone only make **outbound** connections (`SSH`, `RealVNC`, or `Chrome HTTPS`) to the Pi. The Pi must **never** push files or connect back to your laptop.
3. **Browser-Only on Personal Phone (Zero App Installs):**
   - On your Android phone, **only open Chrome** to `https://<pi-ip>:5000` (mic permission scoped strictly to that tab). Do **not** install any APK, SSH app, or unknown software.
4. **Credential Hygiene on the Lab Pi:**
   - **Never** log into your personal Google, GitHub, or email accounts on the Pi's browser.
   - Transfer code from laptop $\rightarrow$ Pi via `scp`, keep only a **project-scoped `.env`** (Adaption AI key) on the Pi, and **delete `.env` + shell history (`history -c && rm -f ~/.bash_history`)** before returning the lab Pi.

---

## 5. Judge Demo Script (3-Minute Live Flow)

1. **Greeting (`UC-01`):** Tap **Talk** on the phone $\rightarrow$ Bot greets in Kannada.
2. **Directions + Escort (`UC-02` / `UC-03`):** Ask in Kannada/Kanglish for `"CSE Lab"` $\rightarrow$ Bot gives verbal Kannada directions and asks *"Should I walk you there?"* $\rightarrow$ User says *"Karkond hogi"* (Yes).
3. **Live 2D Escort + Simulated Obstacle/Pacing (`UC-05` / `UC-06`):** Watch the 2D map animate along `Main_Gate -> Central_Junction -> CSE_Lab`. Tap **Obstacle** $\rightarrow$ Bot pauses and speaks *"Please give way"* in Kannada; clear it $\rightarrow$ Bot resumes. Tap **Visitor Far** $\rightarrow$ Bot pauses and checks in.
4. **In-Transit Fact & Arrival (`UC-04`):** Bot shares a 1-sentence safe campus fact about CSE Lab and announces arrival.
5. **Smart Repositioning (`UC-07`):** Bot logs demand, displays hotspot scores, and autonomously moves on the 2D map to the highest-demand zone (`Main_Gate` or `Central_Junction`).
