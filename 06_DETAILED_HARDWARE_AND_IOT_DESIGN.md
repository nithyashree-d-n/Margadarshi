# 06 — Detailed Hardware & IoT Infrastructure Design: Marga-Darshi

> **Status:** Design Approved — Implementation Active (Pi Flask + Arduino `margadarshi.ino` + `.venv` initialized)  
> **Hardware Inventory:** Public Lab Raspberry Pi 3B+ + **Arduino Uno/Nano** + **L298N Motor Driver** + **2/4 DC Motors & Chassis** + **boAt PB435 (5V/3A) Power Bank** + **7.4V–12V Motor Battery** + Personal Android Phone + Personal i7 Windows Laptop  
> **Core Principle:** Treat the project like a **real IoT system** (Edge Compute Node + Physical Arduino Actuation Node + HMI/Sensor Node + Monitor Node) while enforcing **Zero-Trust isolation** to protect your personal devices.

---

## 1. IoT Node Topology

```text
┌────────────────────────────────────────────────────────────────────┐
│                    2.4 GHz MOBILE HOTSPOT                          │
│              (Isolated Private LAN — No Lab Wi-Fi)                 │
└──────┬──────────────────────────┬───────────────────────────┬──────┘
       │                          │                           │
       ▼                          ▼                           ▼
┌──────────────┐          ┌───────────────┐           ┌──────────────┐
│  EDGE NODE   │          │ HMI / SENSOR  │           │ DEV / BACKUP │
│  (Lab RPi)   │◄─HTTPS──►│ (Android Phone│           │ (i7 Laptop)  │
│              │  :5000   │  Chrome Tab)  │           │              │
│ • Python FSM │          │ • Mic Input   │           │ • Outbound   │
│ • Adaption AI│          │ • Speaker Out │           │   SSH / scp  │
│ • STT / TTS  │          │ • 2D Map Face │           │ • Public FW  │
│ • HAL Driver │          │ • Sim Triggers│           │ • Cold Backup│
└──────┬───────┘          └───────────────┘           └──────────────┘
       │ USB Serial (115200 baud) / Optional HC-05 (9600 baud)
       ▼
┌─────────────────────────────────────────┐
│ ACTUATION NODE (Arduino Uno/Nano+L298N) │
│ • `margadarshi.ino` non-blocking drive  │
│ • `F/L/R/PAUSE/RESUME/S` <-> READY/DONE │
│ • Dual-Rail 7.4V–12V Motor Power        │
└─────────────────────────────────────────┘
```

---

## 2. Smart Engineer Review: Hardware & Security Decisions

| Decision | Why We Chose It | Potential Risk | Safeguard / Alternative |
| :--- | :--- | :--- | :--- |
| **1. Public Lab Pi as Edge Node (Untrusted)** | Proves the bot runs on low-power embedded hardware without needing your i7 laptop during the demo. | Lab SD card could have malware, weak default credentials, or leftover scripts. | **Zero-Trust Isolation:** Never plug lab SD/USB into your laptop; never log into personal accounts on Pi; wipe `.env` & bash history on return. |
| **2. Android Phone Chrome as HMI/Audio Node** | Avoids buying a USB mic/speaker (Pi 3.5mm is out-only) and avoids buggy Linux Bluetooth audio. | Chrome blocks mic on plain HTTP. | **Self-Signed HTTPS (`adhoc`)** on port `5000`; tap *Advanced $\rightarrow$ Proceed* once. Zero APK installs. |
| **3. No USB Data Cables (`adb`/MTP) to Pi** | USB data links can expose phone storage/debugging to an untrusted lab OS. | Slightly slower audio upload over Wi-Fi (~100 ms for 30 KB WebM). | **Verdict:** 100 ms over local 2.4 GHz Wi-Fi is imperceptible; keep USB strictly power-only! |
| **4. i7 Laptop on `Public` Firewall Profile** | Blocks all incoming SMB/RPC/port scans from the lab Pi on the shared hotspot. | Laptop cannot act as a file server for Pi. | **Verdict:** Good! Laptop pushes code *outbound* via `scp` and views logs *outbound* via `ssh` or Chrome. |
| **5. Dual-Mode HAL (`sim_driver.py` & `arduino_driver.py`)** | Lets us desk-test 100% of the FSM/UI with `--driver sim` and switch to physical Arduino motors with `--driver arduino` without touching `brain.py` or `app.py`. | Serial disconnect or motor hang mid-escort. | **Safety Watchdog:** `arduino_driver.py` auto-detects `/dev/ttyACM*`/`/dev/ttyUSB*`/`/dev/rfcomm*`, enforces a `DONE` watchdog, and sends `S\n` on `Ctrl+C`. |
| **6. Arduino Uno/Nano + L298N over USB (`115200` baud) vs. Direct Pi GPIO** | Offloading real-time `analogWrite` PWM & `millis()` timing to Arduino protects the Pi 3B+ from motor back-EMF/brownouts and avoids 3.3V/5V logic-level issues. | Extra USB cable or pairing step if using HC-05. | **Verdict:** Use a single **USB cable** (`115200` baud, powers Arduino + serial) as primary; keep **HC-05 Bluetooth** (`9600` baud) as an optional wireless fallback. |

