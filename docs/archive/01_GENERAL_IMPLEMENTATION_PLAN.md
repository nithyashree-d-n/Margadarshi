# 01 — General Implementation Plan: Marga-Darshi (ಮಾರ್ಗದರ್ಶಿ)

> **Team Size:** 2 Members (Member A: Arduino, Motors & Chassis | Member B: Pi Software, Phone Web Bridge & JNNCE AI)  
> **Total Time Budget:** **22 Hours** (realistic inside 18–25 hours)  
> **Hardware on Hand:** **Public Lab Raspberry Pi** + **Arduino** + **Motors & Wheels** + **Personal i7 Laptop** + **Personal Android Phone**  
> **Not on Hand:** No ultrasonic sensors, no USB mic, no external speaker, no physical buttons.  
> **Core Strategy:** Build a **real, physically moving JNNCE Campus Escort Robot** (Pi + Arduino + Motors/Wheels) while using your **Android Phone over Chrome HTTPS** as the wireless mic, speaker, animated face, and simulated Obstacle/Pacing trigger!

---

## 1. Realistic Scope: What We Will Build vs. What We Will Cut

### MVP Scope (Guaranteed Working in 22 Hours)
- **Physical Moving Robot Base:** Arduino + Motor Driver (L298N/L293D) + DC Motors & Wheels driven by Raspberry Pi over USB Serial (`115200` baud).
  - *(Critical Hardware Check: Make sure you have an **L298N/L293D motor driver** and an **external 9V–12V battery pack**—Arduino pins cannot power DC motors directly.)*
- **JNNCE Shivamogga Demo Map (6 Landmarks):** `main_gate`, `admin_block`, `library`, `cse_block`, `ece_block`, `auditorium` with weighted **Dijkstra** routing (`07_JNNCE_NAVIGATION_AND_EFFICIENCY_DESIGN.md`).
  - Uses scaled floor distances (e.g., 1–2 meters per demo segment) so the physical robot drives a clean, visible route in the demo room.
- **Phone Chrome HTTPS Bridge (Replaces Missing Mic/Speaker/Sensors):**
  - **Mic & Speaker:** Visitor taps **Talk** in Chrome (`https://<pi-ip>:5000`) on the phone $\rightarrow$ speaks Kannada/Kanglish $\rightarrow$ hears natural Kannada TTS from the phone speaker.
  - **Physical Stop via UI Sim Triggers:** Tapping **Obstacle (`O`)** or **Visitor Far (`F`)** on the phone/laptop UI sends `PAUSE` to the Arduino (physically halting the wheels!) and plays the Kannada alert MP3.
- **Zero-Token-Runout AI Core:** 3-Tier Hybrid Engine (`Tier 0` Local Fast-Path = 0 tokens for ~80% of turns $\rightarrow$ `Tier 1` Cache $\rightarrow$ `Tier 2` Adaption AI with `max_tokens=120`, `4s` timeout, and offline fallback).
- **Post-Dropoff Smart Repositioning:** Hotspot scoring (`Base + TimeBoost + 2*Requests - 0.5*Distance`) physically drives the robot back to `main_gate` or `admin_block`.

