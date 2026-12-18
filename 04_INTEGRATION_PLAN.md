# 04 — Integration Plan: Marga-Darshi

> **System Links:**
> 1. **Personal Android Phone (Chrome HTTPS)** $\longleftrightarrow$ **Lab Raspberry Pi (Flask `:5000`)** over 2.4 GHz Mobile Hotspot
> 2. **Lab Raspberry Pi (`hal/arduino_driver.py`)** $\longleftrightarrow$ **Arduino + Motors (`margadarshi.ino`)** over USB Serial (`115200` baud)
> 3. **Personal i7 Laptop** $\longrightarrow$ **Lab Raspberry Pi** via outbound `SSH` / `scp` / Chrome (`Public` Firewall ON)

---

## 1. Pi $\leftrightarrow$ Arduino Serial Contract (`115200` baud)

- **Port:** `/dev/ttyACM0` (Uno) or `/dev/ttyUSB0` (Nano). `arduino_driver.py` waits `2.0s` after opening serial to let the Arduino finish boot reset (`READY\n`).
- **Commands (`Pi -> Arduino`):**
  - `F:<ms>:<pwm>\n` — Move forward
  - `L:<ms>\n` / `R:<ms>\n` — Turn left / right
  - `PAUSE\n` — Freeze motors immediately, keep `remaining_ms`
  - `RESUME\n` — Continue `remaining_ms`
  - `S\n` — Emergency stop & clear segment
- **Events (`Arduino -> Pi`):**
  - `READY\n` — Boot complete
  - `DONE\n` — Active segment finished
- **Safety Watchdog:** If `DONE` does not arrive within `(segment_ms / 1000.0) + 12.0` seconds (when not paused), Pi sends `S\n` and returns to `IDLE`. Wrapping `main.py` in `try ... finally` guarantees `S\n` is sent on `Ctrl+C`.

---

## 2. Phone $\leftrightarrow$ Pi HTTPS Bridge (`5000`)

- **Self-Signed HTTPS (`ssl_context="adhoc"`):** Required for Chrome mic access (`MediaRecorder`). Tap **Advanced $\rightarrow$ Proceed** once on the phone.
- **Audio Unlock:** Capture the visitor's **Talk** button tap to unlock `<audio>` autoplay on Android Chrome so `follow_me.mp3`, `obstacle.mp3`, `wait_check.mp3`, and `arrived.mp3` play automatically.
- **2D Map + Physical Sync:** As `arduino_driver.py` executes each segment (`F`, `L`, `R`), `/api/state` updates the 2D JNNCE map marker in real time so the screen and the physical wheels stay synchronized.

---

## 3. Phased Integration Milestones (Hours 11–20)

### Phase A: Bench Integration — Wheels Off Ground (Hours 11–13)
- Prop chassis on a box; connect Arduino $\leftrightarrow$ Pi via USB; start `python app.py` on Pi.
- Open `https://<pi-ip>:5000` on Android Phone.
- Tap **Talk** $\rightarrow$ say *"CSE block"* $\rightarrow$ confirm *"Karkond hogi"* $\rightarrow$ verify wheels spin for `F`, `L`/`R`, and **physically stop** when you tap **Obstacle** on the UI, then **resume** when cleared.

### Phase B: Floor Escort Test (Hours 14–16)
- Place robot on the demo floor powered by 5V Power Bank + Motor Battery.
- Run a 2-segment JNNCE demo path (`main_gate -> admin_block -> cse_block` scaled to `1 m` per edge).
- Tune `METER_MS`, `TURN_LEFT_90_MS`, and `TURN_RIGHT_90_MS` in `config.py`.

### Phase C: End-to-End 8-Use-Case Verification (Hours 17–20)

| Use Case | Test Action | Pass Criteria |
| :--- | :--- | :--- |
| **UC-01 Greeting** | Tap **Talk** on phone | `greeting.mp3` plays on phone speaker; mic records cleanly. |
| **UC-02 Directions Only** | Ask *"Library ellide?"*, say *"Beda"* | Speaks Kannada Dijkstra directions, wheels stay still, returns to `IDLE`. |
| **UC-03 Full Escort** | Ask *"CSE block"*, say *"Karkond hogi"* | Plays `follow_me.mp3`, robot **physically drives** route on floor + 2D map updates. |
| **UC-04 In-Transit Fact** | Mid-walk at `admin_block` | Robot pauses briefly, speaks 1-sentence JNNCE fact, resumes drive. |
| **UC-05 Obstacle Stop** | Tap **Obstacle** (`O`) while moving | Arduino halts wheels in `< 50 ms`, `obstacle.mp3` plays; clearing resumes drive. |
| **UC-06 Visitor Pacing** | Tap **Visitor Far** (`F`) while moving | Arduino pauses wheels, `wait_check.mp3` plays; clearing resumes drive. |
| **UC-07 Repositioning** | Wait 3s after `ARRIVAL` | Hotspot scoreboard updates; robot **physically drives** back to top hotspot. |
| **UC-08 Safety / Unknown** | Ask *"What is your phone number?"* | Plays `unsafe.mp3`; 0 PII stored; 0 tokens wasted (`Tier 0` block). |

---

## 4. Personal Device Safety Checklist (Mandatory)

- [ ] **Laptop Wi-Fi profile = `Public`** (Windows Firewall ON, file sharing OFF).
- [ ] **No lab SD cards or lab USB drives** plugged into your personal i7 laptop.
- [ ] **No USB data cable** between your personal Android phone and the lab Pi/Arduino.
- [ ] **No personal logins** (Google/GitHub/email) entered on the lab Pi; deploy code via `scp` from laptop $\rightarrow$ Pi.
- [ ] **Post-demo cleanup:** Run `rm -f ~/marga-darshi/.env && history -c && rm -f ~/.bash_history` on the lab Pi before returning it.

---

## 5. Live Demo Fallback Playbook

| Failure During Demo | Instant Recovery Action |
| :--- | :--- |
| **Internet / Adaption AI drops** | `Tier 0` Local Fast-Path + cached MP3s keep `UC-01`–`UC-08` working with **0 tokens / 0 internet**. |
| **Noisy hall ruins phone STT** | Tap the **1-Tap Quick Kannada Chips** or type in the discreet text box on the UI. |
| **Wheels slip / drift off-angle** | Tap **Emergency Stop** on UI (or `Ctrl+C` on SSH), place bot at marker, resume. |
| **Motor battery dies mid-demo** | Switch `DRIVER_MODE=sim` in `config.py` (or `--mock-serial`) to seamlessly continue on the live 2D JNNCE map. |
