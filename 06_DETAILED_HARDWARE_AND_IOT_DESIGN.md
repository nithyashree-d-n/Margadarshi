# 06 — Detailed Hardware & IoT Infrastructure Design: Marga-Darshi

> **Status:** Design Approved — Implementation Started (Folder structure & `.venv` initialized)  
> **Hardware Inventory:** Public Lab Raspberry Pi + Personal Android Phone + Personal i7 Windows Laptop  
> **Core Principle:** Treat the project like a **real IoT system** (Edge Compute Node + HMI/Sensor Node + Gateway/Monitor Node) while enforcing **Zero-Trust isolation** to protect your personal devices.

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
│ • HAL Sim    │          │ • Sim Triggers│           │ • Cold Backup│
└──────────────┘          └───────────────┘           └──────────────┘
```

---

## 2. Smart Engineer Review: Hardware & Security Decisions

| Decision | Why We Chose It | Potential Risk | Safeguard / Alternative |
| :--- | :--- | :--- | :--- |
| **1. Public Lab Pi as Edge Node (Untrusted)** | Proves the bot runs on low-power embedded hardware without needing your i7 laptop during the demo. | Lab SD card could have malware, weak default credentials, or leftover scripts. | **Zero-Trust Isolation:** Never plug lab SD/USB into your laptop; never log into personal accounts on Pi; wipe `.env` & bash history on return. |
| **2. Android Phone Chrome as HMI/Audio Node** | Avoids buying a USB mic/speaker (Pi 3.5mm is out-only) and avoids buggy Linux Bluetooth audio. | Chrome blocks mic on plain HTTP. | **Self-Signed HTTPS (`adhoc`)** on port `5000`; tap *Advanced $\rightarrow$ Proceed* once. Zero APK installs. |
| **3. No USB Data Cables (`adb`/MTP) to Pi** | USB data links can expose phone storage/debugging to an untrusted lab OS. | Slightly slower audio upload over Wi-Fi (~100 ms for 30 KB WebM). | **Verdict:** 100 ms over local 2.4 GHz Wi-Fi is imperceptible; keep USB strictly power-only! |
| **4. i7 Laptop on `Public` Firewall Profile** | Blocks all incoming SMB/RPC/port scans from the lab Pi on the shared hotspot. | Laptop cannot act as a file server for Pi. | **Verdict:** Good! Laptop pushes code *outbound* via `scp` and views logs *outbound* via `ssh` or Chrome. |
| **5. Hardware Abstraction Layer (`hal/sim_driver.py`)** | Lets us build & demo 100% of the IoT telemetry (PWM, front/rear distance) with zero physical sensors. | Judges might ask *"Where is the physical robot?"* | **Mitigation:** Be transparent: present it as the **Edge Compute + Virtual Twin** ready for a 1-file `gpio_driver.py` swap when motors/ultrasonics are attached. |

---

## 3. Power & Thermal Plan (Zero-Cost)

- **Raspberry Pi:** Power via a dedicated **5V 2.5A–3A wall adapter or power bank**. **Never** draw power from your personal laptop's USB ports (protects laptop motherboard & prevents Pi under-voltage throttling).
- **Android Phone:** Start demo with **> 80% battery** (keep a power bank handy if running continuous screen-on rehearsals).
- **Thermal Check:** Lab Pis without heatsinks can warm up if `ffmpeg` + `edge-tts` run back-to-back; keep the Pi in an open, ventilated spot on the demo table (not inside a sealed cardboard box).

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

## 5. Future Physical IoT Expansion (`hal/gpio_driver.py`)

When physical hardware becomes available later, **zero changes** are needed in `brain.py`, `navigator.py`, `hotspot.py`, or `app.py`. You only implement `hal/gpio_driver.py` matching `hal/base_driver.py`:
- **Motors:** L298N (`ENA=GPIO12`, `ENB=GPIO13`, `IN1–IN4=GPIO5,6,16,26`) powered by isolated 12V battery + common GND.
- **Sensors:** Front & Rear HC-SR04 (`TRIG/ECHO` via 1kΩ/2kΩ voltage divider to protect 3.3V Pi GPIO).
