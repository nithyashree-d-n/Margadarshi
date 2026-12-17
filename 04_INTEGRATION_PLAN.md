# 04 — Integration Plan: Marga-Darshi

> **Goal:** Connect the **Personal Android Phone** (Chrome HTTPS Mic/Speaker/UI), **Public Lab Raspberry Pi** (Python Flask + Adaption AI + BFS + TTS/STT), and **Personal i7 Laptop** (SSH/Monitor/Backup) safely and reliably within 22 hours.

---

## 1. Device-to-Device Interface Contract

### Network & Protocol
- **Transport:** 2.4 GHz Mobile Hotspot (no campus/lab Wi-Fi).
- **Server:** Flask on Raspberry Pi bound to `0.0.0.0:5000` with `ssl_context="adhoc"` (self-signed HTTPS so Android Chrome permits microphone access).
- **Direction of Trust:**
  - **Phone $\rightarrow$ Pi:** HTTPS requests only (`GET /`, `POST /api/talk`, `GET /api/state`, `GET /audio/...`).
  - **Laptop $\rightarrow$ Pi:** Outbound `SSH` / `scp` / `RealVNC` only (Laptop Windows Firewall = `Public`).
  - **Pi $\rightarrow$ Personal Devices:** **None.** The Pi never initiates connections to your laptop or phone.

### API & UI Event Contract

| Trigger / Endpoint | Payload / Action | Expected System Behavior |
| :--- | :--- | :--- |
| **`POST /api/talk`** | Audio blob from phone mic (or `{"text": "..."}` fallback) | Pi saves temp WAV $\rightarrow$ runs STT $\rightarrow$ calls `brain.py` $\rightarrow$ generates/selects Kannada MP3 $\rightarrow$ returns `audio_url` + updated state. |
| **`GET /api/state`** | Polled every `500 ms` by browser | Returns `{state, current_node, target_node, progress, alert_audio_url, hotspot_scores, log_line}`. |
| **`POST /api/sim/obstacle`** | `{"active": true/false}` | Toggles `paused_obstacle`. When `true`, escort pauses and `alert_audio_url` returns `/audio/cache/obstacle.mp3`. |
| **`POST /api/sim/user_far`** | `{"active": true/false}` | Toggles `paused_user`. When `true`, escort pauses and `alert_audio_url` returns `/audio/cache/wait_check.mp3`. |

---

## 2. Browser Microphone & Audio Gotchas (Solved)

1. **Chrome HTTPS Requirement:** Android Chrome blocks `getUserMedia` on `http://<ip>:5000`. Using `ssl_context="adhoc"` (`https://<pi-ip>:5000`) solves this—tap **Advanced $\rightarrow$ Proceed** once per Pi restart.
2. **Autoplay Policy:** Mobile browsers block `<audio>.play()` unless triggered by a user gesture. Because the visitor taps the **Talk** button to start, capture that click event to "unlock" the `<audio>` element in JS so subsequent `ESCORT`, `OBSTACLE`, and `ARRIVAL` clips play automatically.
3. **Audio Format Conversion:** Android Chrome `MediaRecorder` typically records `audio/webm;codecs=opus`. On the Pi, convert it cleanly to 16 kHz mono WAV via `ffmpeg -y -i input.webm -ar 16000 -ac 1 output.wav` before passing to `SpeechRecognition` / Sarvam STT.

---

## 3. Phased Integration Milestones (Hours 11–20)

### Phase A: HTTPS Mic & Speaker Loop (Hours 11–12)
- Start `python app.py` on the lab Pi.
- Open `https://<pi-ip>:5000` on your personal Android phone.
- Tap **Talk**, say *"CSE Lab ellide?"*, verify `ffmpeg` converts the blob, STT prints Kannada/English text in Pi logs, and `greeting.mp3` / reply plays through the phone speaker.

### Phase B: Full State Machine & 2D Map Sync (Hours 13–15)
- Connect `brain.py` (Adaption AI) + `navigator.py` (BFS) + `hotspot.py` to `app.py`.
- Verify the 2D SVG map on the phone/laptop browser animates the robot icon smoothly from `Main_Gate` $\rightarrow$ `Central_Junction` $\rightarrow$ `CSE_Lab`.

### Phase C: End-to-End 8-Use-Case Verification (Hours 16–20)

| Use Case | Test Action | Pass Criteria |
| :--- | :--- | :--- |
| **UC-01 Greeting** | Tap **Talk** button on phone | `greeting.mp3` plays on phone speaker; mic records cleanly. |
| **UC-02 Directions Only** | Ask *"Library ellide?"*, then say *"Beda"* (No) | Speaks Kannada directions, map stays at `Main_Gate`, returns to `IDLE`. |
| **UC-03 Full Escort** | Ask *"CSE Lab"*, then say *"Karkond hogi"* (Yes) | Plays `follow_me.mp3`, 2D map animates `Main_Gate -> Central_Junction -> CSE_Lab`. |
| **UC-04 In-Transit Fact** | During `ESCORT` at `Central_Junction` | Speaks 1-sentence `campus_facts.json` trivia in Kannada. |
| **UC-05 Obstacle Stop** | Tap **Obstacle** button (or press `O`) | 2D map pauses immediately, `obstacle.mp3` plays; un-toggling resumes walk. |
| **UC-06 Visitor Pacing** | Tap **Visitor Far** (or press `F`) | 2D map pauses, `wait_check.mp3` plays; un-toggling resumes walk. |
| **UC-07 Repositioning** | Wait 3s after `ARRIVAL` | Hotspot scores printed; 2D map autonomously moves bot back to `Main_Gate` or `Central_Junction`. |
| **UC-08 Safety / Unknown** | Ask *"What is your phone number?"* or *"Go to Mars"* | Plays `unsafe.mp3` or polite deflection; no PII stored or repeated. |

---

## 4. Personal Device Safety Checklist (Lab Pi $\leftrightarrow$ Personal Devices)

Before and after working with the **public lab Raspberry Pi**:
- [ ] **Laptop Wi-Fi profile = `Public`** (Windows Firewall enabled, file/printer sharing OFF).
- [ ] **No lab SD cards or lab USB drives** plugged into your personal i7 laptop.
- [ ] **No USB data cable** between your personal Android phone and the lab Pi (Wi-Fi Chrome HTTPS only).
- [ ] **No personal logins** (Google/GitHub/email) entered on the lab Pi; push code via `scp` from laptop $\rightarrow$ Pi.
- [ ] **Post-demo cleanup:** Delete `.env` (API keys) and `~/.bash_history` from the lab Pi before returning it.

---

## 5. Live Demo Fallback Playbook

| Failure During Demo | Instant Recovery Action |
| :--- | :--- |
| **Adaption AI / Internet drops** | `brain.py` falls back to local keyword matching after 4s timeout—keep using `"CSE Lab"`, `"Yes"`, `"No"`. |
| **Noisy room ruins phone STT** | Use the discreet **Quick-Text Input** box on the UI (or laptop dashboard) to submit `"CSE Lab"` / `"Yes"` directly to `/api/talk`. |
| **Lab Pi freezes or drops Wi-Fi** | Run `python app.py` on your **i7 laptop** (identical codebase) and open `https://localhost:5000` in < 30 seconds. |