---

## 3. Dual-Rail Power & Thermal Plan

- **Logic Rail (Raspberry Pi + Arduino):** Power the Pi 3B+ via the **boAt PB435 (`5V/3A` USB-A port)** using a short Micro-USB cable. The Pi's USB port powers the **Arduino Uno/Nano** directly over the USB data cable. **Never** draw power from your personal laptop's USB ports.
- **Motor Rail (L298N + DC Motors):** Power L298N **`+12V` / `GND`** from an isolated **7.4V–12V motor battery** (never from the Pi or boAt PB435). Keep the **`5V-EN` jumper ON**, leave the L298N **`+5V` screw terminal EMPTY**, and connect a **mandatory common `GND` wire** between L298N `GND` and Arduino `GND`.
- **Android Phone:** Start demo with **> 80% battery** (keep a second power bank handy if running continuous screen-on rehearsals).
- **Thermal Check:** Lab Pis without heatsinks can warm up if `ffmpeg` + `edge-tts` run back-to-back; keep the Pi and L298N heatsink in an open, ventilated spot on the chassis.

---

## 4. Zero-Trust Operational Workflow (Step-by-Step)

1. **Before Powering On:**
   - Enable **2.4 GHz Mobile Hotspot** (no client isolation).
   - Set Laptop Wi-Fi to **Public Network** and verify **Windows Defender Firewall = ON**.
2. **Code Deployment (One-Way Push):**
   - Edit code safely on your **i7 Laptop** in `d:\Margadarshi`.
   - Push to Pi via `scp -r marga-darshi/ pi@<pi-ip>:~/marga-darshi/` (outbound from laptop only).
3. **Running the Demo:**
   - Start `python app.py` on Pi via `ssh`.
   - Open `https://<pi-ip>:5000` on **Android Phone Chrome**.
   - Optional: Open `https://<pi-ip>:5000` on Laptop Chrome as a **Judge Telemetry View**.
4. **Emergency Laptop Failover (< 30 Seconds):**
   - If the lab Pi crashes or loses Wi-Fi mid-event, run `python app.py` directly on your i7 laptop (`https://localhost:5000`) so your demo still runs without interruption.
5. **Post-Demo Sanitization (Mandatory):**
   - On the lab Pi via SSH:
     ```bash
     rm -f ~/marga-darshi/.env
     history -c && rm -f ~/.bash_history
     sudo shutdown -h now
     ```

---

## 5. Physical IoT Actuation (`arduino/margadarshi/margadarshi.ino` + `hal/arduino_driver.py`)

`brain.py`, `navigator.py`, `hotspot.py`, and `app.py` are completely hardware-agnostic. Physical motion runs via `hal/arduino_driver.py` (`--driver arduino`) talking over USB Serial (`115200` baud) to `arduino/margadarshi/margadarshi.ino`:
- **Arduino $\rightarrow$ L298N Pinout:** Remove the `ENA`/`ENB` jumper caps on L298N and wire `ENA=D5`, `ENB=D6` (PWM), `IN1=D7`, `IN2=D8`, `IN3=D9`, `IN4=D10`, plus `D13` status LED and common `GND`. *(See `03_HARDWARE_IMPLEMENTATION_PLAN.md` for full wiring and HC-05 optional Bluetooth setup.)*
- **Optional Direct-GPIO Alternative (`hal/gpio_driver.py`):** Also included in `hal/` for direct Pi GPIO control (`ENA=GPIO12`, `ENB=GPIO13`, `IN1–IN4=GPIO5,6,16,26`) if running without an Arduino.
