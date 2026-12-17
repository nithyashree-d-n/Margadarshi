# 03 — Hardware & Device Architecture Plan: Marga-Darshi

> **Available Working Hardware:** **Public Lab Raspberry Pi** (Compute) + **Personal Android Phone** (Wireless Mic, Speaker & Display) + **Personal i7 Laptop** (Dev & Monitor)  
> **Missing Hardware (Handled via Web Bridge):** No ultrasonic sensors, no USB mic/speaker, no Arduino, no motors/chassis.  
> **Design Goal:** Zero extra hardware purchases, zero flaky wiring, and **strict isolation** between the public lab Raspberry Pi and your personal devices.

---

## 1. Current Hardware & Role Mapping

| Component / Device | Ownership | Role in Marga-Darshi | Why This Works |
| :--- | :--- | :--- | :--- |
| **Raspberry Pi** | Public Lab (Untrusted) | **Robot Brain / Edge Server** running Python (`app.py`, Adaption AI, STT/TTS, BFS, Hotspot engine) | Proves embedded/edge execution; zero dependency on laptop during demo. |
| **Android Phone** (Android 10+, Chrome) | Personal | **Wireless Mic + Speaker + Visitor Screen** via Chrome HTTPS (`https://<pi-ip>:5000`) | Replaces USB mic, external speaker (Pi 3.5mm jack has no mic input), and physical Talk button. |
| **Windows Laptop** (i7-1255U, 16 GB RAM) | Personal | **Dev Terminal (`SSH`/`RealVNC`), Judge Log/Map Screen, & Backup Server** | Overkill specs; can run the entire Flask stack in 30s if Pi Wi-Fi drops. |
| **Power Bank / Wall Charger** | Personal / Lab | Powers the Raspberry Pi cleanly (5V 3A) | Prevents SD card corruption from brownouts. |

---

## 2. Device Safety & Physical Isolation Rules (Critical)

Because the **Raspberry Pi is from a public lab**, follow these rules strictly to protect your personal laptop and phone:

1. **No Lab Storage on Personal Laptop:** Never insert the lab Pi's SD card, USB drives, or unknown lab cables into your i7 laptop.
2. **No USB Data Link to Personal Phone:** Never connect your personal Android phone to the lab Pi via USB (`adb` or MTP). All communication happens over **Wi-Fi HTTPS** in Chrome.
3. **Network Firewall:** Keep your laptop's Wi-Fi profile set to **Public Network** with **Windows Defender Firewall ON** (blocks all incoming connections/file sharing).
4. **Pi Power Safety:** Only power the Pi using a reliable **5V 2.5A–3A adapter or power bank** (never from your personal laptop's USB port).

---

## 3. How Missing Sensors & Audio Are Replaced

| Missing Hardware | Replacement in Current Setup | Behavior During Demo |
| :--- | :--- | :--- |
| **USB Microphone** | Phone's built-in mic via Chrome `MediaRecorder` over HTTPS | Tap **Talk** in Chrome $\rightarrow$ records 4–5s Kannada/Kanglish audio $\rightarrow$ POSTs to Pi. |
| **USB / 3.5mm Speaker** | Phone's loudspeaker (or Bluetooth speaker paired to **phone**, not Pi) | `<audio autoplay>` plays Pi's Kannada MP3s cleanly with zero Linux audio bugs. |
| **Push-to-Talk Button** | Large **"ಮಾತನಾಡಿ / Talk"** button on Phone UI (+ Spacebar on laptop) | Clean start/stop trigger without false wake-word activations. |
| **Front Ultrasonic (`< 35 cm`)** | **Obstacle** toggle button on UI / keyboard shortcut `O` | Pauses active 2D escort and immediately plays cached `obstacle.mp3`. |
| **Rear Ultrasonic (`> 150 cm`)** | **Visitor Far** toggle button on UI / keyboard shortcut `F` | Pauses active 2D escort and plays cached `wait_check.mp3`. |

---

## 4. Network & Hotspot Topology

```text
[Personal Phone Hotspot (2.4 GHz)]
       ├──► [Public Lab Raspberry Pi]  (Runs Flask HTTPS on port 5000)
       ├──► [Personal Android Phone]   (Chrome -> https://<pi-ip>:5000)
       └──► [Personal i7 Laptop]       (Outbound SSH / RealVNC / Judge Tab; Public Firewall ON)
```

* **Use 2.4 GHz Hotspot:** Some Raspberry Pi models struggle with 5 GHz-only mobile hotspots; set your phone hotspot to **2.4 GHz** (or Compatibility Mode) for instant connection.
* **Why Not College/Lab Wi-Fi?** Public/campus Wi-Fi usually blocks device-to-device traffic (AP/Client isolation) and exposes the lab Pi to untrusted network traffic.

---

## 5. Optional Future Expansion (Only If Chassis + Motors Are Added Later)
If you acquire an **L298N motor driver + 2 DC motors + 12V battery** after the 22-hour MVP is already working:
* You do **not** need an Arduino—wire the L298N `ENA`, `ENB`, `IN1–IN4` directly to Raspberry Pi GPIO pins (`gpiozero`) with a **common ground** between the 12V battery and Pi `GND`.
* Keep the **12V motor power completely isolated** from the Pi's 5V supply.