### Explicitly Cut
- **No ultrasonic/IR wiring** (we don't have the sensors; UI/keyboard triggers cleanly demonstrate physical motor halt/resume).
- **No continuous wake-word detection** (Push-to-Talk in Chrome + 1-tap quick Kannada chips).
- **No wheel encoders / SLAM** (calibrated `METER_MS` and `TURN_90_MS` in `config.py`).

---

## 2. Team Role Split (2 Members)

| Area | Member A — Hardware & Embedded | Member B — Software, AI & Web Bridge |
| :--- | :--- | :--- |
| **Primary Stack** | Chassis, Motor Driver + Battery, Arduino Uno/Nano, `margadarshi.ino`, Floor Calibration | Lab Pi setup, Flask HTTPS (`app.py`), Phone Chrome UI, STT/TTS, `brain.py`, Dijkstra `navigator.py`, `serial_bridge.py` |
| **Key Deliverables** | • Wired, common-grounded moving chassis<br>• Non-blocking `margadarshi.ino` (`F/L/R/S/PAUSE/RESUME`)<br>• Calibrated `METER_MS` & `TURN_90_MS` | • `https://<pi-ip>:5000` Phone Mic/Speaker/2D Map UI<br>• 3-Tier Zero-Token `brain.py` + `edge-tts` cache<br>• `serial_bridge.py` + `main.py` FSM |
| **Shared Ownership** | **Integration (Hours 13–18)** & **Floor Calibration / Rehearsal (Hours 19–22)** | **Integration (Hours 13–18)** & **Floor Calibration / Rehearsal (Hours 19–22)** |

---

## 3. Realistic 22-Hour Implementation Schedule

| Phase | Hours | Member A (Hardware & Arduino) | Member B (Pi Software & Phone UI) | Milestone / Exit Gate |
| :--- | :---: | :--- | :--- | :--- |
| **1. Setup & Bench Bring-up** | **1–4** | Assemble chassis, mount motors/wheels, wire Motor Driver + external battery + Arduino + common GND. | Boot Lab Pi on 2.4 GHz hotspot, enable SSH, set Laptop Firewall=`Public`, test Flask `ssl_context="adhoc"` on phone Chrome. | Wheels spin on bench; Phone Chrome records & plays test audio over HTTPS. |
| **2. Core Firmware & AI** | **5–10** | Write & flash non-blocking `margadarshi.ino` (`F`, `L`, `R`, `S`, `PAUSE`, `RESUME`, `DONE`). Test via Serial Monitor. | Build `brain.py` (3-Tier Zero-Token), `stt_wrapper.py`, `tts_wrapper.py`, `generate_cache.py`, `campus_map.json` (JNNCE), Dijkstra `navigator.py`. | Arduino passes bench serial test; Pi runs full Kannada Q&A with phone. |
| **3. UI & Serial Bridge** | **11–12** | Secure all jumper wires with tape/hot-glue; build light upper deck to hold Pi + Power Bank (+ optional phone mount). | Build `templates/index.html` (Face + 2D JNNCE Map + Sim Obstacle/Pacing triggers) & `serial_bridge.py`; dry-run `main.py`. | Physical chassis ready for Pi; software FSM passes `--mock-serial` test. |
| **4. Physical Integration** | **13–16** | Mount Pi + 5V Power Bank on chassis; connect USB Pi $\leftrightarrow$ Arduino. | Run `main.py` + `app.py` on Pi; test voice-triggered forward/turn + `PAUSE`/`RESUME` on wheels. | Kannada voice command makes the physical robot drive and stop on Obstacle tap! |
| **5. Floor Calibration & UC Test** | **17–20** | Calibrate `METER_MS`, `TURN_LEFT_90_MS`, `TURN_RIGHT_90_MS` on actual demo floor. | Verify all 8 Use Cases (`UC-01`–`UC-08`), tune STT/TTS latency, test offline fallback. | All 8 Use Cases pass twice on the real floor. |
| **6. Buffer & Rehearsal** | **21–22** | Swap to freshly charged motor battery for demo; final wire check. | Run 3 timed 3-minute judge rehearsals; verify laptop cold-backup readiness. | **Demo-ready.** |

---

## 4. Device Safety & Zero-Trust Security Rules (Critical)

Because the **Raspberry Pi** is from a **public laboratory**, keep your **personal i7 laptop** and **personal Android phone** completely isolated:
1. **No Physical Cross-Connection to Personal Devices:** Never plug the lab Pi's SD card or lab USB drives into your laptop, and never connect your personal phone to the lab Pi/Arduino via USB (`adb`/MTP). *(Pi $\leftrightarrow$ Arduino USB is fine since both are lab/project hardware.)*
2. **One-Way Network Isolation:** Laptop Wi-Fi = **Public Network** (Windows Firewall ON). Laptop & Phone only make **outbound** connections (`SSH`/`scp`/Chrome HTTPS) to the Pi.
3. **Browser-Only on Personal Phone:** Only open Chrome `https://<pi-ip>:5000` (mic permission scoped to that tab; zero APK installs).
4. **Credential Hygiene:** Push code via `scp`, never log into personal accounts on the Pi, and wipe `.env` + `~/.bash_history` before returning the lab Pi.

---

## 5. Judge Demo Script (3-Minute Live Flow)

1. **Greeting (`UC-01`):** Tap **Talk** on phone $\rightarrow$ Bot greets in Kannada.
2. **Directions + Escort (`UC-02` / `UC-03`):** Ask *"JNNCE CSE block ellide?"* $\rightarrow$ Bot speaks Dijkstra directions, asks to escort $\rightarrow$ Say *"Karkond hogi"*.
3. **Physical Escort + Simulated Obstacle/Pacing (`UC-05` / `UC-06`):** Robot **physically drives** forward on the floor while 2D map tracks it. Tap **Obstacle** on UI $\rightarrow$ Arduino halts wheels immediately + phone speaks *"Please give way"* in Kannada; clear it $\rightarrow$ wheels resume! Tap **Visitor Far** $\rightarrow$ wheels pause + check-in audio plays.
4. **Arrival & Fact (`UC-04`):** Robot reaches destination marker, shares 1-sentence JNNCE CSE fact, announces arrival.
5. **Smart Repositioning (`UC-07`):** Bot displays hotspot scores and **physically drives** back toward `main_gate` / `admin_block`.
